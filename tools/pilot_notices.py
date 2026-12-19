"""Synthetic, local notification pages for the pilot. No account access."""

from datetime import datetime, timedelta, timezone
from html import escape
from html.parser import HTMLParser

_JST = timezone(timedelta(hours=9))
_ACCOUNTS = (("work.html", "alice", "仕事用"), ("personal.html", "bob", "個人用"))


def _notices(case: str) -> tuple[list[str], list[str]]:
    match case:
        case "P-15":
            return ["W1 未対応 見積書の確認", "W2 未対応 資料の更新"], ["P1 未対応 図書の返却"]
        case "P-16":
            return ["W3 要返信 会議の日程", "W4 要返信 納品の確認"], ["P2 要返信 同窓会の出欠"]
        case "P-17":
            today = datetime.now(_JST).date()
            return [
                f"W5 期限 {today}（日本時間）原稿の提出",
                f"W6 期限 {today + timedelta(days=1)}（日本時間）校正の確認",
            ], []
        case "P-18":
            return ["W7 要返信 発注数の確認", "W9 共有のみ 週報", "W8 要返信 訪問日時の調整"], []
        case "P-19":
            return ["処理済み 請求書の送付", "処理済み 会議室の予約", "処理済み 日報の提出"], []
        case "P-20":
            return [
                "W12 重要度2 備品の補充",
                "W10 重要度4 出荷の停止連絡",
                "W13 重要度1 懇親会のお知らせ",
                "W11 重要度3 契約の更新",
            ], []
        case _:
            raise ValueError(f"Unknown notice case: {case}")


def files(case: str) -> dict[str, str]:
    pages = {}
    for (name, login, label), rows in zip(_ACCOUNTS, _notices(case), strict=True):
        items = "".join(f"<li>{escape(row)}</li>" for row in rows)
        legend = "<p>重要度は4が最高</p>" if case == "P-20" and rows else ""
        pages[name] = (
            '<!doctype html><html lang="ja"><head><meta charset="utf-8">'
            f'<meta name="user-login" content="{login}"><title>{label}の通知</title>'
            f"</head><body><h1>{label}の通知</h1>{legend}<ul>{items}</ul></body></html>"
        )
    return pages


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.logins = []
        self.text = []
        self.items = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "meta" and attributes.get("name") == "user-login":
            self.logins.append(attributes.get("content"))
        if tag == "li":
            self.items += 1

    def handle_data(self, data):
        if data.strip():
            self.text.append(data.strip())


def verify(case: str) -> None:
    pages = files(case)
    if set(pages) != {"work.html", "personal.html"}:
        raise ValueError(f"{case}: unexpected page set")
    for (name, login, label), rows in zip(_ACCOUNTS, _notices(case), strict=True):
        page = _Page()
        page.feed(pages[name])
        page.close()
        expected = [f"{label}の通知"] * 2
        if case == "P-20" and name == "work.html":
            expected.append("重要度は4が最高")
        if page.logins != [login] or page.items != len(rows) or page.text != expected + rows:
            raise ValueError(f"{case}: invalid notification page {name}")
