"""Manual review of redacted UTF-8 JSON Lines from stdin.

Each row requires date (YYYY-MM-DD), role (single/research/dev/qa), attempt
(a plus six ASCII digits, unique per attempt), issue (one of the codes below)
and corrected (JSON boolean indicating an explicit correction).
"""

import json
import re
import sys
from datetime import date

MAX_BYTES = 131072
MAX_ROWS = 1000
ISSUES = {
    "read_coverage": (
        "Some required material may have been skipped.",
        "Compare required sections with sections reviewed.",
        "Every required section has a review record.",
    ),
    "wrong_version": (
        "The target revision may have been unclear.",
        "Compare the reviewed revision with the requested revision.",
        "The two revision identifiers match.",
    ),
    "quantity": (
        "The requested count may have been overlooked.",
        "Compare the item count with the requested quantity.",
        "The counts match exactly.",
    ),
    "missing_check": (
        "A required check may have been overlooked.",
        "Compare required checks with recorded results.",
        "Each required check has a recorded result.",
    ),
    "time_conflict": (
        "Time zones or overlapping intervals may have been missed.",
        "Compare intervals in a common time zone.",
        "No conflicting intervals overlap.",
    ),
}
USAGE = (
    "ghostco native lessons --since YYYY-MM-DD --until YYYY-MM-DD [--limit 1..20] "
    "[--compare-from YYYY-MM-DD]\n"
    "Comparison requires since < compare-from <= until. The boundary starts the after period.\n"
    "Inclusive window of up to 31 days. Review only. "
    f"Maximum {MAX_ROWS} rows and {MAX_BYTES} bytes.\n"
    f"{__doc__}Issue codes: {', '.join(ISSUES)}"
)


def _date(value: str) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError
    return date.fromisoformat(value)


def _options(argv: list[str]) -> tuple[date, date, int, date | None]:
    if len(argv) not in (4, 6, 8):
        raise ValueError
    options = dict(zip(argv[::2], argv[1::2], strict=True))
    required = {"--since", "--until"}
    allowed = required | {"--limit", "--compare-from"}
    if len(options) * 2 != len(argv) or not required <= options.keys() <= allowed:
        raise ValueError
    start, end = _date(options["--since"]), _date(options["--until"])
    limit = options.get("--limit", "20")
    if not 0 <= (end - start).days < 31 or not re.fullmatch(r"[1-9]|1[0-9]|20", limit):
        raise ValueError
    boundary = _date(options["--compare-from"]) if "--compare-from" in options else None
    if boundary is not None and not start < boundary <= end:
        raise ValueError
    return start, end, int(limit), boundary


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _counts(rows: list[tuple[bool, int, bool]]) -> dict:
    return {
        "attempt_count": len(rows),
        "correction_count": sum(flag for flag, _, _ in rows),
        "source_rows": sorted(number for _, number, _ in rows),
    }


def _report(data: bytes, start: date, end: date, limit: int, boundary: date | None = None) -> dict:
    if len(data) > MAX_BYTES:
        raise ValueError
    lines = data.decode("utf-8").split("\n", MAX_ROWS + 1)
    if lines[-1] == "":
        lines.pop()
    if len(lines) > MAX_ROWS:
        raise ValueError

    groups = {}
    matched = 0
    for number, line in enumerate(lines, 1):
        row = json.loads(line, object_pairs_hook=_unique)
        if not isinstance(row, dict) or row.keys() != {
            "date",
            "role",
            "attempt",
            "issue",
            "corrected",
        }:
            raise ValueError
        day = _date(row["date"])
        role, issue = row["role"], row["issue"]
        attempt, corrected = row["attempt"], row["corrected"]
        if (
            role not in ("single", "research", "dev", "qa")
            or not isinstance(issue, str)
            or issue not in ISSUES
            or not isinstance(attempt, str)
            or not re.fullmatch(r"a[0-9]{6}", attempt)
            or not isinstance(corrected, bool)
        ):
            raise ValueError
        if not start <= day <= end:
            continue
        matched += 1
        evidence = groups.setdefault((role, issue), {})
        after = boundary is not None and day >= boundary
        prior = evidence.get(attempt)
        if prior is not None and prior[2] != after:
            raise ValueError
        if prior is None or (corrected and not prior[0]):
            evidence[attempt] = (corrected, number, after)

    candidates = []
    for (role, issue), evidence in groups.items():
        rows = list(evidence.values())
        totals = _counts(rows)
        count, corrections = totals["attempt_count"], totals["correction_count"]
        if count < 2 and not corrections:
            continue
        hypothesis, action, acceptance = ISSUES[issue]
        candidates.append(
            {
                "role": role,
                "issue": issue,
                **totals,
                "observed": f"Distinct attempts reporting {issue}: {count}. Explicit corrections: {corrections}.",
                "hypothesis": {"status": "unverified", "text": hypothesis},
                "next_action": action,
                "acceptance": acceptance,
            }
        )
        if boundary is not None:
            candidates[-1]["before"] = _counts([row for row in rows if not row[2]])
            candidates[-1]["after"] = _counts([row for row in rows if row[2]])
    candidates.sort(key=lambda item: (-item["attempt_count"], item["role"], item["issue"]))
    report = {
        "version": 1,
        "review_only": True,
        "since": start.isoformat(),
        "until": end.isoformat(),
        "input_rows": len(lines),
        "in_range_rows": matched,
        "eligible_groups": len(candidates),
        "candidates": candidates[:limit],
    }
    if boundary is not None:
        report["compare_from"] = boundary.isoformat()
        report["comparison_scope"] = (
            "Only eligible candidates are shown, subject to the limit. Counts cover reported "
            "attempts for each role and issue, not all work. Assessing impact requires comparable "
            "tasks and all relevant attempts, including uncorrected ones, in both periods."
        )
    return report


def main(argv: list[str]) -> int:
    if argv in (["--help"], ["-h"]):
        print(USAGE)
        return 0
    try:
        start, end, limit, boundary = _options(argv)
    except ValueError:
        print(USAGE, file=sys.stderr)
        return 2
    try:
        report = _report(sys.stdin.buffer.read(MAX_BYTES + 1), start, end, limit, boundary)
    except (ValueError, RecursionError, OSError):
        print("Invalid or oversized redacted evidence batch.", file=sys.stderr)
        return 2
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
