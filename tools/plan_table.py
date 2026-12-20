"""Render the public work index from the tracked tasks and verify the pilot crosswalk."""

import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path

from tools.check_plan import ISSUES, PLANS


def meter(done: int, total: int) -> str:
    if not total:
        return "—"
    # Eighths of a cell distinguish individual tasks in a compact mobile bar.
    whole, eighths = divmod(80 * done // total, 8)
    partial = "▏▎▍▌▋▊▉"[eighths - 1] if eighths else ""
    bar = ("█" * whole + partial).ljust(10, "·")
    tenths = 1000 if done == total else min(999, round(1000 * done / total))
    return f"{bar} {tenths / 10:g}%"


def progress(tasks: list[dict[str, str]]) -> list[str]:
    states = Counter(row["state"] for row in tasks)
    active = [row for row in tasks if row["state"] != "対象外"]
    issues = {row["issue"] for row in active}
    groups = defaultdict(list)
    for row in active:
        groups[row["target"]].append(row["state"])

    def version_key(target):
        if target == "未定":
            return (1,)
        return (0, *map(int, target.removeprefix("v").split(".")))

    done = states["確認済み"]
    lines = [
        "## タスクの進捗",
        "",
        f"確認済み **{done} / {len(active)}**　`{meter(done, len(active))}`",
        "",
        (
            f"登録{len(tasks)}件のうち対象外{states['対象外']}件を除き、{len(issues)}件のIssueに紐づく作業を集計しました。"
            "同じIssueに複数の作業がある場合は行ごとに数えます。"
        ),
        "",
        " ・ ".join(
            f"{k} {states[k]}" for k in ("一部", "進行中", "計画", "検証待ち", "保留") if states[k]
        )
        or "対象の全行を確認しました。",
        "",
        "以下はこの版の作業表で受入条件を確認した行数です。GitHubのマイルストーン集計や自動試験の成功数は加算しません。",
        "",
        "| 目標 | 確認済み / 対象 | 進捗 |",
        "| --- | ---: | --- |",
    ]
    for target in sorted(groups, key=version_key):
        count, size = groups[target].count("確認済み"), len(groups[target])
        lines.append(f"| {target} | {count} / {size} | `{meter(count, size)}` |")
    return [*lines, "", "## 受入条件と根拠", ""]


def table(root: Path) -> str:
    def read(filename):
        with (root / "docs" / filename).open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream, strict=True))

    tasks = read("tracking/tasks.csv")
    refs = {r["task"]: [] for r in tasks}
    for filename in PLANS:
        for r in read(f"tracking/{filename}.csv"):
            refs[r["task"]].append(r["id"])
    for t in read("templates/acceptance.csv"):
        if int(t["試験ID"][3:]) <= 16:
            refs["SOLO"].append(t["試験ID"])
            refs["SOLOLAB"].append(t["試験ID"])
        refs["CREW"].append(t["試験ID"])
        refs["CREWLAB"].append(t["試験ID"])
    pilot = read("tracking/pilot-links.csv")
    expected = read("templates/pilot.csv")
    if [r["id"] for r in pilot] != [r["ID"] for r in expected]:
        raise ValueError("pilot-links.csv のIDと順序が試行用紙に一致しません")
    for n, r in enumerate(pilot, start=1):
        fixture = "pytest" if n <= 8 else "fixes" if n <= 14 else "notices"
        if (
            r
            != {
                "id": f"P-{n:02}",
                "primary": "GC-04" if n <= 14 else "GC-05",
                "first": "SOLO",
                "repeat": "CREW",
                "fixture": f"tools/pilot_{fixture}.py",
            }
            or not (root / r["fixture"]).is_file()
        ):
            raise ValueError(f"{r['id']} の試行先・課題・準備手順が不正です")
        for key in ("first", "repeat"):
            refs[r[key]].append(r["id"])
    refs["SCENARIOS"].extend(r["id"] for r in pilot)
    lines = [
        "# 開発タスクと受入条件",
        "",
        (
            "[現在の Issue](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues) · "
            "[マイルストーン](https://github.com/Sunwood-ai-labs/ghost-company-ai/milestones) · "
            "[リリース計画](roadmap.md) · [README](../README.md)"
        ),
        "",
        (
            "次の作業と検証結果は各 Issue で更新します。下表はこの版での判定です。担当は作業分野を示します。"
            "「確認済み」はその行の条件を満たした範囲に限ります。原典の全機能やスマホ実機での合格を意味しません。"
        ),
        "",
        *progress(tasks),
        "| Issue | 作業 | 担当 | 目標 | 状態 | 確認すること | 根拠 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in tasks:
        n = r["issue"]
        file = "../" + r["evidence"]
        lines.append(
            f"| [#{n}]({ISSUES}{n}) | {r['task']} | {r['owner']} | {r['target']} | "
            f"{r['state']} | {r['acceptance']} | [資料]({file}) |"
        )
    lines.extend(
        [
            "",
            "## 比較元からたどる",
            "",
            "Ghost Company v0.1.6 を基準にした静的な比較です。以降の変化は[版ごとの差](coverage.md)を参照してください。",
            "",
            (
                "- [Ghost Bot 65項目](tracking/ghost-plan.csv) と [M3 Code 74項目](tracking/m3-plan.csv) の行番号は"
                "[Ghost Bot の原典](ghost-bot-audit.md)・[M3 Code の原典](m3-code-audit.md)に対応します。"
            ),
            (
                "- [画面24件](tracking/screens.csv) は[原典の画面と遷移](ghost-pages.md)をもとに機能とは別に整理しました。"
                "操作の入口と移動先をひとつずつ確認します。"
            ),
            (
                "- [元キットの10課題](tracking/kit-plan.csv) に対する[受入試験24件](templates/acceptance.csv)には"
                "元の課題 ID があります。AT-18 は本人 DM だけを受け付ける既定構成で確認し、許可した部屋の拡張は別に試験します。"
            ),
            (
                "- [スマホ試行20件](templates/pilot.csv)には課題 ID がないため[対応表](tracking/pilot-links.csv)を作成しました。"
                "実行と修正は GC-04、通知の照会は GC-05 を主な検証先にした開発側の分類です。SOLO と CREW は任意調査です。"
                "[自動検査](self-checks.md)の結果を[本人による試行](acceptance.md)には含めません。"
            ),
            "",
            "## 作業ごとの確認範囲",
            "",
            "| 作業 | 比較項目・画面・試験の ID |",
            "| --- | --- |",
        ]
    )
    for key, ids in refs.items():
        if ids:
            lines.append(f"| {key} | {', '.join(ids)} |")
    lines.extend(
        [
            "",
            "## 更新手順",
            "",
            (
                "1. [Issue を作成](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/new/choose)し、"
                "Mattermost の入口、対象者、操作後の状態、検証条件を書きます。"
            ),
            "2. [作業一覧](tracking/tasks.csv)に担当分野と Issue を登録します。比較項目の割り当てや根拠が変わるときは該当 CSV も更新します。",
            (
                "3. `python -m tools.plan_table` でこのページを再生成し、`python -m tools.check_plan` と "
                "`python -m tools.plan_table --check` で照合します。"
            ),
            "4. 実際に試した環境、公開版、残った差を Issue に残します。確認条件を満たしたものだけを閉じます。",
            (
                "5. `python -m tools.check_milestones` で GitHub の公開マイルストーンと所属する Issue・PR の件数を照合します。"
                "読み取り専用です。差があれば終了コード1、取得・形式エラーは2を返します。"
            ),
            "",
        ]
    )
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    root = Path(__file__).resolve().parents[1]
    path = root / "docs/tasks.md"
    rendered = table(root)
    if parser.parse_args().check:
        if path.read_text(encoding="utf-8") != rendered:
            raise SystemExit("docs/tasks.md を python -m tools.plan_table で更新してください")
    else:
        path.write_text(rendered, encoding="utf-8", newline="\n")
