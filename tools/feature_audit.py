"""Regenerate the pinned comparisons and check line references against source checkouts."""

from __future__ import annotations

import argparse
import csv
import io
import re
from collections import Counter
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
PINS = {
    "ghost": ("EvolvingLMMs-Lab/the-harness", "85f00a9693fcbea727bb796b3371e8ecfb4cdabd"),
    "m3": ("MiaAI-Lab/m3code", "b04a1049af3a1d33ac37f7da6d01d90894575278"),
    "local": ("Sunwood-ai-labs/ghost-company-ai", "fb4f9e66f18c50998b78480da74aa1d0bd282d63"),
}
STATUS = ("相当", "一部", "未実装", "対象外", "未検証")
TABLES = {
    "ghost": ("Ghost Bot の機能", 82),
    "m3": ("M3 Code の機能", 94),
    "ghost-commands": ("Ghost Bot のコマンド", 132),
    "m3-tools": ("M3 Code のツール定義", 94),
}
FEATURES = ["id", "feature", "source", "status", "entry", "scope", "local", "test"]
OPERATIONS = ["name", "source", "related", "status", "notes"]


def validate_ref(value, project, dirs, cache):
    ref = re.fullmatch(r"([A-Za-z0-9_.@/-]+):([1-9][0-9]*)", value)
    if not ref or any(x in ("", ".", "..") for x in value.split(":")[0].split("/")):
        raise ValueError(f"Invalid {project} reference {value!r}")
    name, line = ref.groups()
    if project in dirs:
        root = dirs[project].resolve(strict=True)
        path = (root / name).resolve(strict=True)
        if not path.is_relative_to(root):
            raise ValueError("Reference outside the selected project")
        if path not in cache:
            cache[path] = len(path.read_bytes().splitlines())
        if int(line) > cache[path]:
            raise ValueError(f"Missing line in {project} {value}")


def load(folder, dirs):
    tables = {}
    cache = {}
    for slug, (_, size) in TABLES.items():
        product = slug.split("-")[0]
        dimension = slug == product
        prefix = {"ghost": "GB", "m3": "M3"}[product]
        f = folder / (slug + ".csv")
        reader = csv.DictReader(io.StringIO(f.read_text(encoding="utf-8-sig"), newline=""))
        cols = FEATURES if dimension else OPERATIONS
        if reader.fieldnames != cols:
            raise ValueError(f"Unexpected columns in {slug}")
        rows = list(reader)
        if len(rows) != size:
            raise ValueError(f"Expected {size} entries in {slug}")
        entities = set()
        for i, row in enumerate(rows, 1):
            at = f"{slug} CSV record {i}"
            if None in row or any(
                v is None
                or any(c in v for c in "\n\r<>")
                or v.strip() != v
                or not v
                and k != "test"
                for k, v in row.items()
            ):
                raise ValueError(f"Missing or unsafe field in {at}")
            entity = row["feature" if dimension else "name"]
            if entity in entities or row["status"] not in STATUS:
                raise ValueError(f"Duplicate feature or invalid status at {at}")
            entities.add(entity)
            validate_ref(row["source"], product, dirs, cache)
            if dimension:
                if row["id"] != f"{prefix}-{i:02d}" or not row["scope"].endswith("。"):
                    raise ValueError(f"Invalid feature ID or incomplete text at {at}")
                validate_ref(row["local"], "local", dirs, cache)
                if row["test"]:
                    validate_ref(row["test"], "local", dirs, cache)
            elif row["related"] not in {x["id"] for x in tables[product]} or not row[
                "notes"
            ].endswith("。"):
                raise ValueError(f"Unresolved feature or incomplete note at {at}")
        tables[slug] = rows
    lookup = {r["name"]: r for r in tables["ghost-commands"]}
    aliases = [v for name, v in lookup.items() if name.startswith("agent ")]
    if len(aliases) != 39:
        raise ValueError("Incorrect alias count")
    for row in aliases:
        paired = lookup.get("ghost " + row["name"][6:])
        if not paired or any(row[k] != paired[k] for k in ("source", "related", "status")):
            raise ValueError("Alias points to a different action")
    return tables


def cite(product, ref, label):
    if not ref:
        return "—"
    name, line = ref.split(":")
    repo, sha = PINS[product]
    url = f"https://github.com/{repo}/blob/{sha}/{quote(name)}#L{line}"
    return f"[{label}]({url})"


