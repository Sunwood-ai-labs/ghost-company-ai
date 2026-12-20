"""Check repository-local documentation links and optional release metadata."""

import argparse
import re
import tomllib
from pathlib import Path
from urllib.parse import unquote

LINK = re.compile(
    r"""\]\((<[^>]+>|(?:[^\s()]|\([^()]*\))+)(?:\s+["'][^)]*["'])?\)"""
    r"""|<img\b[^>]*?\ssrc\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))"""
    r"""|^ {0,3}\[[^\]]+\]:\s*(<[^>]+>|\S+)""",
    re.IGNORECASE | re.MULTILINE,
)


def prose(path):
    fence = ""
    lines = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        marker = re.match(r" {0,3}(`{3,}|~{3,})", line)
        if fence:
            if line.strip().startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
        elif marker:
            fence = marker[1]
        elif not line.startswith(("    ", "\t")):
            lines.append(line)
            continue
        lines.append("")
    return re.sub(
        r"<!--.*?-->", lambda m: "\n" * m[0].count("\n"), "\n".join(lines), flags=re.DOTALL
    )


def anchors(path):
    seen = set()
    for title in re.findall(r"^ {0,3}#{1,6}[ \t]+(.+)$", prose(path), re.MULTILINE):
        title = re.sub(r"\[([^]]+)\]\([^)]+\)|<[^>]+>", r"\1", title)
        base = re.sub(r"[^\w -]", "", title.strip().lower()).replace(" ", "-")
        slug = base
        for n in range(1, len(seen) + 2):
            if slug not in seen:
                break
            slug = f"{base}-{n}"
        seen.add(slug)
    return seen


def check(root: Path, tag: str | None = None) -> list[str]:
    root = root.resolve()
    errors = []
    readme = root / "README.md"
    docs = root / "docs"
    readmes = [readme]
    japanese = root / "README.ja.md"
    if japanese.exists():
        readmes.append(japanese)
    pages = [*readmes, root / "CONTRIBUTING.md"]
    if docs.resolve().is_relative_to(root):
        pages.extend(sorted(docs.rglob("*.md")))
    headings = {}
    for page in pages:
        name = page.relative_to(root).as_posix()
        if not page.resolve().is_relative_to(root) or not page.is_file():
            errors.append(f"{name}: missing or outside repository")
            continue
        body = re.sub(r"(`+).*?\1", "", prose(page))
        for match in LINK.finditer(body):
            url = next(g for g in match.groups() if g is not None).strip("<>")
            if re.match(r"//|[a-zA-Z][\w+.-]+:", url):
                continue
            path, _, fragment = url.partition("#")
            path = unquote(path.partition("?")[0]).replace("\\", "/")
            target = page.parent / path if path else page
            location = f"{name}:{body.count(chr(10), 0, match.start()) + 1}: {url}"
            if path.startswith("/") or ":" in path or not target.resolve().is_relative_to(root):
                errors.append(f"{location} outside repository")
            elif not target.exists() or (match[0].startswith("<") and not target.is_file()):
                errors.append(f"{location} missing target")
            elif fragment and target.suffix.lower() == ".md" and target.is_file():
                if target not in headings:
                    headings[target] = anchors(target)
                if unquote(fragment) not in headings[target]:
                    errors.append(f"{location} missing anchor")

    if tag is not None:
        if not re.fullmatch(r"v0\.[0-9]+\.[0-9]+", tag):
            return errors + ["expected --tag v0.x.y"]
        project = root / "pyproject.toml"
        release = docs / "releases" / f"{tag}.md"
        if not project.resolve().is_relative_to(root) or not project.is_file():
            errors.append("missing pyproject.toml")
        elif tomllib.loads(project.read_text("utf-8")).get("project", {}).get("version") != tag[1:]:
            errors.append(f"pyproject.toml version must match {tag}")
        pattern = re.compile(rf"(?<!\w){re.escape(tag)}(?![\w-]|\.\d)")
        for page in readmes:
            if (
                page.resolve().is_relative_to(root)
                and page.is_file()
                and not pattern.search(page.read_text("utf-8"))
            ):
                errors.append(f"{page.name} must mention {tag}")
        if not release.resolve().is_relative_to(root) or not release.is_file():
            errors.append(f"missing docs/releases/{tag}.md")
    return errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag")
    problems = check(Path.cwd(), parser.parse_args().tag)
    for problem in problems:
        print(problem)
    raise SystemExit(int(bool(problems)))
