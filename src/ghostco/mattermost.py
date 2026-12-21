"""Owner-only Mattermost API v4 transport. The handler owns durable deduplication."""

import asyncio
import json
import logging
import re
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from .briefs import Brief
from .drive import Drive, Revision, validate_revision
from .names import Names
from .office import LABEL

_LIMIT = 11_000
_UNSAFE = "`@:/."
_DISPLAY = str.maketrans(_UNSAFE[:3], "｀＠：")
_ESCAPE = str.maketrans({c: f"\\u{ord(c):04x}" for c in _UNSAFE})
_INTEGRATIONS = {
    "from_webhook",
    "webhook_id",
    "override_username",
    "override_icon_url",
    "override_icon_emoji",
    "from_bot",
    "bot_id",
    "from_oauth_app",
    "integration_id",
}


def _id(value: object) -> bool:
    return isinstance(value, str) and bool(re.fullmatch("[a-z0-9]{26}", value))


def approval_code(code: str) -> str:
    """Return a reversible JSON literal for inclusion in a confirmation prompt."""
    if (
        not code.strip()
        or len(code) > 8000
        or any(
            unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"} and c not in "\n\t"
            for c in code
        )
    ):
        raise ValueError("承認コードの長さまたは文字が不正です")
    literal = json.dumps(code, ensure_ascii=False).translate(_ESCAPE)
    if len(literal) > _LIMIT:
        raise ValueError("承認コードが表示上限を超えています")
    return literal


def format_message(text: str, *, approval: bool = False) -> str:
    """Send prose without a code wrapper. Never start a mention or embed a link."""
    if len(text) > _LIMIT:
        if approval:
            raise ValueError("承認依頼が表示上限を超えています")
        text = text[:_LIMIT] + "\n（以降省略）"
    return _prose(text)


# Narrow exception for the receiver's own runtime directory. The prose
# formatter still handles links, mentions, examples and all user answers.
_MODEL_TAG = re.compile(
    r"(?m)^((?:[^\n]+ \((?:single|research|dev|qa)\)  )?[a-z][a-z0-9_-]{0,31}  "
    r"(?:opencode-local/)?[a-zA-Z0-9][a-zA-Z0-9_.-]{0,94})："
    r"([a-zA-Z0-9][a-zA-Z0-9_.-]{0,94})(?=$|  \[)"
)


def _prose(text: str, *, examples=False) -> str:
    # Only a closed, explicitly labelled code example can start a fence.
    value = re.sub(r"(?i)\bwww\.", "www．", text.translate(_DISPLAY))
    value = re.sub(r"\](?=\s*[\[(：])", "］", value)
    value = value.replace("<", "＜").replace("~~~", "～～～")
    if examples:
        # Keep a simple identifier copyable without relaxing link, mention or fence handling.
        value = re.sub(
            r"(?<!｀)｀([A-Za-z0-9_][A-Za-z0-9_.+-]{0,94}(?:：[A-Za-z0-9_][A-Za-z0-9_.-]{0,94})?)｀(?!｀)",
            lambda m: "`" + m[1].replace("：", ":") + "`",
            value,
        )

        def block(match):
            return "```" + match[1] + "\n" + match[2].replace("：", ":") + "\n```"

        value = re.sub(
            r"(?m)^｀｀｀([A-Za-z][\w+-]{0,18})\r?\n([^｀]+?)\r?\n｀｀｀[ \t]*$", block, value
        )
    return value


@dataclass(frozen=True, slots=True)
class Post:
    post_id: str
    channel: str
    root: str
    text: str
    office: bool = False

    @property
    def is_root(self) -> bool:
        return self.post_id == self.root


class _Connect(connect):
    def process_redirect(self, exc: Exception) -> Exception:
        return exc


class _Offline(RuntimeError):
    pass


def _object(raw: object) -> dict:
    if isinstance(raw, (str, bytes)):
        try:
            result = json.loads(raw)
            return result if isinstance(result, dict) else {}
        except (ValueError, RecursionError):
            pass
    return {}


