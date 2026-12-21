"""Send fixed stage notices through three dedicated Mattermost bots."""

import asyncio
import re

from .drive import Revision
from .mattermost import Mattermost, _id
from .names import DEFAULT_NAMES, Names

STAGES = ("Research", "Dev", "QA")
_RESERVED = {"team", "all", "here", "everyone", "channel", "全員", "みんな"}
_GUIDES = {
    "Research": "登録資料を調べます。依頼例「仕様書から変更点をまとめて」",
    "Dev": "調査とQAの担当と一緒に修正します。依頼例「保存時のエラーを直して」",
    "QA": "現在の Git 基準版を読み取り専用で検査します。依頼例「入力チェックを検査して」",
}


class Speakers:
    def __init__(
        self,
        site: str,
        owner: str,
        rooms: dict[str, tuple[str, frozenset[str]]],
        identities: dict[str, str],
        tokens: dict[str, str],
        *,
        names: Names = DEFAULT_NAMES,
    ):
        if (
            not rooms
            or identities.keys() != set(STAGES)
            or tokens.keys() != set(STAGES)
            or not all(map(_id, identities.values()))
            or not all(isinstance(t, str) and re.fullmatch(r"[!-~]+", t) for t in tokens.values())
            or len(set(tokens.values())) != len(STAGES)
        ):
            raise ValueError("発言用 Bot の設定が不正です")
        actors = {owner, *identities.values()}
        if len(actors) != len(STAGES) + 1 or any(
            not isinstance(users, frozenset) or not actors <= users for _, users in rooms.values()
        ):
            raise ValueError("各部屋に CEO と異なる3人の発言用 Bot が必要です")
        self.names = names
        self._owner = owner
        self._rooms = dict(rooms)
        self._ids = dict(identities)
        self._clients = {
            role: Mattermost(site, owner, tokens[role], rooms=self._rooms) for role in STAGES
        }
        self._aliases: dict[str, str] = {}
        self._closed = False

    @property
    def aliases(self) -> dict[str, str]:
        return self._aliases.copy()

    async def start(self, coordinator_id: str) -> None:
        self._aliases.clear()
        if self._closed:
            raise RuntimeError("発言用 Bot は終了しています")
        if (
            not _id(coordinator_id)
            or coordinator_id == self._owner
            or coordinator_id in self._ids.values()
            or any(coordinator_id not in users for _, users in self._rooms.values())
        ):
            raise ValueError("受付 Bot の設定が不正です")

        aliases = {}
        roles = {role.lower() for role in STAGES}
        for role, client in self._clients.items():
            if await client.identify() != self._ids[role]:
                raise RuntimeError("発言用 Bot の ID が一致しません")
            name = client.bot_name.lower()
            if (
                not re.fullmatch(r"[a-z0-9_.-]+", name)
                or name in _RESERVED
                or name in aliases
                or (name in roles and name != role.lower())
            ):
                raise RuntimeError("発言用 Bot のユーザー名を確認してください")
            aliases[name] = role.lower()

        await self._clients["Research"].check_owner()
        self._aliases = aliases

    async def answer(self, role: str, channel: str, root: str) -> None:
        """Send one fixed guide. The router claims the incoming post before calling."""
        if self._closed or not self._aliases:
            raise RuntimeError("発言用 Bot の本人確認が必要です")
        if role not in STAGES:
            raise ValueError("担当が不正です")
        text = (
            f"**{self.names.label(role)}**　{_GUIDES[role]}\n"
            f"詳しい依頼や承認は{self.names.label('Coordinator')}のDMへどうぞ。"
        )
        await self._clients[role].announce(channel, root, text, role=role)

    async def respond(
        self,
        role: str,
        channel: str,
        root: str,
        text: str,
        *,
        discussion: bool = False,
        citation: Revision | None = None,
    ) -> None:
        if self._closed or not self._aliases or role not in STAGES:
            raise RuntimeError("発言用 Bot と担当を確認してください")
        await self._clients[role].contribute(
            channel, root, role, text, discussion=discussion, citation=citation
        )

    async def announce(self, channel: str, root: str, role: str) -> None:
        if self._closed or not self._aliases:
            raise RuntimeError("発言用 Bot の本人確認が必要です")
        if role not in STAGES:
            raise ValueError("担当が不正です")
        # Mattermost rechecks the pinned login, exact room membership and owner root.
        await self._clients[role].announce(channel, root, self.names.stage(role), role=role)

    async def close(self) -> None:
        self._closed = True
        self._aliases.clear()
        await asyncio.gather(*(client.close() for client in self._clients.values()))
