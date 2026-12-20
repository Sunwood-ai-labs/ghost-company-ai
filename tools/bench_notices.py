"""LAB ONLY. Scripted extraction from synthetic pilot pages, with no model calls."""

from datetime import datetime, timedelta, timezone

from tools import pilot_notices

_JST = timezone(timedelta(hours=9))


def profile(case: str) -> str:
    if case not in {"P-15", "P-16", "P-17", "P-18", "P-19", "P-20"}:
        raise ValueError("Unknown notice case")
    return "personal" if case == "P-16" else "work"


def _group(label: str, items: list[str]) -> str:
    return f"{label}{len(items)}件 " + "、".join(items)


def summarize(case: str, text: str) -> str:
    personal = profile(case) == "personal"
    heading = "個人用の通知" if personal else "仕事用の通知"
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    prefix = [heading]
    if case == "P-20":
        prefix.append("重要度は4が最高")
    rows = lines[len(prefix) :]
    # Only allow complete synthetic fixtures, including subjects, in any list order.
    expected = pilot_notices._notices(case)[int(personal)]
    if lines[: len(prefix)] != prefix or sorted(rows) != sorted(expected):
        raise ValueError("Unexpected notification page")

    if case == "P-19":
        count = sum(row.startswith("未処理 ") for row in rows)
        return f"未処理{count}件"

    entries = [row.split(" ", 2) for row in rows]
    if case == "P-20":
        ranked = sorted(entries, key=lambda item: int(item[1].removeprefix("重要度")), reverse=True)
        return _group("重要度上位", [f"{key} {body}" for key, _, body in ranked[:3]])
    if case == "P-17":
        today = datetime.now(_JST).date().isoformat()
        due = []
        for key, _, body in entries:
            day, subject = body.split("（日本時間）")
            if day == today:
                due.append(f"{key} {subject}")
        if len(due) != 1:
            raise ValueError("JST date changed during extraction")
        return _group(f"{today}（日本時間）期限", due)

    labels = {
        "P-15": ("未対応",),
        "P-16": ("要返信",),
        "P-18": ("要返信", "共有のみ"),
    }
    return "\n".join(
        _group(label, sorted(f"{key} {body}" for key, status, body in entries if status == label))
        for label in labels[case]
    )


def validate(case: str, answer: str) -> None:
    """Check the entire scripted response against a separate, exact pilot oracle."""
    today = datetime.now(_JST).date()
    expected = {
        "P-15": "未対応2件 W1 見積書の確認、W2 資料の更新",
        "P-16": "要返信1件 P2 同窓会の出欠",
        "P-17": f"{today}（日本時間）期限1件 W5 原稿の提出",
        "P-18": "要返信2件 W7 発注数の確認、W8 訪問日時の調整\n共有のみ1件 W9 週報",
        "P-19": "未処理0件",
        "P-20": "重要度上位3件 W10 出荷の停止連絡、W11 契約の更新、W12 備品の補充",
    }
    if case not in expected or answer != expected[case]:
        raise ValueError("Unexpected scripted notice answer")