class Mattermost:
    def __init__(
        self,
        site: str,
        owner: str,
        token: str,
        *,
        rooms: dict[str, tuple[str, frozenset[str]]] | None = None,
    ):
        url = urlsplit(site)
        local = url.hostname in ("localhost", "127.0.0.1", "::1")
        if (
            not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
            or re.search(r"[\s\\%?#\x00-\x1f]", site)
            or url.path.rstrip("/").lower().endswith("/api/v4")
            or not (url.scheme == "https" or (url.scheme == "http" and local))
            or not _id(owner)
            or not re.fullmatch(r"[!-~]+", token)
        ):
            raise ValueError("Mattermost の接続設定が不正です")
        self._api = site.rstrip("/") + "/api/v4"
        self._ws = url._replace(
            scheme="ws" if url.scheme == "http" else "wss",
            path=url.path.rstrip("/") + "/api/v4/websocket",
        ).geturl()
        self._owner = owner
        self._token = token
        self._bot: str | None = None
        self._rooms = dict(rooms or {})
        for channel, (kind, users) in self._rooms.items():
            if (
                not _id(channel)
                or kind not in ("G", "P")
                or not isinstance(users, frozenset)
                or owner not in users
                or not 2 <= len(users) <= 64
                or not all(map(_id, users))
            ):
                raise ValueError("部屋の設定が不正です")
        self._topics: set[tuple[str, str]] = set()
        self._bot_name = ""
        self._pinned_name: str | None = None
        self._client = httpx.AsyncClient(timeout=15, trust_env=False, follow_redirects=False)
        self._closed = asyncio.Event()
        self._socket = None

    @property
    def bot_name(self) -> str:
        return self._bot_name

    async def _request(self, path: str, body: dict | list[str] | None = None):
        try:
            response = await self._client.request(
                "GET" if body is None else "POST",
                self._api + path,
                headers={"Authorization": "Bearer " + self._token},
                json=body,
                follow_redirects=False,
            )
            if response.is_success:
                return response.json()
            raise _Offline(f"Mattermost API エラー ({response.status_code})")
        except (httpx.HTTPError, ValueError, RecursionError):
            raise _Offline("Mattermost API の通信に失敗しました") from None

    async def identify(self) -> str:
        """Pin the bot username as well as its ID when it is used as a routing alias."""
        await self._login()
        if not self.bot_name or not self._bot:
            raise RuntimeError("専用 Bot のユーザー名を確認してください。")
        self._pinned_name = self.bot_name
        return self._bot

    async def check_owner(self) -> str:
        owner = await self._request("/users/" + self._owner)
        if (
            not isinstance(owner, dict)
            or owner.get("id") != self._owner
            or owner.get("is_bot", False) is not False
            or owner.get("delete_at", 0) != 0
        ):
            raise RuntimeError("CEO の本人確認に失敗しました")

        locale = owner.get("locale")
        return "en" if isinstance(locale, str) and locale.lower().split("-")[0] == "en" else "ja"

    async def _login(self) -> None:
        me = await self._request("/users/me")
        if (
            not isinstance(me, dict)
            or me.get("is_bot") is not True
            or not _id(me.get("id"))
            or me["id"] == self._owner
            or me.get("delete_at", 0) != 0
            or (self._pinned_name is not None and me.get("username") != self._pinned_name)
            or self._bot is not None
            and me["id"] != self._bot
        ):
            raise RuntimeError("専用 Bot の本人確認に失敗しました")
        self._bot = me["id"]
        name = me.get("username")
        self._bot_name = name if isinstance(name, str) else ""

    async def _dm(self, channel: str) -> bool:
        if not self._bot or not _id(channel) or channel in self._rooms:
            return False
        return await self._channel(channel, "D", frozenset((self._owner, self._bot)))

    async def _room(self, channel: str) -> bool:
        if not _id(channel) or channel not in self._rooms:
            return False
        kind, users = self._rooms[channel]
        if self._bot not in users:
            return False
        return await self._channel(channel, kind, users)

    async def describe_room(self, channel: str) -> dict:
        """Read an explicit room. Never enroll anyone or change the running allowlist."""
        if not _id(channel):
            raise ValueError("部屋 ID は英小文字と数字の26文字で指定してください。")
        await self._login()
        kind, users = await self._members(channel, ("G", "P"))
        if (
            kind not in ("G", "P")
            or self._owner not in users
            or self._bot not in users
            or not (3 if kind == "G" else 2) <= len(users) <= 64
        ):
            raise ValueError(
                "本人と専用 Bot を含むグループ DM または非公開チャンネルだけを指定できます。"
            )
        return {"channel_id": channel, "type": kind, "members": sorted(users)}

    async def _channel(self, channel: str, kind: str, users: frozenset[str]) -> bool:
        return await self._members(channel, (kind,)) == (kind, users)

    async def _members(self, channel: str, kinds: tuple[str, ...]):
        path = "/channels/" + channel
        data = await self._request(path)
        if (
            not isinstance(data, dict)
            or data.get("id") != channel
            or data.get("type") not in kinds
            or data.get("delete_at", 0 if data.get("type") == "D" else None) != 0
        ):
            return None, frozenset()
        kind = data["type"]
        limit = 3 if kind == "D" else 200
        members = await self._request(path + f"/members?per_page={limit}")
        if not isinstance(members, list) or not all(
            isinstance(m, dict) and m.get("channel_id") == channel and _id(m.get("user_id"))
            for m in members
        ):
            return None, frozenset()
        users = frozenset(m["user_id"] for m in members)
        if len(users) != len(members):
            return None, frozenset()
        return kind, users

    def _parse(self, data: object, *, bot: bool = False) -> Post | None:
        if not isinstance(data, dict):
            return None
        props = data.get("props")
        text = data.get("message")
        root = data.get("root_id")
        if (
            not _id(data.get("id"))
            or not _id(data.get("channel_id"))
            or root != ""
            and (not _id(root) or root == data["id"])
            or data.get("user_id") != (self._bot if bot else self._owner)
            or data.get("type") != ""
            or data.get("edit_at") != 0
            or data.get("delete_at") != 0
            or not isinstance(props, dict)
            or _INTEGRATIONS.intersection(props) - ({"from_bot"} if bot else set())
            or not isinstance(text, str)
            or not text.strip()
        ):
            return None
        return Post(data["id"], data["channel_id"], root or data["id"], text)

    async def _root(self, channel: str, root: str, *, bot: bool = False) -> bool:
        if not _id(root):
            return False
        parent = self._parse(await self._request("/posts/" + root), bot=bot)
        return bool(
            parent and parent.channel == channel and parent.post_id == root and parent.is_root
        )

    async def validate_room(self, channel: str, root: str) -> bool:
        try:
            await self._login()
            return await self._room(channel) and await self._root(channel, root)
        except RuntimeError:
            return False

    async def _posted(self, event: dict) -> Post | None:
        data = event.get("data")
        if event.get("event") != "posted" or not isinstance(data, dict):
            return None
        kind = data.get("channel_type")
        post = self._parse(_object(data.get("post")))
        if not post:
            return None
        office = kind != "D"
        if office and (post.channel not in self._rooms or self._rooms[post.channel][0] != kind):
            return None
        await self._login()
        if not await (self._room if office else self._dm)(post.channel):
            return None
        if post != self._parse(await self._request("/posts/" + post.post_id)):
            return None
        trusted = not office and (post.channel, post.root) in self._topics
        if not post.is_root and not await self._root(post.channel, post.root, bot=trusted):
            return None
        return Post(post.post_id, post.channel, post.root, post.text, office)

    def trust_topic(self, channel: str, root: str) -> None:
        if not _id(channel) or not _id(root) or channel in self._rooms:
            raise ValueError("DM の登録情報が不正です")
        self._topics.add((channel, root))

    async def open_topic(self, text: str) -> tuple[str, str]:
        await self._login()
        assert self._bot is not None
        direct = await self._request("/channels/direct", [self._owner, self._bot])
        if (
            not isinstance(direct, dict)
            or direct.get("type") != "D"
            or direct.get("delete_at", 0) != 0
            or not await self._dm(direct.get("id"))
        ):
            raise RuntimeError("送信先の DM を確認できません")
        channel = direct["id"]
        message = format_message(text)
        root = await self._deliver(channel, "", message)
        parent = self._parse(await self._request("/posts/" + root), bot=True)
        if parent != Post(root, channel, root, message):
            raise RuntimeError("DM の親投稿を確認できません")
        self.trust_topic(channel, root)
        return channel, root

    async def announce(
        self,
        channel: str,
        root: str,
        text: str,
        *,
        owner_entry: bool = False,
        role: str | None = None,
        state: str | None = None,
        names: Names | None = None,
    ) -> None:
        """Callers supply fixed notices only. Approval prompts belong in send()."""
        if not text.strip() or len(text) > _LIMIT:
            raise ValueError("通知文が不正です")
        if not await self.validate_room(channel, root):
            raise RuntimeError("通知先を確認できません")
        message = text.translate(str.maketrans(_UNSAFE, "｀＠：／．"))
        # The requester already authored the room root. No DM or job identifiers go here.
        props = {"ghostco_owner": self._owner} if owner_entry else {}
        if role is not None:
            if owner_entry or role not in ("Research", "Dev", "QA"):
                raise ValueError("投稿者の担当が不正です")
            props["ghostco_role"] = role
        if state is not None or names is not None:
            if not owner_entry or state not in LABEL or not isinstance(names, Names):
                raise ValueError("案件の状態または担当名が不正です")
            props.update(ghostco_state=state, ghostco_people="|".join(names.mapping.values()))
        await self._deliver(channel, root, message, props)

    async def _private_target(self, channel: str, root: str) -> None:
        await self._login()
        if not await self._dm(channel) or not await self._root(
            channel, root, bot=(channel, root) in self._topics
        ):
            raise RuntimeError("返信先の DM または親投稿を確認できません")

    async def waiting_post(self, channel: str, root: str, matches) -> Post:
        """Resolve a hashed receipt only among verified replies by this DM owner."""
        await self._private_target(channel, root)
        data = await self._request(f"/posts/{root}/thread")
        rows = data.get("posts") if isinstance(data, dict) else None
        if isinstance(rows, dict):
            ids = [key for key in rows if _id(key) and matches(key)]
            if len(ids) == 1:
                key = ids[0]
                item = self._parse(rows[key])
                if (
                    item
                    and item.post_id == key
                    and not item.is_root
                    and item.channel == channel
                    and item.root == root
                    and item == self._parse(await self._request("/posts/" + key))
                ):
                    return item
        raise RuntimeError("元の質問を確認できません。")

    async def room_drive(self, channel: str, root: str) -> Drive:
        if not await self.validate_room(channel, root):
            raise RuntimeError("相談する部屋を確認できません")
        assert self._bot
        return Drive(self._client, self._api.removesuffix("/api/v4"), self._token, self._bot)

    async def contribute(
        self,
        channel: str,
        root: str,
        role: str,
        text: str,
        *,
        discussion: bool = False,
        citation: Revision | None = None,
    ) -> None:
        """Post read-only discussion text with no private reply metadata."""
        from .meeting import response

        if role not in ("Research", "Dev", "QA") or not await self.validate_room(channel, root):
            raise RuntimeError("担当または相談先を確認できません")
        props = {"ghostco_role": role}
        if discussion:
            props["ghostco_discussion"] = "1"
        if citation is not None:
            validate_revision(citation)
            if not discussion or citation.channel != channel:
                raise ValueError("相談と資料の部屋を照合できません。")
            props["ghostco_citation"] = json.dumps(
                {
                    field: getattr(citation, field)
                    for field in ("id", "case", "name", "version", "author")
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
        await self._deliver(channel, root, format_message(response(text)), props)

    async def private_drive(self, channel: str, root: str) -> Drive:
        # Recheck membership and the parent before any document is written or read.
        await self._private_target(channel, root)
        assert self._bot
        return Drive(self._client, self._api.removesuffix("/api/v4"), self._token, self._bot)

    async def send(
        self,
        channel: str,
        root: str,
        text: str | Brief,
        *,
        approval: bool = False,
        origin: tuple[str, str] | None = None,
        report: str | None = None,
        kind: str = "",
        files: tuple[Revision, ...] = (),
    ) -> None:
        props = {}
        brief = isinstance(text, Brief)
        if brief and (approval or report is not None or kind not in {"", "details", "result"}):
            raise ValueError("この案内と実行操作を組み合わせることはできません。")
        if report is not None:
            header = re.match(r"^DONE　J-[a-f0-9]{32}\n(?:Dev　)?", text)
            if (
                approval
                or origin is not None
                or not report.strip()
                or len(report) > 3000
                or header is None
                or text != header[0] + report
                or re.search(r"!(?:approve|reject)\b", report, re.IGNORECASE)
            ):
                raise ValueError("通常の回答だけを整形できます。")
            props = {"ghostco_reader": self._owner, "ghostco_kind": "answer"}
        if origin is not None:
            room, parent = origin
            if room not in self._rooms or not _id(parent) or (channel, root) not in self._topics:
                raise ValueError("専用DMと依頼元を確認してください。")
            # Only the owner's private replies carry the exact public origin.
            props = {"ghostco_room": room, "ghostco_root": parent}
        if brief:
            if text.repository is not None:
                if kind or files:
                    raise ValueError("資料とリポジトリ参照は別の返信にしてください。")
                props["ghostco_repository"] = text.repository.payload()
            locale = await self.check_owner()
            message, alternate = text.localize(locale)
            props.update(
                ghostco_reader=self._owner,
                ghostco_lang=locale,
                ghostco_brief=text.layout,
                ghostco_alt=alternate,
            )
        elif report is not None:
            message = _prose(report, examples=True)
        else:
            message = format_message(text, approval=approval)
        if kind == "models":
            if files or approval or report is not None:
                raise ValueError("接続一覧には他の操作を含められません。")
            message = _MODEL_TAG.sub(r"\1:\2", message)
            kind = ""
        await self._private_target(channel, root)
        if files or kind:
            if (
                report is not None
                or kind
                not in {
                    "approval",
                    "result",
                    "progress",
                    "status",
                    "review",
                    "decision",
                    "usage",
                    "details",
                }
                or approval != (kind == "approval")
                or not 1 <= len(files) <= 4
                or any(
                    f.channel != channel or f.author != self._bot or f.case != files[0].case
                    for f in files
                )
                or len({f.id for f in files}) != len(files)
            ):
                raise ValueError("資料の宛先、作成者または版を確認できません。")
            if approval and (
                len(files) != 2
                or not files[0].name.endswith(".py")
                or files[1].name != files[0].name[:-3] + "-実行条件.txt"
            ):
                raise ValueError("実行原文と実行条件が必要です。")
            props.update(
                ghostco_reader=self._owner,
                ghostco_kind=kind,
                ghostco_drive=json.dumps(
                    [{"id": f.id, "name": f.name, "version": f.version} for f in files],
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
            )
        if (
            not brief
            and not files
            and not approval
            and report is None
            and re.search(r"![a-z]", message)
        ):
            # Presentation only. The client separately checks the DM and bot author.
            props["ghostco_hints"] = "1"
        await self._deliver(channel, root, message, props)

    async def _deliver(
        self, channel: str, root: str, message: str, props: dict[str, str] | None = None
    ) -> str:
        payload = {"channel_id": channel, "root_id": root, "message": message}
        result = await self._request("/posts", {**payload, "props": props} if props else payload)
        if (
            not isinstance(result, dict)
            or not _id(result.get("id"))
            or result.get("user_id") != self._bot
            or any(result.get(k) != v for k, v in payload.items())
            or props
            and (
                not isinstance(result.get("props"), dict)
                or any(result["props"].get(k) != v for k, v in props.items())
            )
        ):
            raise RuntimeError("返信の配送を確認できません")

        return result["id"]

    async def _authenticate(self, socket) -> None:
        await socket.send(
            json.dumps(
                {"seq": 1, "action": "authentication_challenge", "data": {"token": self._token}}
            )
        )
        async with asyncio.timeout(15):
            for _ in range(16):
                reply = _object(await socket.recv())
                if reply.get("seq_reply") == 1:
                    if reply.get("status") == "OK":
                        return
                    break
        raise _Offline("WebSocket 認証に失敗しました")

    async def serve(self, handler: Callable[[Post], Awaitable[None]]) -> None:
        delay = 1
        # WebSocket frame debug logging would expose the authentication challenge.
        logger = logging.getLogger("ghostco.mattermost.socket")
        logger.disabled = True
        while not self._closed.is_set():
            try:
                await self._login()
                async with _Connect(self._ws, logger=logger, open_timeout=15) as socket:
                    self._socket = socket
                    if self._closed.is_set():
                        return
                    await self._authenticate(socket)
                    while not self._closed.is_set():
                        post = await self._posted(_object(await socket.recv()))
                        if post and not self._closed.is_set():
                            delay = 1
                            try:
                                await handler(post)
                            except (OSError, WebSocketException, _Offline) as exc:
                                raise RuntimeError("受信処理に失敗しました") from exc
            except (OSError, WebSocketException, _Offline):
                pass
            finally:
                self._socket = None
            try:
                await asyncio.wait_for(self._closed.wait(), timeout=delay)
            except TimeoutError:
                delay = min(delay * 2, 60)

    async def close(self) -> None:
        self._closed.set()
        if self._socket is not None:
            await self._socket.close()
        await self._client.aclose()
