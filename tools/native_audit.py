"""Check the Ghost Bot comparison and render its evidence index."""

from __future__ import annotations

import argparse
import csv
import re
from collections import Counter
from pathlib import Path

from ghostco.native_lock import REVISION
from tools.feature_audit import PINS, ROOT, cite, escape, validate_ref

FIELDS = ["id", "feature", "source", "entry", "evidence", "observed", "limit", "tests", "issue"]
ENTRIES = {"純正SDK", "本人DM", "端末", "管理画面", "本人DM・SDK", "管理画面・SDK", "端末・SDK"}
LEVELS = {
    "実操作": "実際の画面・DM・端末で操作し、応答や保存結果を確認。試験データの条件は各行に記載。",
    "隔離実測": "専用の保存先で純正の処理を呼び、結果や再読込を確認。",
    "条件代替": "純正の処理を呼び、時計・応答・接続先などの一部を試験用に置換。",
    "一部確認": "項目内の一部の操作を確認。残る条件は各行の右側に記載。",
}
PROJECT = "https://github.com/Sunwood-ai-labs/ghost-company-ai"


def read(path, fields=None):
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if fields and reader.fieldnames != fields:
            raise ValueError(f"Unexpected columns in {path.name}")
        data = list(reader)
    if len(data) != 82:
        raise ValueError(f"Expected 82 items in {path.name}")
    return data


def validate(root, upstream):
    if REVISION != PINS["ghost"][1]:
        raise ValueError("The installed revision no longer matches the feature comparison")
    folder = root / "docs/comparison"
    original = read(folder / "ghost.csv")
    baseline = read(folder / "ghost-v070.csv")
    data = read(folder / "ghost-v080.csv", FIELDS)
    dirs = {"ghost": upstream} if upstream else {}
    cache = {}
    for index, (row, ref, old) in enumerate(zip(data, original, baseline, strict=True), 1):
        feature = f"GB-{index:02d}"
        if None in row or not all(
            v and v == v.strip() and "\n" not in v and "\r" not in v for v in row.values()
        ):
            raise ValueError(f"{feature} needs one nonempty value per field")
        if row["id"] != feature or any(
            row[col] != ref[col] or row[col] != old[col] for col in ("id", "feature", "source")
        ):
            raise ValueError(f"Changed feature or source at {feature}")
        if row["issue"] != old["issue"] or not re.fullmatch(r"8[89]|9[0-3]", row["issue"]):
            raise ValueError(f"Wrong issue for {feature}")
        if row["entry"] not in ENTRIES or row["evidence"] not in LEVELS:
            raise ValueError(f"Unknown entry or evidence type at {feature}")
        validate_ref(row["source"], "ghost", dirs, cache)
        files = row["tests"].split()
        if len(files) != len(set(files)):
            raise ValueError(f"Repeated evidence at {feature}")
        for name in files:
            path = root / name
            if (
                not re.fullmatch(r"(?:tools/lab_native_|tests/test_native_)[a-z0-9_]+\.py", name)
                or not path.is_file()
                or not path.resolve().is_relative_to(root.resolve())
                or not path.stat().st_size
            ):
                raise ValueError(f"Invalid evidence at {feature}: {name}")
    return data


def render(data):
    totals = Counter(row["evidence"] for row in data)
    lines = [
        "# Ghost Bot の82項目をどこまで確認したか",
        "",
        "[操作方法](../ghost-runtime.md) · [v0.7.0 時点](ghost-v070.md) · [CSV](ghost-v080.csv)",
        "",
        (
            f"v0.8.0 は [The Harness の固定版](https://github.com/{PINS['ghost'][0]}/tree/{REVISION}) を使います。"
            "各行に、操作した場所、観測できた結果、まだ確かめていない条件を記録しました。"
            "区分は確認方法を表します。82件をそのまま機能の達成数として数えることはできません。"
        ),
        "",
        "| 確認方法 | 件数 | 条件 |",
        "| --- | ---: | --- |",
        *(f"| {level} | {totals[level]} | {note} |" for level, note in LEVELS.items()),
        "",
        (
            "本人DMは登録した依頼主だけが利用できます。端末、純正SDK、管理画面は運用者向けです。"
            "いずれの確認も、実アカウントの認証や連続運転の成否を保証しません。"
        ),
        "",
        (
            f"[共同作業の検証 #94]({PROJECT}/issues/94) では、"
            "[本人DMで4役が計7回実際にモデルを呼んだ試験](../../tools/lab_native_office.py)と"
            "[5部署17人の振り分けや集計を固定手順で行った試験](../../tools/lab_native_company.py)を分けました。"
            "[実時計と5担当の試験](../../tools/lab_native_shift.py)では、時刻指定の1回と代表5人の回答にローカルモデルを使いました。"
            "到着予定の8台を合格に含めた報告を検品担当が退け、受付は28台中19台が合格で9台不足と回答しました。"
        ),
        "",
        "| ID | 機能と出典 | 操作場所 | 確認方法 | 観測結果 | 制約と未確認の条件 | 試験と課題 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in data:
        links = []
        for name in row["tests"].split():
            slug = Path(name).stem.removeprefix("lab_native_").removeprefix("test_native_")
            links.append(f"[{slug}](../../{name})")
        issue = row["issue"]
        links.append(f"[#{issue}]({PROJECT}/issues/{issue})")
        fields = [
            row["id"],
            cite("ghost", row["source"], escape(row["feature"])),
            row["entry"],
            row["evidence"],
            escape(row["observed"]),
            escape(row["limit"]),
            " · ".join(links),
        ]
        lines.append("| " + " | ".join(fields) + " |")
    return "\n".join(lines) + "\n"


def check(root, upstream=None, *, write=False):
    text = render(validate(root, upstream))
    report = root / "docs/comparison/ghost-v080.md"
    if write:
        report.write_text(text, encoding="utf-8", newline="\n")
    elif not report.is_file() or report.read_text(encoding="utf-8") != text:
        return ["Run python -m tools.native_audit --write to refresh the comparison"]
    return []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument(
        "--upstream", type=Path, help="Checkout for verifying upstream line numbers"
    )
    args = parser.parse_args()
    try:
        errors = check(ROOT, args.upstream, write=args.write)
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        parser.error(str(exc))
    for message in errors:
        print(message)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
