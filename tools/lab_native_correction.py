"""Fixed invoice fixture. No model, automatic learning or human reviewer.

The lab supplies feedback, a hand-written patch and a deterministic review policy.
The Harness stores proposals, runs own tests, admits, loads and removes the skill.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

_NAME = "net_sales"
_BAD = "def net_sales(rows):\n    return sum(sale for sale, refund in rows)\n"
_GOOD = "def net_sales(rows):\n    return sum(sale - refund for sale, refund in rows)\n"
_ROWS = [(1200, 200), (800, 0)]
_TEST = f"assert net_sales({_ROWS!r}) == 1800, 'refund omitted'\n"


def _require(ok, label):
    if not ok:
        raise RuntimeError(f"correction: {label}")


def _allow(root, args, cwd):
    _require(
        args == [sys.executable, "-E", "-s", "check.py"]
        and cwd is not None
        and root in Path(cwd).resolve(strict=True).parents,
        "unexpected process",
    )


def _load(item, active):
    from harness.sdk import stage_entries

    active.clear()
    if item is None:
        return None
    _require(item.text in (_BAD, _GOOD) and item.test == _TEST, "unknown fixture")
    scope, owners, _ = stage_entries([(item.revision(), False)], {}, active, None)
    active.update(owners)
    return scope[_NAME]


def _run(root):
    from harness.runtime.learning.learner import Learner, candidate
    from harness.runtime.learning.library import Library
    from harness_agent.memory.learning import run_test

    directory = root / "library"
    db = Learner(directory, {"learn": "on"}, create=True)
    baseline = db.version()
    original = candidate("skill", _NAME, _BAD, _TEST, origin="hand")
    before = _load(original, {})(_ROWS)
    _require(before == 2000, "expected overstatement")
    feedback = "Subtract each refund from the corresponding sale."
    red = run_test(original.text, original.test)
    _require(not red["ok"] and "AssertionError: refund omitted" in red["output"], "red")
    fixed = candidate("skill", _NAME, _GOOD, _TEST, summary=feedback, origin="hand")
    db.admit(fixed, "proposed", pending=True)
    key = fixed.key

    active = {}

    def fresh():
        # Removal retains the historical revision. Only load live catalog entries.
        if directory / key not in Library(directory).entries("skills"):
            return _load(None, active)
        return _load(Learner(directory).candidate_from(key, pending=False), active)

    _require(fresh() is None and db.version() == baseline, "pending exposed")
    review = db.candidate_from(key, pending=True)
    _require(review.text == _GOOD and review.test == _TEST, "review mismatch")
    revision = review.revision().revision
    green = run_test(review.text, review.test)
    _require(green["ok"] and green["method"] == "own_test", "green")
    result = db.admit(review, "proposed", expected=revision, test_run=green)
    _require(result["admitted"] and db.read("skill", _NAME)["revision"] == revision, "review")
    after = fresh()(_ROWS)
    cached = fresh()
    reuse = cached([(450, 50), (600, 120)])
    _require((after, reuse) == (1800, 880), "recalculation")
    db.remove(key)
    _require(fresh() is None and db.version() == baseline, "revoked skill still available")
    try:
        cached(_ROWS)
    except RuntimeError as error:
        _require("no longer active" in str(error), "unexpected refusal")
    else:
        raise RuntimeError("cached skill still callable")
    return {
        "cached_call_rejected": True,
        "fixture": "synthetic sales and refunds in yen",
        "custom_steps": [
            "scripted feedback",
            "hand-written fix",
            "fixed-source review",
            "refresh active registry",
        ],
        "before": before,
        "feedback": feedback,
        "red": red["output"].strip().splitlines()[-1],
        "green": green["ok"],
        "reviewed_revision": revision,
        "after": after,
        "second_invoice": reuse,
        "available_pending": False,
        "available_after_removal": False,
    }


def exercise() -> dict:
    home = Path(os.environ["HARNESS_HOME"]).resolve()
    _require(home.is_relative_to(Path.cwd()), "disposable home required")
    home.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=home, prefix="correction-") as tmp:
        root = Path(tmp).resolve()
        popen = subprocess.Popen

        def guarded(args, **kwargs):
            _allow(root, args, kwargs.get("cwd"))
            _require(not kwargs.get("shell") and not kwargs.get("executable"), "override")
            return popen(args, **kwargs)

        with patch.object(tempfile, "tempdir", tmp), patch.object(subprocess, "Popen", guarded):
            return _run(root)
