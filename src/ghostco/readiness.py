"""Check explicit clock conflicts in a direct request for scheduling advice.

The turn itself is the source of facts. Unverified model prose and earlier
turns cannot authorize a launch or establish completion of a prerequisite.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_TIME = re.compile(
    r"(?<![\d:])(?P<h>[01]?\d|2[0-3])\s*(?::(?P<m>[0-5]\d)(?![\d:])"
    r"|時(?:(?P<ja>[0-5]?\d)分|(?P<half>半))?(?!\d|間))"
    r"(?:\s*(?P<period>am|pm)\b)?",
    re.IGNORECASE,
)
_REQUEST = re.compile(
    r"可否|可能|できる|できます|大丈夫|よい|いい|間に合|判断|よろしい|どうす|しても[？?]"
    r"|\b(?:can|could|should|may|safe to|ready to|go ahead|feasible)\b",
    re.IGNORECASE,
)
_EVENT = r"(?:開場|開店|出荷|開演|運行開始|公開|リリース|\b(?:open(?:ing)?|ship(?:ping)?|launch|release)\b)"
_STEP = r"(?:設営|準備|点検|検査|審査|承認|搬入|納品|試験|テスト|(?:\b(?:setup|set-up|inspection|testing|review|approval|delivery|qa)\b))"
_WHEN = r"(?:は|が|の|を|も|に|時刻|予定|本日|今日|明日|当日|翌日|翌朝|最短|最速|早くて|早くても|まで|です|:|から|にて|\s|\b(?:can|will|is|at|by|for|earliest|be|scheduled)\b){0,12}"
_ACTION = r"(?:開始|完了|終了|合格|実施|予定|\b(?:starts?|begins?|finishes|ends?|completes?|complete|finish)\b)"
_TARGET_BEFORE = re.compile(_EVENT + _WHEN + r"$", re.IGNORECASE)
_TARGET_AFTER = re.compile(r"^\s*(?:の|に|からの|から)?\s*" + _EVENT, re.IGNORECASE)
_STEP_BEFORE = re.compile(
    _STEP + r"\s*(?:の|が|は|も)?\s*(?:" + _ACTION + r")?" + _WHEN + r"$", re.IGNORECASE
)
_STEP_AFTER = re.compile(
    r"^\s*(?:の|に|から|までに)?\s*" + _STEP + r"(?:の|が)?" + _ACTION, re.IGNORECASE
)
_ALSO_STARTING = re.compile(
    r"(" + _STEP + r")(?:の)?開始(?:も|と)" + _STEP + r"(?:の)?(?:完了|終了)" + _WHEN + r"$"
)
_DATES = re.compile(
    r"今日|明日|明後日|本日|翌[朝日]|前日|当日|[月火水木金土日]曜|\d+月\d+日|\d+日|午前|午後|昨[日夜]|今夜|夜中"
    r"|\d{1,4}[-/]\d{1,2}|\b(?:today|tomorrow|yesterday|tonight|overnight|next day|"
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|(?:[pceam][sd]t)|jst|gmt|utc)\b",
    re.IGNORECASE,
)
_UNITS = re.compile(r"(?<![\d,.-])([1-9]\d{0,6})台(?:が)?必要")
_READY = re.compile(r"(?:確認|検査)済み(?:の台数)?(?:は|が|:)?\s*([1-9]\d{0,6}|0)台")
_START = re.compile(r"開始|\b(?:starts?|begins?)\b", re.IGNORECASE)
_NOTICE = re.compile(
    r"社外案内|告知|案内|通知|\b(?:announce\w*|notic\w*|notif\w*)\b", re.IGNORECASE
)


def _minutes(m: re.Match[str]) -> int | None:
    hour = int(m["h"])
    if period := m["period"]:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if period.lower() == "pm" else 0)
    return hour * 60 + int(m["m"] or m["ja"] or (30 if m["half"] else 0))


def _clock(value: int) -> str:
    return f"{value // 60:02d}:{value % 60:02d}"


@dataclass(frozen=True)
class Conflict:
    english: bool
    event: str
    target: int
    prerequisite: int
    uncertain: bool
    inspection: bool
    setup: bool
    announcement: bool
    units: tuple[int, int] | None
    earliest: bool
    starting: str

    def checks(self) -> dict[str, str]:
        choices = {}
        if self.inspection:
            choices["QA"] = (
                "Check the final inspection result."
                if self.english
                else "検査の開始と合格を分けて確認してください。"
            )
        if self.setup:
            choices["SETUP"] = (
                "Verify actual setup completion."
                if self.english
                else "設営が完了したことを現場で確認してください。"
            )
        choices["TIME"] = (
            "Confirm the new start time."
            if self.english
            else "条件を満たした後に、改めて時刻を決めてください。"
        )
        return choices

    def instructions(self) -> str:
        return (
            "時刻の照合結果はアプリが表示します。新しい判断や実行はしません。"
            "質問の内容から、次に最優先で確認する項目を一つ選び、summary に選択肢の英字キーだけを返してください。"
            + str(self.checks())
        )

    def summary(self, priority: str = "") -> str:
        if self.uncertain:
            if self.english:
                return "Please confirm the date and time zone for both the prerequisite and the proposed start before deciding."
            return (
                "予定と前提作業がそれぞれ何日か、日付とタイムゾーンを確認してから判断してください。"
            )
        t, ready = _clock(self.target), _clock(self.prerequisite)
        if self.english:
            lines = [
                f"**Hold the {t} {self.event}.**",
                (
                    f"- {self.starting.capitalize()} starts at {ready}. Check the result before proceeding."
                    if self.starting
                    else f"- The prerequisite is scheduled for {ready}. Check completion before proceeding."
                ),
            ]
            if self.announcement:
                lines.append("- Keep the announcement on hold.")
        else:
            step = f"{self.starting}開始" if self.starting else "前提作業の予定"
            bound = "最短" if self.earliest else ""
            lines = [
                f"**{t}の{self.event}は見送りをおすすめします。**",
                f"- {step}は{bound}{ready}です。{t}には間に合いません。",
            ]
            if self.units:
                required, confirmed = self.units
                lines.append(
                    f"- 必要な{required}台のうち確認済みは{confirmed}台。残る{required - confirmed}台は検査合格を確認してください。"
                )
            if self.announcement:
                lines.append("- 社外案内は必要な確認が済むまで保留してください。")
        # The model can prioritize one of the applicable checks. Only the server
        # states the time comparison. Free-form model text never overrides it.
        choices = self.checks()
        return "\n".join(
            [*lines, "- " + choices.get(priority.strip(), next(iter(choices.values())))]
        )


def assess(question: str) -> Conflict | None:
    text = unicodedata.normalize("NFKC", question)
    if not _REQUEST.search(text):
        return None
    clocks = list(_TIME.finditer(text))
    if not 2 <= len(clocks) <= 12:
        return None
    events, conditions = [], []
    for index, match in enumerate(clocks):
        at = _minutes(match)
        if at is None:
            return None
        before = text[clocks[index - 1].end() if index else 0 : match.start()][-45:]
        after = text[match.end() : clocks[index + 1].start() if index + 1 < len(clocks) else None][
            :32
        ]
        event = _TARGET_BEFORE.search(before) or _TARGET_AFTER.match(after)
        condition = _STEP_BEFORE.search(before) or _STEP_AFTER.match(after)
        if event and not condition:
            label = re.search(_EVENT, event[0], re.IGNORECASE)[0]
            events.append((at, label))
        elif condition and not event:
            # A reported start is never a pass, even at the proposed opening time.
            start = _START.search(condition[0]) or re.match(r"\s*開始", after)
            name = re.search(_STEP, condition[0], re.IGNORECASE)[0] if start else ""
            if paired := _ALSO_STARTING.search(before):
                name = paired[1]
            conditions.append((at, name))
    if not conditions or not events:
        return None
    target, label = events[0]
    ready, starts = max(conditions)
    english = label.isascii()
    # A single date introducing the entire question can apply to both times.
    # Independent dates, relative transitions or zones need clarification.
    date_context = re.sub(
        r"^(?:リン[、,]\s*)?(?:(?:\d{4}年)?\d+月\d+日|本日|今日|明日)(?:の|、)?", "", text.strip()
    )
    ambiguous = (
        len(events) != 1
        or bool(_DATES.search(date_context.replace("当日", "")))
        or ready - target > 12 * 60
    )
    if not ambiguous and (ready < target or (ready == target and not starts)):
        return None
    required = _UNITS.findall(text) + re.findall(r"必要(?:な|数は)\s*([1-9]\d{0,6})台", text)
    confirmed = _READY.findall(text) + re.findall(
        r"(?<![\d,.-])([1-9]\d{0,6}|0)台(?:は|が)(?:確認|検査)済み", text
    )
    units = None
    if len(required) == len(confirmed) == 1 and int(required[0]) > int(confirmed[0]):
        units = int(required[0]), int(confirmed[0])
    return Conflict(
        english,
        label.lower(),
        target,
        ready,
        ambiguous,
        bool(re.search(r"検査|点検|inspection|\bQA\b", text, re.IGNORECASE)),
        bool(re.search(r"設営|設置|set-?up", text, re.IGNORECASE)),
        bool(_NOTICE.search(text)),
        units,
        bool(re.search(r"最短|早くて|最速", text)),
        starts,
    )
