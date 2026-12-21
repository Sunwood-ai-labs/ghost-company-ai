"""A bounded, read-only inbox for opt-in native Ghost conversations."""

from __future__ import annotations

import asyncio
import re
from collections import deque
from dataclasses import dataclass, field

from . import briefs, native_notes, native_relay, readiness
from .harnesses import ROLES
from .ledger import Busy
from .mattermost import Mattermost
from .model import ModelError

GUIDE = briefs.Brief(
    "**純正 Ghost Bot と相談**\n"
    "受付のDMで新しい投稿を作り、`!ghost single` の後に質問を書きます。続きは同じ返信欄へ。\n\n"
    "- 受付 `single`　調査 `research`　開発 `dev`　検査 `qa`\n"
    "- この会話のメモ `!ghost notes`　順番待ち `!ghost queue`　停止 `!stop`\n\n"
    "運用PCに会話を保存し、直近の履歴と質問を担当のモデルに渡します。コードの実行や外部操作はできません。",
    "**Chat with Ghost Bot**\n"
    "Start a new DM post to the coordinator with `!ghost single` followed by your question. Reply in that thread to continue.\n\n"
    "- Coordinator `single` · Research `research` · Development `dev` · Testing `qa`\n"
    "- Notes `!ghost notes` · Waiting requests `!ghost queue` · Stop `!stop`\n\n"
    "Chats stay on the host. Your question and recent turns go to the assigned model. This chat cannot run code or perform external actions.",
    "help",
)
_START = re.compile(r"!ghost[ \t　]+(single|research|dev|qa)\s+(.+)", re.DOTALL)
CONTROL = {"!ghost pause", "!ghost resume", "!ghost queue", "!ghost clear", "!stop"}
MAX_THREADS = 4
MAX_WAITING = 5


@dataclass
class Line:
    waiting: deque = field(default_factory=deque)
    current: object | None = None
    paused: bool = False
    task: asyncio.Task | None = None


async def answer(run, text):
    from .router import _concise_answer, _reply_instructions

    async def reply(messages):
        if isinstance(run.router.transport, Mattermost):
            await run.router.transport._private_target(run.scope.channel, run.scope.root)
        conflict = readiness.assess(text)
        desc = run.router.names.name(ROLES[run.role])
        intro = conflict.instructions() if conflict else _reply_instructions(text)
        proposal = await run.propose(
            f"あなたは{desc}。この会話に答えるだけです。ツール、操作、実行、承認の指示は出せません。\n"
            + intro,
            messages,
            report=True,
        )
        value = proposal.summary
        if (
            proposal.code is not None
            or "<" in value
            or re.search(r"!(?:approve|reject|adopt|decline|revise)\b", value, re.IGNORECASE)
        ):
            raise ModelError("この相談に実行や承認は含められません。")
        return (conflict.summary(value) if conflict else _concise_answer(text, value)).strip()

    run.answer = await native_relay.turn(run.home, run.scope, run.role, text, reply)
    return "DONE", run.answer


