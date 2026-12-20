"""Check the bilingual README galleries locally with python -m tools.check_gallery."""

import hashlib
import json
import re
import struct
import zlib
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote


def local(url):
    return unquote(url.split("#")[0].split("?")[0]).removeprefix("./")


class Images(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images = []
        self.links = set()
        self.href = ""

    def handle_starttag(self, tag, attrs):
        fields = {key: value or "" for key, value in attrs}
        if tag == "a":
            self.href = local(fields.get("href", ""))
            if self.getpos()[0] <= 20:
                self.links.add(self.href)
        if tag == "img":
            self.images.append((fields, self.href))

    def handle_endtag(self, tag):
        if tag == "a":
            self.href = ""


def markup(body):
    # Preserve line numbers when ignoring examples and comments.
    body = re.sub(
        r"<!--.*?(?:-->|\Z)|^ {0,3}(`{3,}|~{3,}).*?^ {0,3}\1[ \t]*$|`[^`\n]*`",
        lambda m: "\n" * m[0].count("\n"),
        body,
        flags=re.MULTILINE | re.DOTALL,
    )

    destination = r"""\(\s*<?([^>\s)]+)>?(?:\s+['"][^)]*['"])?\)"""
    body = re.sub(
        r"!\[([^]\n]*)\]" + destination,
        lambda m: f'<img alt="{escape(m[1])}" src="{escape(m[2])}">',
        body,
    )
    body = re.sub(
        r"\[([^]\n]+)\]" + destination,
        lambda m: f'<a href="{escape(m[2])}">{m[1]}</a>',
        body,
    )
    parser = Images()
    parser.feed(body)
    return parser.links, parser.images


def png_size(data):
    """Validate PNG framing, chunk checksums and dimensions without rendering pixels."""
    if not data.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"):
        return None
    offset = 8
    has_data = False
    for _ in range(len(data) // 12):
        if offset + 12 > len(data):
            break
        size, kind = struct.unpack_from(">I4s", data, offset)
        end = offset + 8 + size
        if end + 4 > len(data) or zlib.crc32(data[offset + 4 : end]) != int.from_bytes(
            data[end : end + 4]
        ):
            break
        if kind == b"IDAT" and size:
            has_data = True
        if kind == b"IEND":
            width, height = struct.unpack_from(">II", data, 16)
            if (
                has_data
                and not size
                and end + 4 == len(data)
                and 0 < min(width, height)
                and max(width, height) < 2**31
            ):
                return width, height
            break
        offset = end + 4
    return None


def display_error(attrs, size, linked):
    width, height = size
    w, h = (attrs.get(key, "").removesuffix("px") for key in ("width", "height"))
    if w and h and not all(re.fullmatch(r"[0-9]{1,9}", v) for v in (w, h)):
        return "cannot verify aspect ratio with both dimensions set"
    if w and h and abs(int(w) * height - int(h) * width) > max(size) / 2:
        return "wrong aspect ratio"
    if re.fullmatch(r"[0-9]{1,9}", w):
        shown = int(w)
    elif re.fullmatch(r"[0-9]{1,9}", h):
        shown = int(h) * width / height
    else:
        return None
    if shown <= 0 or (shown < min(240, width / 2) and not linked):
        return "tiny preview needs a link to the original"
    return None


def released(root: Path, tag: str, src: str, digest: bytes) -> bool:
    """Both translations may refer to the same verified release capture."""
    manifest = root / "assets/screens/releases.json"
    if manifest.resolve() != manifest:
        return False
    try:
        entry = json.loads(manifest.read_text(encoding="utf-8"))[tag]
        run = entry["run"] if "run" in entry else entry["runs"][src]
        return type(run) is int and run > 0 and entry["images"][src] == digest.hex()
    except (OSError, KeyError, TypeError, ValueError):
        return False


def check(root: Path) -> list[str]:
    root = root.resolve()
    errors = []
    seen = {}
    examples = {"en": set(), "ja": set()}
    names = {"en": set(), "ja": set()}
    for lang, page, other, suffix in [
        ("en", "README.md", "README.ja.md", ""),
        ("ja", "README.ja.md", "README.md", "-ja"),
    ]:
        path = root / page
        if not path.resolve().is_relative_to(root) or not path.is_file():
            errors.append(f"{page}: missing or outside repository")
            continue
        links, images = markup(path.read_text(encoding="utf-8-sig"))
        if other not in links:
            errors.append(f"{page}: link to {other} in first 20 lines required")
        header = f"assets/readme-header{suffix}.svg"
        if not images or local(images[0][0].get("src", "")) != header:
            errors.append(f"{page}: expected header {header} first")
        for attrs, href in images:
            src = local(attrs.get("src", ""))
            if src != header and "assets/screens" not in src.replace("\\", "/"):
                continue
            where = f"{page}: {src}"
            if not attrs.get("alt", "").strip():
                errors.append(f"{where}: missing alt")
            capture = re.fullmatch(r"assets/screens/(v0\.\d+\.\d+)/[a-z0-9-]+\.png", src)
            if (
                not capture
                and src != header
                and not re.fullmatch(rf"assets/screens/{lang}/[^/\\:\x00]+\.png", src)
            ):
                errors.append(f"{where}: invalid gallery path")
                continue
            target = root / src
            if target.resolve() != target or not target.is_file():
                errors.append(f"{where}: missing or redirected path")
                continue
            if src == header:
                continue
            data = target.read_bytes()
            size = png_size(data)
            if not size:
                errors.append(f"{where}: invalid PNG")
                continue
            digest = hashlib.sha256(data).digest()
            if capture:
                if not released(root, capture[1], src, digest) or href != src:
                    errors.append(f"{where}: link the full-size, verified release capture")
                if src in examples[lang]:
                    errors.append(f"{where}: duplicate example on the same page")
                examples[lang].add(src)
            else:
                names[lang].add(target.name)
            if digest in seen and (not capture or seen[digest] != src):
                errors.append(f"{where}: duplicate of {seen[digest]}")
            seen[digest] = src
            if problem := display_error(attrs, size, href == src):
                errors.append(f"{where}: {problem}")
        if len(names[lang]) < 6:
            errors.append(f"{page}: expected at least 6 distinct screenshots")
    if diff := examples["en"] ^ examples["ja"]:
        errors.append(f"release examples differ: {sorted(diff)}")
    if diff := names["en"] ^ names["ja"]:
        errors.append(f"gallery names differ: {sorted(diff)}")
    return errors


if __name__ == "__main__":
    problems = check(Path(__file__).resolve().parents[1])
    if problems:
        raise SystemExit("\n".join(problems))
    print("README galleries OK")
