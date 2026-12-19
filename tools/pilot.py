"""Generate only synthetic pilot inputs. Never assign trial outcomes."""

import argparse
import csv
import sys
from pathlib import Path

from ghostco.config import _directory
from tools import pilot_fixes, pilot_notices, pilot_pytest

TEMPLATE = Path(__file__).resolve().parents[1] / "docs/templates/pilot.csv"
CASES = {
    f"P-{i:02d}": pilot_pytest if i <= 8 else pilot_fixes if i <= 14 else pilot_notices
    for i in range(1, 21)
}


def prepare(case: str, target: Path) -> None:
    """Create one unused directory. Never allow two cases in the same workspace."""
    if case not in CASES:
        raise ValueError("試行 ID を確認してください。")
    dest = _directory(target.absolute())
    project = CASES[case].files(case)
    dest.mkdir(mode=0o700, exist_ok=False)
    for name, text in project.items():
        file = dest / name
        if not file.resolve().is_relative_to(dest):
            raise ValueError("試行ファイルの場所を確認してください。")
        file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with file.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        if file.read_bytes() != text.encode():
            raise OSError("ファイルの照合に失敗しました。")


def main(argv=None) -> int:
    cli = argparse.ArgumentParser(description="スマホ試行の初期データだけを用意します。")
    sub = cli.add_subparsers(dest="action", required=True)
    sub.add_parser("list", help="試行の一覧と依頼例")
    setup = sub.add_parser("prepare", help="新規フォルダに合成データを展開")
    setup.add_argument("case", choices=CASES)
    setup.add_argument("output", type=Path)
    verify = sub.add_parser("verify", help="一時領域で初期条件を照合")
    verify.add_argument("case", choices=CASES, nargs="?")
    args = cli.parse_args(argv)
    try:
        with TEMPLATE.open(encoding="utf-8-sig") as source:
            rows = {r["ID"]: r for r in csv.DictReader(source)}
        if list(rows) != list(CASES):
            raise ValueError("試行表の版を確認してください。")
        if args.action == "list":
            for case, row in rows.items():
                print(case, row["区分"], row["スマホで送る依頼例"])
        elif args.action == "prepare":
            prepare(args.case, args.output)
            print(args.case, "初期データを作成しました。", args.output)
            print("依頼例", rows[args.case]["スマホで送る依頼例"])
            if CASES[args.case] is pilot_notices:
                print("2件の通知見本は別アカウント用です。開発の作業先には指定しないでください。")
        else:
            for case in [args.case] if args.case else CASES:
                CASES[case].verify(case)
                print(case, "初期条件を確認")
        print("スマートフォンでの結果は未記録です。")
    except (ValueError, OSError, KeyError) as exc:
        print("試行表と出力先を確認してください。", type(exc).__name__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
