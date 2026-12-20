"""計画、監査表、受入試験の参照をオフラインで検査する。"""

import csv
import io
import re
from pathlib import Path, PureWindowsPath

PLANS = {
    "ghost-plan": ("GB", 65),
    "m3-plan": ("M3", 74),
    "kit-plan": ("GC", 10),
    "screens": ("UI", 24),
}
PLAN_HEADER = "id,task,status,observation,evidence"
TASK_HEADER = "task,issue,owner,target,state,acceptance,evidence"
ISSUES = "https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/"


def check(root: Path) -> list[str]:
    root = root.resolve()
    errors = []

    def read(name):
        try:
            return (root / name).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            errors.append(f"{name}: 読み込み失敗 {exc}")
            return ""

    def rows(name, header, *, template=False):
        reader = csv.reader(io.StringIO(read(name)), strict=True)
        try:
            fields = next(reader, [])
            required = header.split(",")
            if (not template and fields != required) or (
                template and any(fields.count(key) != 1 for key in required)
            ):
                errors.append(f"{name}: ヘッダ不正（必要な列 {header}）")
                return
            for values in reader:
                where = f"{name}:{reader.line_num}"
                if len(values) != len(fields):
                    errors.append(f"{where}: 列数不正（期待 {len(fields)}、実際 {len(values)}）")
                    continue
                yield where, dict(zip(fields, values))
        except csv.Error as exc:
            errors.append(f"{name}:{reader.line_num}: CSV形式不正 {exc}")

    def evidence(where, value):
        path = root / value
        try:
            valid = (
                bool(value.strip())
                and not PureWindowsPath(value).anchor
                and path.resolve(strict=True).is_relative_to(root)
                and path.is_file()
            )
        except (OSError, RuntimeError, ValueError):
            valid = False
        if not valid:
            errors.append(f"{where}: 証跡がリポジトリ内の相対ファイルではありません {value!r}")

    def ids(name, values, prefix, count):
        expected = {f"{prefix}-{n:02}" for n in range(1, count + 1)}
        seen = set()
        for value in values:
            if value in seen:
                errors.append(f"{name}: ID重複 {value}")
            if value not in expected:
                errors.append(f"{name}: 不正なID {value!r}")
            seen.add(value)
        if missing := expected - seen:
            errors.append(f"{name}: 欠番 {', '.join(sorted(missing))}")
        return seen & expected

    roadmap = read("docs/roadmap.md")
    tickets = read("docs/tasks.md")
    tasks = set()
    for where, row in rows("docs/tracking/tasks.csv", TASK_HEADER):
        task = row["task"]
        if not re.fullmatch("[A-Z0-9]+", task):
            errors.append(f"{where}: taskは大文字英数字が必要 {task!r}")
        if task in tasks:
            errors.append(f"{where}: task重複 {task}")
        tasks.add(task)
        for key in ("owner", "acceptance"):
            if not row[key].strip():
                errors.append(f"{where}: {key}は必須")
        issue = row["issue"]
        if not re.fullmatch("[1-9][0-9]*", issue):
            errors.append(f"{where}: Issue番号は正整数が必要 {issue!r}")
        elif not re.search(re.escape(ISSUES + issue) + r"(?![A-Za-z0-9_/.-])", tickets):
            errors.append(f"{where}: docs/tasks.md にIssue URLなし {ISSUES}{issue}")
        version = row["target"]
        if version not in {"未定", "対象外"}:
            if not re.fullmatch(r"v0\.[0-9]+\.[0-9]+", version):
                errors.append(f"{where}: target不正 {version!r}")
            elif not re.search(
                r"(?<![A-Za-z0-9])" + re.escape(version) + r"(?![0-9]|\.\d)", roadmap
            ):
                errors.append(f"{where}: docs/roadmap.md に版番号なし {version}")
        state = row["state"]
        if state not in {"計画", "進行中", "検証待ち", "一部", "確認済み", "対象外", "保留"}:
            errors.append(f"{where}: state不正 {state!r}")
        if row["evidence"] or state == "確認済み":
            evidence(where, row["evidence"])

    plans = {}
    for stem, (prefix, count) in PLANS.items():
        name = f"docs/tracking/{stem}.csv"
        values = []
        for where, row in rows(name, PLAN_HEADER):
            values.append(row["id"])
            if row["task"] not in tasks:
                errors.append(f"{where}: 不明なtask {row['task']!r}")
            if row["status"] not in {"相当", "一部", "未実装", "対象外", "未検証"}:
                errors.append(f"{where}: status不正 {row['status']!r}")
            evidence(where, row["evidence"])
        plans[prefix] = ids(name, values, prefix, count)

    for stem, name in (
        ("ghost-plan", "docs/ghost-bot-audit.md"),
        ("m3-plan", "docs/m3-code-audit.md"),
    ):
        prefix, count = PLANS[stem]
        numbers = re.findall(r"^[ \t]*\|[ \t]*([0-9]+)[ \t]*\|", read(name), re.MULTILINE)
        ids(name, [f"{prefix}-{n.zfill(2)}" for n in numbers], prefix, count)

    name = "docs/templates/acceptance.csv"
    tests = []
    for where, row in rows(name, "試験ID,課題ID", template=True):
        tests.append(row["試験ID"])
        if row["課題ID"] not in plans["GC"]:
            errors.append(f"{where}: 不明な課題ID {row['課題ID']!r}")
    ids(name, tests, "AT", 24)
    name = "docs/templates/pilot.csv"
    ids(name, [row["ID"] for _, row in rows(name, "ID", template=True)], "P", 20)
    return errors


if __name__ == "__main__":
    failures = check(Path(__file__).resolve().parents[1])
    for failure in failures:
        print(failure)
    raise SystemExit(int(bool(failures)))
