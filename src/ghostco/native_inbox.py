"""A bounded, read-only inbox for opt-in native Ghost conversations."""

from __future__ import annotations

import asyncio
import re
from collections import deque
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from . import briefs, native_notes, native_relay, native_waiting, readiness
from .harnesses import ROLES
from .ledger import Busy
from .mattermost import Mattermost
from .model import ModelError

GUIDE = briefs.Brief(
    "**純正 Ghost Bot と相談**\n"
    "受付のDMで新しい投稿を作り、`!ghost single` の後に質問を書きます。続きは同じ返信欄へ。\n\n"
    "- 自動振り分け `auto`（ローカル接続のみ）\n- 受付 `single`　調査 `research`　開発 `dev`　検査 `qa`\n"
    "- 担当と呼び出し記録 `!ghost info`　メモ `!ghost notes`　順番待ち `!ghost queue`　停止 `!stop`\n\n"
    "運用PCに会話を保存し、直近の履歴と質問を担当のモデルに渡します。コードの実行や外部操作はできません。",
    "**Chat with Ghost Bot**\n"
    "Start a new DM post to the coordinator with `!ghost single` followed by your question. Reply in that thread to continue.\n\n"
    "- Auto routing `auto` (local connections only)\n- Coordinator `single` · Research `research` · Development `dev` · Testing `qa`\n"
    "- Last model call `!ghost info` · Notes `!ghost notes` · Waiting requests `!ghost queue` · Stop `!stop`\n\n"
    "Chats stay on the host. Your question and recent turns go to the assigned model. This chat cannot run code or perform external actions.",
    "help",
)
_START = re.compile(r"!ghost[ \t　]+(single|research|dev|qa|auto)\s+(.+)", re.DOTALL)
CONTROL = {"!ghost pause", "!ghost resume", "!ghost queue", "!ghost clear", "!stop"}
MAX_THREADS = 4
MAX_WAITING = 5


_TOPICS = {
    "research": re.compile(
        r"調査|調べ|比較|出典|下調べ|\b(?:research|compare|investigate|sources?)\b", re.IGNORECASE
    ),
    "dev": re.compile(
        r"実装|修正案|開発|設計|プログラム|\b(?:implement(?:ation)?|design|develop|code|debug)\b",
        re.IGNORECASE,
    ),
    "qa": re.compile(
        r"検品|検査|照合|テスト|検証|不一致|\b(?:qa|verify|check|tests?|testing|inspect)\b",
        re.IGNORECASE,
    ),
}


def _route_question(text: str) -> str:
    # A single explicit topic wins. Never broadcast a mixed or general question.
    matches = [role for role, pattern in _TOPICS.items() if pattern.search(text)]
    return matches[0] if len(matches) == 1 else "single"


def _local_route(router, routes, role):
    client = routes.client(role) if routes else router.model
    target = getattr(client, "target", "")
    if target:
        return target.startswith("opencode-local/")
    config = getattr(client, "config", None)
    return urlsplit(getattr(config, "base_url", "")).hostname in {"localhost", "127.0.0.1", "::1"}


def _question(text):
    return 0 < len(text) <= native_relay.MAX_TEXT and not text.startswith(("!", "@", "＠"))


@dataclass
class Line:
    waiting: deque = field(default_factory=deque)
    current: object | None = None
    paused: bool = False
    task: asyncio.Task | None = None


async def _recovered_question(run):
    source = run.waiting_source
    router, scope = run.router, run.scope
    try:
        route = native_relay.fingerprint(router, run.role, run.routes)
        if router.ledger.native_binding(scope) != (run.role, route):
            raise ValueError
        post = await router.transport.waiting_post(
            scope.channel, scope.root, lambda key: source.from_post(scope, key)
        )
        text = post.text.strip()
        if source.edited:
            args = text.split(maxsplit=3)
            if (
                len(args) != 4
                or args[:2] != ["!ghost", "edit"]
                or (args[2].upper() != native_waiting.reference(run))
            ):
                raise ValueError
            text = args[3].strip()
        if _question(text) and source.matches(scope, post.post_id, text):
            return text
    except (RuntimeError, ValueError):
        pass
    raise ModelError("再起動前の質問か担当の接続先を確認できません。モデルには送っていません。")


