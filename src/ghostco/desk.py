"""Local controls invoked only from an authenticated owner DM."""

import sqlite3
from typing import TYPE_CHECKING

from . import integrations, people, rules, skillbook, usage
from .ledger import Scope

if TYPE_CHECKING:
    from .router import Router

COMMANDS = frozenset(
    {"!models", "!desk", "!tools", "!identity", "!memory", "!rule", "!skill", "!usage"}
)
GUIDE = """本人用メニュー / Owner tools
!models　社員の実行先と切替 / Employee runtimes
!tools　接続先と権限 / Integrations and permissions
!identity show　社員と人格 / Employee identities
!memory　記憶の確認・許可・取消 / Memory controls
!skill　指示の審査・差分・復元 / Skill history and review
!rule　予定の判断を試す / Simulate a rule
!usage　この案件の実測と費用 / Usage and estimates
!consult 質問　新規DMで並列相談 / Consult several roles in a new DM
部屋の案件はリンとの該当DMの返信で管理します。実行の承認は別に必要です。"""


def respond(router: "Router", scope: Scope, text: str) -> str:
    cfg = router.settings
    if not scope.owner or (scope.site, scope.owner) != (cfg.site, cfg.owner):
        raise ValueError("unverified owner")
    command = text.split(maxsplit=1)[0]
    args = (cfg.home, scope.site, scope.owner, scope.channel, text)
    try:
        if command == "!models":
            if not router.harnesses:
                return "共通モデルを使用中です。担当別の登録は運用PCで ghostco harness install を使います。/ One shared model. Configure employee runtimes on the host."
            try:
                return router.harnesses.command(text, router.names)
            except ValueError as error:
                return str(error)
        if command == "!usage":
            job = router.ledger.latest(scope)
            if job is None:
                return "対象の依頼の返信欄に !usage と送ってください。"
            return usage.report(router.ledger, job.job_id, home=cfg.home)
        if command == "!tools":
            available = {
                key
                for key in ("model", "host", "browser", "team", "speakers", "office")
                if getattr(router, key) is not None
            }
            if router.harnesses:
                available.add("model")
            return integrations.describe(
                text, owner=cfg.owner, requester=scope.owner, available=available | {"mattermost"}
            )
        if command == "!skill":
            return skillbook.handle(*args)
        if command == "!rule":
            return rules.handle(*args)
        if command in {"!identity", "!memory"}:
            if not router.speakers or not router.office or not router.speakers.aliases:
                return "3人の社員Botを登録して本人確認を完了してください。"
            actors = {role.lower(): uid for role, uid in router.office.speaker_ids.items()}
            fields = text.split()
            if fields[:2] == ["!memory", "draft"] and len(fields) == 4:
                role, token = fields[2:]
                note = people.remember(*args[:4], role, actors.get(role, ""), token)
                if not note:
                    return "再利用を許可した記憶がありません。"
                return "依頼用の下書き（未送信）\n" + note
            return people.handle(*args, actors)
        return GUIDE.replace("リンとの", router.names.Coordinator + "との")
    except (OSError, ValueError, sqlite3.Error):
        return "管理情報を確認できません。!desk で操作方法を確認してください。"
