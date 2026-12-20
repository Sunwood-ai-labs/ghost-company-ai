"""Keep the fifteen review tasks discoverable apart from the original owner pilot."""

import csv
import re
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"
ISSUES = "https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/"
GROUPS = {"CE": 41, "NE": 42, "LD": 43, "OP": 44, "AX": 45}


def test_each_story_has_one_ticket_and_a_runnable_plan():
    roadmap = (DOCS / "roadmap.md").read_text("utf8")
    with (DOCS / "tracking/tasks.csv").open(encoding="utf-8-sig", newline="") as stream:
        tasks = list(csv.DictReader(stream))
    for prefix, issue in GROUPS.items():
        rows = [r for r in tasks if r["issue"] == str(issue)]
        assert {r["task"] for r in rows} == {f"{prefix}0{i}" for i in range(1, 4)}
        assert len(rows) == 3
        (line,) = [line for line in roadmap.splitlines() if f"]({ISSUES}{issue})" in line]
        (plan,) = re.findall(r"\]\((personas/[\w-]+\.md)\)", line)
        guide = (DOCS / plan).read_text("utf8")
        assert f"]({ISSUES}{issue})" in guide
        for row in rows:
            key = f"{prefix}-{row['task'][-2:]}"
            assert key in line and row["target"] == "v0.3.2"
            assert row["evidence"] == "docs/journey-results.md"
            results = (DOCS.parent / row["evidence"]).read_text("utf8")
            assert f"]({plan})" in results and f"]({ISSUES}{issue})" in results
            assert row["acceptance"].startswith(key + "　")
            assert len(re.findall(rf"^## {key}\b", guide, re.MULTILINE)) == 1
            # An incident can repeat an ID in a separate table. Require the full case range.
            (result,) = [r for r in results.splitlines() if r.startswith(f"| {prefix}-01〜03 |")]
            assert "/actions/runs/" in result and "/job/" in result
    for issue, target in [(40, "v0.4.1"), (46, "v0.3.2"), (63, "v0.4.1")]:
        (row,) = [r for r in tasks if r["issue"] == str(issue)]
        assert row["target"] == target
        assert any(
            line.startswith(f"| {target} |") and f"]({ISSUES}{issue})" in line
            for line in roadmap.splitlines()
        )
