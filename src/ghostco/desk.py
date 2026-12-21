"""Local controls invoked only from an authenticated owner DM."""

import sqlite3
from typing import TYPE_CHECKING

from . import briefs, forge_config, integrations, people, rules, skillbook, usage
from .ledger import Scope

if TYPE_CHECKING:
    from .router import Router

COMMANDS = frozenset(
    {"!models", "!desk", "!tools", "!identity", "!memory", "!rule", "!skill", "!usage"}
)


def respond(router: "Router", scope: Scope, text: str) -> str | briefs.Brief:
    cfg = router.settings
    if not scope.owner or (scope.site, scope.owner) != (cfg.site, cfg.owner):
        raise ValueError("unverified owner")
    command = text.split(maxsplit=1)[0]
    args = (cfg.home, scope.site, scope.owner, scope.channel, text)
    try:
        if command == "!models":
            if not router.harnesses:
                return briefs.Brief(
                    "**全員が共通モデルを使用中です**\n担当ごとに選ぶには、運用PCで `ghostco harness install` を使って接続先を登録してください。",
                    "**Everyone uses one shared model**\nTo choose by role, register connections on the host with `ghostco harness install`.",
                    "help",
                )
            try:
                return router.harnesses.reply(text, router.names)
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
            if forge_config.optional(cfg.home):
                available.add("repo")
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
        return briefs.owner_menu(router.names.Coordinator)
    except (OSError, ValueError, sqlite3.Error):
        return "管理情報を確認できません。!desk で操作方法を確認してください。"