async def answer(run, text):
    from .router import _concise_answer, _reply_instructions

    if getattr(run, "waiting_source", None) is not None:
        text = await _recovered_question(run)

    memo = None
    if run.note_key:
        if isinstance(run.router.transport, Mattermost):
            await run.router.transport._private_target(run.scope.channel, run.scope.root)
        memo = await native_relay.note_value(run.home, run.scope, run.role, run.note_key)
        if memo is None:
            run.link_menu = native_notes.receipt(f"!ghost recall {run.note_key}", "missing")
            return "DONE", run.link_menu.ja

    async def reply(messages):
        if isinstance(run.router.transport, Mattermost):
            await run.router.transport._private_target(run.scope.channel, run.scope.root)
        conflict = readiness.assess(text)
        desc = run.router.names.name(ROLES[run.role])
        intro = conflict.instructions() if conflict else _reply_instructions(text)
        if memo:
            # Supply the note for this one turn, without inserting it in saved user history.
            context = f"今回の質問の参考メモ「{run.note_key}」\n{memo}\n\n質問\n{text}"
            messages = [*messages[:-1], {"role": "user", "content": context}]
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

    async def _stop(self, scope, *, closing=False):
        line = self.lines.pop(scope, None)
        if line is None:
            return 0
        if closing and isinstance(self.router.transport, Mattermost):
            count = 0
        else:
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
        await asyncio.gather(*(self._stop(s, closing=True) for s in tuple(self.lines)))

    def _restore(self, scope, role, posts):
        from .router import Run

        # No message bodies are read and no model work starts just because a DM opened.
        line = Line(paused=True)
        for record in posts:
            run = Run(self.router, scope, record.job)
            run.role = role
            run.waiting_source = record
            line.waiting.append((run, ""))
        self.lines[scope] = line

    def _advance(self, scope, line, *, one=False):
        from .router import Conversation

        if self.lines.get(scope) is not line or line.task is not None:
            return
        if line.paused and not one:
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

    def _change(self, scope, line, text, post_id):
        fields = text.split(maxsplit=3)
        verb = fields[1]
        if len(fields) != (4 if verb == "edit" else 3):
            return native_waiting.INVALID
        key = fields[2].upper()
        if not native_waiting.REF.fullmatch(key):
            return native_waiting.INVALID
        if line is None:
            return native_waiting.MISSING
        indexes = [
            i for i, (run, _) in enumerate(line.waiting) if native_waiting.reference(run) == key
        ]
        if len(indexes) != 1:
            return native_waiting.MISSING
        index = indexes[0]
        run, question = line.waiting[index]
        if verb == "edit":
            updated = fields[3].strip()
            if not _question(updated):
                return native_waiting.INVALID
            if isinstance(
                self.router.transport, Mattermost
            ) and not self.router.ledger.modify_native(scope, run.job_id, post_id, updated):
                return native_waiting.MISSING
            if getattr(run, "waiting_source", None) is not None:
                # An edit after restart must still be tied to the original model route.
                current = self.router.ledger.pending_native(scope)
                source = next((r for r in current if r.job.job_id == run.job_id), None)
                if source is None:
                    return native_waiting.MISSING
                run.waiting_source = source
            line.waiting[index] = (run, updated)
        elif verb == "remove":
            self.router.ledger.stop(run.job_id)
            del line.waiting[index]
        else:
            if verb == "send" and (not line.paused or line.task):
                return native_waiting.NOT_READY
            if isinstance(
                self.router.transport, Mattermost
            ) and not self.router.ledger.modify_native(scope, run.job_id):
                return native_waiting.MISSING
            del line.waiting[index]
            line.waiting.appendleft((run, question))
            if verb == "send":
                self._advance(scope, line, one=True)
        return native_waiting.receipt(run, verb)

    async def _control(self, scope, text):
        line = self.lines.get(scope)
        if text == "!stop":
            count = await self._stop(scope)
            return (
                f"この会話で{count}件の相談を取り消しました。"
                if count
                else "進行中の相談はありません。"
            )
        if text == "!ghost queue":
            return native_waiting.listing(line)
        if text == "!ghost pause":
            if not line:
                if len(self.lines) >= MAX_THREADS:
                    return "4件の会話が進行中です。保留中の会話を再開するか停止してください。"
                line = self.lines[scope] = Line()
            line.paused = True
            return native_waiting.PAUSED
        if not line:
            return "この会話に進行中の相談や順番待ちはありません。"
        if text == "!ghost resume":
            line.paused = False
            self._advance(scope, line)
            return native_waiting.RESUMED
        if text == "!ghost clear":
            count = self._discard_waiting(line)
            return f"順番待ちの{count}件を取り消しました。"
        raise ValueError("unknown control")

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

        if binding and text == "!ghost info":
            role = binding[0]
            name = self.router.names.name(ROLES[role])
            return await notice(briefs.native_receipt(name, role, db.latest_native_call(scope)))

        if binding and scope not in self.lines and isinstance(self.router.transport, Mattermost):
            waiting = db.pending_native(scope)
            if waiting:
                if len(self.lines) >= MAX_THREADS:
                    if text in {"!stop", "!ghost clear"}:
                        if db.import_posts(scope.site, scope.owner, [post.post_id]):
                            for record in waiting:
                                db.stop(record.job.job_id)
                            await self.router.reply(
                                scope, f"順番待ちの{len(waiting)}件を取り消しました。"
                            )
                        return True
                    return await notice(
                        "4件の会話が進行中です。完了後に順番待ちを確認してください。"
                    )
                self._restore(scope, binding[0], waiting)
                if text not in CONTROL and not (
                    explicit and len(tokens) >= 2 and tokens[1] in native_waiting.ACTIONS
                ):
                    return await notice(native_waiting.RESTARTED)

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
        if binding and explicit and len(tokens) >= 2 and tokens[1] in native_waiting.ACTIONS:
            if db.import_posts(scope.site, scope.owner, [post.post_id]):
                result = self._change(scope, self.lines.get(scope), text, post.post_id)
                await self.router.reply(scope, result)
            return True
        if binding and text in CONTROL:
            if db.import_posts(scope.site, scope.owner, [post.post_id]):
                await self.router.reply(scope, await self._control(scope, text))
            return True
        note_key = ""
        if binding and explicit and len(tokens) >= 2 and tokens[1] == "use":
            parts = text.split(maxsplit=3)
            if len(parts) != 4 or not _question(parts[3].strip()):
                return await notice(native_notes.help_reply())
            try:
                _, note_key, _ = native_notes.parse(f"!ghost recall {parts[2]}")
            except ValueError:
                return await notice(native_notes.help_reply())
            role, text = binding[0], parts[3].strip()
        elif explicit:
            match = _START.fullmatch(text)
            if not post.is_root or not match:
                return await notice(GUIDE)
            role, text = match[1], match[2].strip()
        elif text.startswith("!"):
            return False
        else:
            role = binding[0]
        if not _question(text):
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
        if note_key and line and (line.task or line.paused or line.waiting):
            return await notice(
                briefs.Brief(
                    "**メモを使った相談はまだ送信していません**\n回答中や保留中はメモを使えません。"
                    "保留中は `!ghost resume` で再開し、最後の回答後にもう一度送ってください。",
                    "**Question not sent**\nWait until this thread is idle to use a note. If paused, "
                    "use `!ghost resume` and send the question again after the last answer.",
                    "warning",
                )
            )
        if line is None and len(self.lines) >= MAX_THREADS:
            return await notice("4件の会話が進行中です。完了後に再送してください。")
        if line and len(line.waiting) >= MAX_WAITING:
            return await notice(
                "この会話には5件の順番待ちがあります。回答を待つか、`!ghost clear` で順番待ちを取り消してください。"
            )
        routes = self.router.harnesses.snapshot() if self.router.harnesses else None
        try:
            if role == "auto":
                role = _route_question(text)
                if not _local_route(self.router, routes, role):
                    return await notice(
                        briefs.Brief(
                            "**相談は送信していません**\n自動振り分けはローカル接続専用です。"
                            f"`!models` で接続先を確認し、担当を選んで新しいDMに `!ghost {role}` と質問を送ってください。",
                            "**Question not sent**\nAuto routing requires a local connection. "
                            f"Check `!models` and, if appropriate, start a new DM with `!ghost {role}` and your question.",
                            "warning",
                        )
                    )
            route = native_relay.fingerprint(self.router, role, routes)
            queued = line and (line.paused or line.task is not None)
            job = db.receive_native(
                scope,
                post.post_id,
                role,
                route,
                root=post.is_root,
                waiting=text if queued and isinstance(self.router.transport, Mattermost) else None,
            )
        except Busy:
            await self.router.reply(
                scope,
                "接続先または元の会話が変わりました。履歴は転送していません。新しいDMから相談してください。",
            )
            return True
        except (ValueError, ModelError):
            return await notice(
                "担当の接続先を確認できません。`!models` で割り当てを確認してください。"
            )
        if job:
            from .router import Run

            run = Run(self.router, scope, job)
            run.role = role
            run.routes = routes
            run.note_key = note_key
            line = self.lines.setdefault(scope, Line())
            waiting = line.paused or line.task is not None
            line.waiting.append((run, text))
            self._advance(scope, line)
            if waiting:
                await self.router.reply(scope, native_waiting.receipt(run, "queued"))
        return True
