"""Produce a GitHub release name and body from the checked English release page."""

import argparse
import json
import re
from pathlib import Path

from tools.check_release_art import check
from tools.check_release_screens import check as check_screens

PROJECT = "Sunwood-ai-labs/ghost-company-ai"


def publication(root: Path, tag: str, run: int, art_commit: str | None = None) -> tuple[str, str]:
    if not re.fullmatch(r"v0\.\d+\.\d+", tag) or run <= 0:
        raise ValueError("Expected a regular v0 release and a positive Actions run ID")
    if art_commit is not None and not re.fullmatch(r"[0-9a-f]{40}", art_commit):
        raise ValueError("Use a full commit ID when backfilling a historical release")
    problems = check(root) + check_screens(root)
    if problems:
        raise ValueError("\n".join(problems))
    page = (root / "docs" / "releases" / f"{tag}.md").read_text("utf-8")
    cover, heading, body = page.strip().split("\n\n", 2)
    base = f"https://raw.githubusercontent.com/{PROJECT}/{art_commit or tag}/assets/"
    cover = cover.replace("](../../assets/", f"]({base}")
    # The image and its full-resolution link must use the same immutable tree.
    body = body.replace("](../../assets/screens/", f"]({base}screens/")
    for attribute in ("src", "href"):
        body = body.replace(f'{attribute}="../../assets/screens/', f'{attribute}="{base}screens/')
    link = f"[Ubuntu integration tests](https://github.com/{PROJECT}/actions/runs/{run})"
    return heading.removeprefix("# "), f"{cover}\n\n{body}\n\n{link}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("run", type=int)
    parser.add_argument("--art-commit")
    args = parser.parse_args()
    name, body = publication(Path.cwd(), args.tag, args.run, args.art_commit)
    print(json.dumps({"name": name, "body": body}))
