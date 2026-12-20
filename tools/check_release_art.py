"""Check release headers and English copy. Language checks only flag Japanese
kana and kanji in prose, they cannot establish English fluency or language.
"""

import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from tools.check_docs import prose

JAPANESE = re.compile(
    r"[\u3040-\u30ff\u31f0-\u31ff\u3400-\u9fff\uf900-\ufaff\uff66-\uff9f"
    r"\U00020000-\U000323af]"
)
DESTINATION = re.compile(
    r"(?<=\]\()\s*(?:<[^>]+>|(?:[^\s()]|\([^()]*\))+)"
    r"|^ {0,3}\[[^\]]+\]:\s*(?:<[^>]+>|\S+)"
)
FRAGMENT = re.compile(r"#[^\s#'\")]+")
SVG_NS = "{http://www.w3.org/2000/svg}"


def _page(path: Path, image: str, version: str | None) -> list[str]:
    lines = prose(path).splitlines()
    errors = []
    if not lines or not re.fullmatch(rf"!\[[^]]*\]\({re.escape(image)}\)", lines[0].strip()):
        errors.append(f"expected leading image {image}")
    if not version or path.parent.name == "guides":
        return errors

    heading = next((line for line in lines[1:] if line.strip()), "")
    if not re.fullmatch(rf"# {re.escape(version)} +.*[A-Za-z].*", heading):
        errors.append(f"expected # {version} <English title>")
    for number, line in enumerate(lines, 1):
        visible = re.sub(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", "", line)
        if JAPANESE.search(DESTINATION.sub("", visible)):
            errors.append(f"line {number} contains Japanese kana or kanji")
    return errors


def _unsafe(svg: ET.Element) -> bool:
    for node in svg.iter():
        tag = node.tag.split("}")[-1].lower()
        if tag in {
            "script",
            "foreignobject",
            "set",
            "animate",
            "animatemotion",
            "animatetransform",
        }:
            return True
        for key, value in node.items():
            key = key.split("}")[-1].lower()
            if key.startswith("on") or key == "base":
                return True
            if key in {"href", "src"} and not FRAGMENT.fullmatch(value.strip()):
                return True
        values = list(node.attrib.values())
        if tag == "style":
            values.append("".join(node.itertext()))
        for value in values:
            if re.search(r"@import|javascript\s*:", value, re.IGNORECASE):
                return True
            for url in re.findall(r"url\s*\(([^)]*)\)", value, re.IGNORECASE):
                if not FRAGMENT.fullmatch(url.strip().strip("\"'")):
                    return True
    return False


def _art(path: Path, version: str | None) -> list[str]:
    source = path.read_text("utf-8-sig")
    if re.search(r"<!DOCTYPE|<\?xml-stylesheet", source, re.IGNORECASE):
        return ["external declarations are prohibited"]
    svg = ET.fromstring(source)
    if svg.tag not in {"svg", SVG_NS + "svg"}:
        return ["expected SVG root"]
    errors = []
    try:
        box = [float(part) for part in re.split(r"[\s,]+", svg.get("viewBox", "").strip())]
    except ValueError:
        box = []
    if len(box) != 4 or not all(map(math.isfinite, box)) or not box[2] > box[3] > 0:
        errors.append("expected a landscape viewBox")
    if not any("".join(title.itertext()).strip() for title in svg.findall("{*}title")):
        errors.append("missing SVG title")
    if version and not re.search(
        rf"(?<!\w){re.escape(version)}(?!\w|\.\d)", " ".join(svg.itertext())
    ):
        errors.append(f"missing version {version}")
    if _unsafe(svg):
        errors.append("external reference or active SVG content")
    return errors


def check(root: Path) -> list[str]:
    root = root.resolve()
    errors = []

    def inspect(name, validator, *args):
        path = root / name
        if not path.resolve().is_relative_to(root) or not path.is_file():
            errors.append(f"{name}: missing or outside repository")
            return
        try:
            errors.extend(f"{name}: {issue}" for issue in validator(path, *args))
        except (OSError, UnicodeError, ET.ParseError) as exc:
            errors.append(f"{name}: {exc}")

    inspect("README.md", _page, "assets/readme-header.svg", None)
    inspect("assets/readme-header.svg", _art, None)
    if (root / "README.ja.md").exists():
        inspect("README.ja.md", _page, "assets/readme-header-ja.svg", None)
        inspect("assets/readme-header-ja.svg", _art, None)
    folders = ("docs/releases", "docs/guides")
    versions = {
        page.stem
        for folder in folders
        if (root / folder).resolve().is_relative_to(root)
        for page in (root / folder).glob("v0.*.md")
    }
    if not versions:
        errors.append("no versioned release notes or guides")
    for version in sorted(versions):
        if not re.fullmatch(r"v0\.[0-9]+\.[0-9]+", version):
            errors.append(f"invalid version {version}")
            continue
        image = f"assets/release-header-{version}.svg"
        inspect(image, _art, version)
        for folder in folders:
            inspect(f"{folder}/{version}.md", _page, f"../../{image}", version)
    return errors


if __name__ == "__main__":
    problems = check(Path.cwd())
    for problem in problems:
        print(problem)
    raise SystemExit(int(bool(problems)))