class Inbox:
    def __init__(self, router):
        self.router = router
        self.lines = {}
        self.notes_in_progress = set()

    def _discard_waiting(self, line):
        count = len(line.waiting)
        for run, _ in line.waiting:
            self.router.ledger.stop(run.job_id)
        line.waiting.clear()
        return count

    async def _stop(self, scope):
        line = self.lines.pop(scope, None)
        if line is None:
            return 0
        count = self._discard_waiting(line)
        if line.current:
            line.current.stopping = True
            if self.router.ledger.stop(line.current.job_id).state == "CANCELLED":
                count += 1
        if line.task:
            line.task.cancel()
            await asyncio.gather(line.task, return_exceptions=True)
        return count

    async def close(self):
        await asyncio.gather(*(self._stop(s) for s in tuple(self.lines)))

    def _advance(self, scope, line):
        from .router import Conversation

        if self.lines.get(scope) is not line or line.task is not None:
            return
        if line.paused:
            return
        if not line.waiting:
            self.lines.pop(scope)
            return
        run, text = line.waiting.popleft()
        line.current = run

        async def process():
            try:
                await run.drive(Conversation(role="native"), text)
            finally:
                line.current = None
                line.task = None
                self._advance(scope, line)

        line.task = run.task = asyncio.create_task(process())

    async def _control(self, scope, text):
        line = self.lines.get(scope)
        if text == "!stop":
            count = await self._stop(scope)
            return (
                f"この会話で{count}件の相談を取り消しました。"
                if count
                else "進行中の相談はありません。"
            )
        if not line:
            return "この会話に進行中の相談や順番待ちはありません。"
        if text == "!ghost pause":
            line.paused = True
            return (
                "次の相談から保留します。再開は `!ghost resume`、すべて停止するには `!stop` です。"
            )
        if text == "!ghost resume":
            line.paused = False
            self._advance(scope, line)
            return "この会話の保留を解除しました。"
        if text == "!ghost clear":
            count = self._discard_waiting(line)
            return f"順番待ちの{count}件を取り消しました。"
        state = "保留中" if line.paused else "受付中"
        return f"**{state}**　回答中 {int(bool(line.current))}件、順番待ち {len(line.waiting)}件。"

    async def handle(self, scope, post, text):
        """Called only after Mattermost verifies the owner and excludes Office topics."""
        tokens = text.split(maxsplit=2)
        explicit = tokens[0] == "!ghost"
        if post.office or (post.is_root and not explicit):
            return False
        db = self.router.ledger
        binding = None if post.is_root else db.native_binding(scope)
        if not binding and not explicit:
            return False

        async def notice(message):
            if db.import_posts(scope.site, scope.owner, [post.post_id]):
                await self.router.reply(scope, message)
            return True

        if binding and explicit and len(tokens) >= 2 and tokens[1] in native_notes.COMMANDS:
            if not db.import_posts(scope.site, scope.owner, [post.post_id]):
                return True
            line = self.lines.get(scope)
            if scope in self.notes_in_progress or (line and (line.task or line.waiting)):
                await self.router.reply(
                    scope, "処理中です。回答後か順番待ちを取り消した後に、もう一度送ってください。"
                )
                return True
            self.notes_in_progress.add(scope)
            try:
                try:
                    native_notes.parse(text)
                    if isinstance(self.router.transport, Mattermost):
                        await self.router.transport._private_target(scope.channel, scope.root)
                    message = await native_relay.note(
                        self.router.settings.home, scope, binding[0], text
                    )
                except ValueError:
                    message = native_notes.help_reply()
                except (RuntimeError, OSError):
                    message = "メモの保存状態を確認できません。あとで同じ返信欄から `!ghost notes` で確認してください。"
                await self.router.reply(scope, message)
            finally:
                self.notes_in_progress.discard(scope)
            return True
        if binding and text in CONTROL:
            if db.import_posts(scope.site, scope.owner, [post.post_id]):
                await self.router.reply(scope, await self._control(scope, text))
            return True
        if explicit:
            match = _START.fullmatch(text)
            if not post.is_root or not match:
                return await notice(GUIDE)
            role, text = match[1], match[2].strip()
        elif text.startswith("!"):
            return False
        else:
            role = binding[0]
        if not 0 < len(text) <= native_relay.MAX_TEXT or text.startswith(("!", "@", "＠")):
            return await notice(
                "この会話には4,000文字以内の質問だけを送ってください。担当の変更は新しいDMから行えます。"
            )
        if scope in self.notes_in_progress:
            return await notice("この会話のメモを確認中です。完了後にもう一度送ってください。")
        if not (self.router.settings.home / "native" / "runtime").is_dir():
            return await notice(
                "純正Botをまだ使えません。運用PCで `ghostco native install` を実行してください。"
            )
        line = self.lines.get(scope)
        if line is None and len(self.lines) >= MAX_THREADS:
            return await notice("4件の会話が進行中です。完了後に再送してください。")
        if line and len(line.waiting) >= MAX_WAITING:
            return await notice(
                "この会話には5件の順番待ちがあります。回答を待つか、`!ghost clear` で順番待ちを取り消してください。"
            )
        routes = self.router.harnesses.snapshot() if self.router.harnesses else None
        try:
            route = native_relay.fingerprint(self.router, role, routes)
            job = db.receive_native(scope, post.post_id, role, route, root=post.is_root)
        except Busy:
            await self.router.reply(
                scope,
                "接続先または元の会話が変わりました。履歴は転送していません。新しいDMから相談してください。",
            )
            return True
        except ValueError:
            return await notice(
                "担当の接続先を確認できません。`!models` で割り当てを確認してください。"
            )
        if job:
            from .router import Run

            run = Run(self.router, scope, job)
            run.role = role
            run.routes = routes
            line = self.lines.setdefault(scope, Line())
            line.waiting.append((run, text))
            self._advance(scope, line)
        return True
