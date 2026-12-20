"""Check release notes and their local screenshot manifest without network access."""

import hashlib
import json
import re
from pathlib import Path

from tools.check_gallery import png_size

RUNS = "https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/"
LINK = re.compile(r"\[!\[([^][\n]*)\]\(\.\./\.\./([^()\s]+)\)\]\(\.\./\.\./\2\)")
PORTRAIT = re.compile(
    r'<a href="\.\./\.\./(?P<path>[^"\s]+)"><img alt="(?P<alt>[^"\n]+)" '
    r'src="\.\./\.\./(?P=path)" width="340"></a>'
)


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def english(text):
    """Require Latin words, allowing numbers, spaces and punctuation."""
    return (
        isinstance(text, str)
        and re.search("[a-zA-Z]", text)
        and all(not char.isalpha() or char.isascii() for char in text)
    )


def check_note(tag, body, entry):
    errors = []
    header = rf"!\[[^]\n]*\]\(\.\./\.\./assets/release-header-{re.escape(tag)}\.svg\)"
    first, _, rest = body.partition("\n")
    if re.fullmatch(header, first):
        body = rest
    body = re.sub(
        r"<!--.*?(?:-->|\Z)|^ {0,3}(`{3,}|~{3,}).*?^ {0,3}\1[ \t]*$|`[^`\n]*`",
        "\n",
        body,
        flags=re.MULTILINE | re.DOTALL,
    )
    # Linked HTML thumbnails wrap on GitHub. Normalize them for the same checks as Markdown.
    body = PORTRAIT.sub(lambda m: f"[![{m['alt']}](../../{m['path']})](../../{m['path']})", body)
    if re.search(r"(?m)^[ \t]*\|[^\n]*!\[", body):
        errors.append("keep screenshots outside tables so they can wrap on narrow screens")
    visible = LINK.sub("", body)
    if re.search(r"!\[|<img\b", visible, re.IGNORECASE):
        errors.append("link the screenshot to the same full-size file using the documented format")
    links = list(LINK.finditer(body))
    if not isinstance(entry, dict):
        return errors + ["expected a release object"]
    if entry.keys() == {"no_ui"}:
        if links or not english(entry["no_ui"]):
            errors.append("no_ui requires an English reason and no screenshots")
        return errors

    images = entry.get("images")
    if not isinstance(images, dict) or not images:
        return errors + ["expected a non-empty images object"]
    if entry.keys() == {"run", "images"}:
        runs = [entry["run"]]
    elif entry.keys() == {"runs", "images"}:
        by_path = entry["runs"]
        if not isinstance(by_path, dict) or by_path.keys() != images.keys():
            return errors + ["runs must map every image path to its capture run"]
        runs = by_path.values()
    else:
        return errors + ["expected images and exactly one of run or runs"]
    if any(type(run) is not int or run <= 0 for run in runs):
        return errors + ["expected positive integer capture runs"]

    sections = list(re.finditer(r"^## On screen[ \t]*$", body, re.MULTILINE))
    if len(sections) != 1:
        return errors + ["expected one ## On screen section"]
    start = sections[0].end()
    end = re.compile(r"^ {0,3}#{1,2}(?:\s|$)", re.MULTILINE).search(body, start)
    stop = end.start() if end else len(body)
    for run in sorted(set(runs)):
        url = re.escape(f"{RUNS}{run}")
        if not re.search(rf"(?:^|[\s(<]){url}(?=$|[\s)>])", body[start:stop]):
            errors.append(f"missing On screen capture URL for run {run}")

    seen = set()
    for match in links:
        alt, path = match.groups()
        if not start <= match.start() < stop:
            errors.append(f"{path}: outside On screen")
        if not english(alt):
            errors.append(f"{path}: expected English alt text")
        if path in seen:
            errors.append(f"{path}: duplicate screenshot")
        seen.add(path)
    for path in sorted(seen ^ images.keys()):
        errors.append(f"{path}: note and manifest disagree")
    return errors


def check(root: Path) -> list[str]:
    screens = root / "assets/screens"
    manifest = screens / "releases.json"
    try:
        releases = json.loads(manifest.read_text(encoding="utf-8"), object_pairs_hook=unique)
    except (OSError, ValueError) as exc:
        return [f"{manifest}: {exc}"]
    if not isinstance(releases, dict):
        return ["releases.json must contain an object"]

    notes = {p.stem: p for p in (root / "docs/releases").glob("v0.*.md")}
    errors = []
    if not notes:
        errors.append("no v0 release notes found")
    for tag in sorted(notes.keys() ^ releases.keys()):
        errors.append(f"{tag}: missing release note or manifest entry")

    registered = set()
    seen_content = {}
    for tag in sorted(notes.keys() & releases.keys()):
        if not re.fullmatch(r"v0\.[0-9]+\.[0-9]+", tag):
            errors.append(f"{tag}: invalid tag")
            continue
        entry = releases[tag]
        try:
            body = notes[tag].read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            errors.append(f"{tag}: {exc}")
            continue
        errors.extend(f"{tag}: {msg}" for msg in check_note(tag, body, entry))
        images = entry.get("images") if isinstance(entry, dict) else None
        if not isinstance(images, dict):
            continue
        for path, digest in images.items():
            if not re.fullmatch(rf"assets/screens/{re.escape(tag)}/[a-z0-9-]+\.png", path):
                errors.append(f"{tag}: invalid screenshot path {path}")
                continue
            registered.add(path)
            file = root / path
            try:
                if file.resolve(strict=True) != root.resolve() / path:
                    errors.append(f"{path}: redirected screenshot path")
                    continue
                data = file.read_bytes()
            except (OSError, RuntimeError) as exc:
                errors.append(f"{path}: {exc}")
                continue
            if not png_size(data):
                errors.append(f"{path}: invalid PNG")
            actual = hashlib.sha256(data).hexdigest()
            if actual in seen_content:
                errors.append(f"{path}: duplicate capture of {seen_content[actual]}")
            seen_content[actual] = path
            if actual != digest:
                errors.append(f"{path}: SHA-256 mismatch")

    for file in sorted(screens.glob("v0.*/**/*")):
        if file.is_file() and file.relative_to(root).as_posix() not in registered:
            errors.append(f"{file}: unregistered release asset")
    return errors


if __name__ == "__main__":
    problems = check(Path(__file__).resolve().parents[1])
    for problem in problems:
        print(problem)
    raise SystemExit(int(bool(problems)))