def counts(name, rows):
    tally = Counter(row["status"] for row in rows)
    return "| " + " | ".join([name, str(len(rows)), *(str(tally[s]) for s in STATUS)]) + " |"


def escape(value):
    return value.replace("|", r"\|").replace("`", r"\`").replace("@", "&#64;")


def render(tables):
    bar = [
        "| 比較する項目 | 合計 | 相当 | 一部 | 未実装 | 対象外 | 未検証 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    summary = list(bar)
    for slug, rows in tables.items():
        title = TABLES[slug][0]
        product = slug.split("-")[0]
        label = f"[{title}]({slug}.md)"
        summary.append(counts(label, rows))
        if slug == "ghost-commands":
            summary.append(
                counts(
                    "上記のうち agent 別名を除く",
                    [r for r in rows if not r["name"].startswith("agent ")],
                )
            )
        lines = [
            f"# {title}と Ghost Company v0.3.0",
            "",
            f"[判定基準と現行版への変更点](../comparison.md) · [CSV形式]({slug}.csv) · [全表の集計](counts.md)",
            "",
            *bar,
            counts(title, rows),
            "",
            "判定は公開時点のソースに基づきます。リンクは検査した版の該当行を開きます。",
            "",
        ]
        if product == slug:
            lines += [
                "「関連する入口」には、機能がない場合の代替操作や比較対象も含みます。関連試験は制限の確認を含み、機能全体の合格を意味しません。",
                "",
                "| ID | 原典の操作 | 判定 | 関連する入口 | Ghost Company でできることと制約 | 実装・関連試験 |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
            for row in rows:
                entry = cite(product, row["source"], escape(row["feature"]))
                local = cite(
                    "local",
                    row["local"],
                    "実装" if not row["local"].startswith("docs/") else "資料",
                )
                test = cite("local", row["test"], "試験")
                lines.append(
                    f"| {row['id']} | {entry} | {row['status']} | {escape(row['entry'])} | {escape(row['scope'])} | {local} {test} |"
                )
        else:
            if product == "ghost":
                lines += [
                    "名称が agent で始まる39件は ghost の別名です。機能数への重複加算はしていません。",
                    "",
                ]
            else:
                lines += [
                    "公開ソース上のツール定義です。クライアント・権限・設定によって利用時に見えるツールは変わります。",
                    "",
                ]
            lines += ["| 上流の操作 | 機能表 | 判定 | 差分 |", "| --- | --- | --- | --- |"]
            for row in rows:
                entry = cite(product, row["source"], "`" + row["name"] + "`")
                lines.append(
                    f"| {entry} | [{row['related']}]({product}.md) | {row['status']} | {escape(row['notes'])} |"
                )
        yield slug + ".md", "\n".join(lines) + "\n"
    yield (
        "counts.md",
        "\n".join(
            [
                "# Ghost Company v0.3.0 の機能比較",
                "",
                "[判定基準と実行結果](../comparison.md)",
                "",
                *summary,
                "",
                "機能、コマンド、ツールは異なる単位です。表をまたぐ合計や互換率は算出していません。",
                "",
            ]
        ),
    )


def check(root, dirs, write=False):
    folder = root / "docs" / "comparison"
    tables = load(folder, dirs)
    errors = []
    for name, content in render(tables):
        path = folder / name
        if write:
            path.write_text(content, encoding="utf-8", newline="\n")
        elif not path.is_file() or path.read_text(encoding="utf-8") != content:
            errors.append("Stale comparison " + name)
    index = (root / "docs" / "comparison.md").read_text(encoding="utf-8")
    for slug, rows in tables.items():
        line = counts(f"[{TABLES[slug][0]}](comparison/{slug}.md)", rows)
        if index.count(line) != 1:
            errors.append(f"Summary mismatch for {slug}")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    for key in PINS:
        parser.add_argument("--" + key, type=Path)
    args = parser.parse_args()
    dirs = {k: vars(args)[k] for k in PINS if vars(args)[k]}
    if dirs and len(dirs) != 3:
        parser.error("Provide all three pinned source directories")
    errors = check(ROOT, dirs, args.write)
    for error in errors:
        print(error)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
