"""Run with python -m tools.lab_native_outcomes and a dedicated native lab home."""

import io
import json
import os
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

# Independent expected totals. None of these invoices enter the proposal or own test.
CASES = {
    "no_refund": (((731, 0),), 731),
    "multiple_no_refunds": (((359, 0), (411, 0)), 770),
    "partial": (((947, 321),), 626),
    "full": (((527, 527),), 0),
    "mixed": (((333, 0), (715, 111), (245, 245)), 937),
}
DAYS = ("2026-01-01", "2026-01-02")


def measure(skill):
    return {name: skill(rows) != expected for name, (rows, expected) in CASES.items()}


def child():
    # Use the existing correction runner, including its audit hook and process guard.
    sys.path.append(str(Path(__file__).resolve().parent))
    import lab_native
    import lab_native_correction as correction

    load = correction._load
    observed = {}
    cached = None

    def observe(item, active):
        nonlocal cached
        skill = load(item, active)
        if skill is not None:
            phase = "before" if item.text == correction._BAD else "after"
            if phase not in observed:
                observed[phase] = measure(skill)
            if phase == "after":
                cached = skill
        return skill

    with patch.object(correction, "_load", observe):
        result = lab_native.child("correction")
    correction._require(cached is not None and len(observed) == 2, "missing phase")
    try:
        cached(CASES["partial"][0])
    except RuntimeError as error:
        correction._require("no longer active" in str(error), "unexpected refusal")
    else:
        raise RuntimeError("revoked skill accepted a held-out invoice")
    return {
        "observed": observed,
        "reviewed_revision": result["reviewed_revision"],
        "revoked_call_rejected": True,
        "available_after_removal": result["available_after_removal"],
    }


def records(observed):
    # A scripted reviewer explicitly flags every mismatch. Replay two rows per
    # period to exercise deduplication without performing more skill calls.
    rows = []
    for index, phase in enumerate(("before", "after")):
        batch = [
            {
                "date": DAYS[index],
                "role": "qa",
                "issue": "missing_check",
                "attempt": f"a{index * len(CASES) + number:06d}",
                "corrected": observed[phase][name],
            }
            for number, name in enumerate(CASES, 1)
        ]
        rows.extend([*batch, batch[0], batch[2]])
    return rows


def compare(observed):
    from ghostco import native_lessons

    rows = records(observed)
    payload = "".join(json.dumps(row) + "\n" for row in rows)
    argv = ["--since", DAYS[0], "--until", DAYS[1], "--compare-from", DAYS[1]]
    output = io.StringIO()
    with (
        io.TextIOWrapper(io.BytesIO(payload.encode())) as stream,
        patch.object(sys, "stdin", stream),
        redirect_stdout(output),
    ):
        if native_lessons.main(argv):
            raise RuntimeError("lesson comparison failed")
    report = json.loads(output.getvalue())
    (group,) = report["candidates"]
    controls = [name for name, (rows, _) in CASES.items() if not any(r for _, r in rows)]
    summary = {}
    for phase, day in zip(("before", "after"), DAYS, strict=True):
        counts = group[phase]
        raw = sum(row["date"] == day for row in rows)
        attempts = counts["attempt_count"]
        corrections = counts["correction_count"]
        if attempts != len(CASES) or corrections != sum(observed[phase].values()):
            raise RuntimeError("lesson counts disagree with held-out calls")
        summary[phase] = {
            **counts,
            "input_rows": raw,
            "duplicate_rows": raw - attempts,
            "uncorrected": attempts - corrections,
            "no_refund_controls": len(controls),
            "false_positives": sum(observed[phase][name] for name in controls),
        }
    return summary


def exercise(root):
    from ghostco.native import command, environment

    with tempfile.TemporaryDirectory(prefix="native-outcomes-") as temp:
        env = environment(Path(temp))
        env["PATH"] = env["TEMP"]
        run = subprocess.run(
            command(root, "--child", script=Path(__file__)),
            cwd=temp,
            env=env,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
            check=True,
        )
    result = json.loads(run.stdout)
    result["comparison"] = compare(result["observed"])
    result["scope"] = (
        "Synthetic paired invoices and dates. Unregistered baseline vs admitted hand fix. "
        "True means a scripted correction for an incorrect total (qa/missing_check). "
        "False positives are incorrect totals on no-refund controls. "
        "No measurement of human corrections, model learning, operational rates, "
        "scheduling conflicts, handoffs or long-term effects."
    )
    return result


if __name__ == "__main__":
    if sys.argv[1:] == ["--child"]:
        print(json.dumps(child()))
    else:
        from ghostco.native import checked

        print(json.dumps(exercise(checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))), indent=2))
