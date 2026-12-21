"""Route one trusted owner request at a time. Only this process can authorize a host request."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import warnings
from collections import OrderedDict
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

from . import briefs, decisions, delegation, desk, forge, meeting, native_inbox, readiness, usage
from .browser import Browser, BrowserError, Selection
from .browser.visits import Registered
from .config import Settings
from .drive import DriveError
from .harnesses import ROLES, Registry
from .host import PYTEST_IMAGE, Host, Request, Result
from .ledger import BudgetExceeded, Busy, Job, Ledger, Scope
from .mattermost import Mattermost, Post, approval_code
from .model import (
    SOLO_TASK,
    WORK_REQUEST,
    Model,
    ModelError,
    NextStep,
    Proposal,
    ProviderError,
    exact_source,
)
from .names import DEFAULT_NAMES, Names
from .office import LABEL, Office, command, help_text, targeted
from .records import save_approval, save_document
from .speakers import Speakers
from .team import Roster, RosterError, progress

_NAMES_ONLY = re.compile(
    r"(?:ファイル(?:の)?(?:名(?:前)?|パス)|相対パス)\s*(?:だけ|のみ)|\b(?:only|just) (?:the )?(?:file ?names?|paths?)\b",
    re.IGNORECASE,
)
# A request for a line of prose must not become a program proposal. Explicit
# execution, workspaces and follow-ups about changes keep their original flow.
_ONE_WORD = re.compile(
    r"(?:一|(?<![0-9０-９])[1１])語(?:だけ|のみ|で)|\b(?:one|a single) word\b", re.IGNORECASE
)
_SHORT_ANSWER = re.compile(
    _ONE_WORD.pattern
    + r"|一文で|(?:だけ|のみ)(?:を)?(?:短く|簡潔に)?(?:教えて|答えて|で返して|お願い)|"
    r"\b(?:reply|respond|answer|summarize|write) (?:only |in )?(?:a |one )?(?:short )?(?:sentence|line|word)\b",
    re.IGNORECASE,
)
# Do not offer a program to someone asking for a list of suggestions.
_POINTS = re.compile(
    r"箇条書き|(?:[二三四五六七八九十]|(?<![0-9０-９])[2-9２-９])(?:つ|点|項目|個)(?:だけ|ずつ|に|を|挙げ|教え|[。、？?]|$)|"
    r"\b(?:bullet(?:ed)? (?:list|points)|list (?:the |a few |some )?(?:ideas|tasks|priorities|steps)|"
    r"(?:two|three|four|five|[2-9]) (?:tasks?|points?|suggestions?|steps?|ideas?|options?))\b",
    re.IGNORECASE,
)
_OTHER_FORMAT = re.compile(
    r"一文で|表で|表に|図で|原文|そのまま|箇条書き(?:は不要|にしない|なし|を使わず)|"
    r"\b(?:sentence|table|diagram|verbatim|no bullets|without bullets)\b",
    re.IGNORECASE,
)


def _wants_list(text):
    return (
        _POINTS.search(text)
        and not _ONE_WORD.search(text)
        and not WORK_REQUEST.search(text)
        and not _OTHER_FORMAT.search(text)
    )


_VOTE = re.compile(r"!(approve|reject) ([0-9a-fA-F]{8})")


_REVIEW = re.compile(r"!review(?: ([1-9][0-9]?))?")
_DECIDE = re.compile(r"!(adopt|decline|revise) (P[0-9a-f]{63}|R-[0-9A-F]{4}-[0-9A-F]{4})")
_CHOICES = {"adopt": "採用", "decline": "見送り", "revise": "再修正"}


def _personal_question(text: str, names: Names) -> str:
    """Recognize a salutation at the start of a fresh owner DM."""
    names_for_chat = {name for name, role in names.aliases.items() if role == "team"}
    names_for_chat.add(briefs.display(names.Coordinator, "en"))
    match = re.fullmatch(
        r"([ぁ-ゖァ-ヶーA-Za-z]+)(?:だけに相談)?[、,，:：。]\s*(.+)", text, re.DOTALL
    )
    if not match or match[1].casefold() not in {name.casefold() for name in names_for_chat}:
        return ""
    return match[2].strip()


def _reply_instructions(question: str) -> str:
    if _ONE_WORD.search(question):
        return (
            "答えは一語だけ。指定された綴りと大文字・小文字を保ちます。"
            "前置き、引用符、句読点、説明は不要です。実行や外部検索は行いません。"
        )
    if re.search(r"一文で|\b(?:one|a) (?:short )?sentence\b", question, re.IGNORECASE):
        return (
            "求められた文面そのものを一文だけ書いてください。"
            "日付や名称などの指定事項を正確に入れ、宛先に合う自然な文章にします。"
            "前置き、自己紹介、引用符、解説、二文目は不要です。実行や外部検索は行いません。"
        )
    return (
        "最新の質問に直接答える。実行や外部検索は行わない。"
        "複数の要点には改行とMarkdownの箇条書き、重要な箇所には太字を使える。"
        "前の回答をそのまま繰り返さない。「日付だけ」なら月と日だけ、"
        "「会場名だけ」なら名前だけにし、文や補足や句点を加えない。"
    )


def _concise_answer(question: str, answer: str) -> str:
    """Quote a single, unqualified value already present in a prose answer."""
    if _DOCUMENT.search(answer) or re.search(
        r"[!\n？?！]|未定|不明|候補|予定|可能性|確定して|おそらく|推測|多分|たぶん|かもしれ|または|あるいは|ではな|でなく|以外|変更|中止|取り消|誤り|らしい|ようです|と考え|と思い|でしょう",
        answer,
    ):
        return answer
    value = answer.strip()
    if re.search(r"日付(?:だけ|のみ)", question):
        date = re.fullmatch(
            r"(?:[^\d。！？?、,]{1,40}(?:は|[:：])\s*)?((?:\d{4}年)?\d{1,2}月\d{1,2}日)(?:です|となります|になります)?[。．.]?",
            value,
        )
        if date:
            return date[1]
    if label := re.search(r"([一-龥]{1,6})名(?:だけ|のみ)", question):
        name = re.fullmatch(
            rf"{label[1]}名?(?:は|[:：])\s*([^\s。．、,;:：<>]{{1,60}}?)(?:です|となります|になります)?[。．.]?",
            value,
        )
        if name and not re.search(r"か|また|もしくは|[/／・]|と(?:[一-龥]{2,})", name[1]):
            return name[1]
    return answer


def _ticket(scope: Scope) -> str:
    """A display hint only. Rely on the full room and root for routing."""
    digest = hashlib.sha256(f"{scope.channel}/{scope.root}".encode()).hexdigest().upper()
    return f"G-{digest[:4]}-{digest[4:8]}"


def _request_subject(request: str) -> str:
    """A short noun phrase for the verified owner DM. Never copy a body or an identifier."""
    match = re.match(
        r"(?:([ぁ-んァ-ヶ一-龯々ー]{2,24}?)を|"
        r"(?:change|fix|check|update|review) (?:the )?([a-z]{2,12}(?: [a-z]{2,12}){0,2}?)"
        r"(?= (?:to|for|from|in) |[.?!]?$))",
        request,
        re.IGNORECASE | re.ASCII,
    )
    if not match:
        return ""
    subject = match[1] or match[2]
    if re.search(
        r"認証|承認|番号|鍵|キー|秘密|機密|秘匿|個人|パスワード|トークン|暗証|住所|メール|"
        r"secret|key|password|token|auth|private|credential|cookie|account|pin|code",
        subject,
        re.IGNORECASE,
    ):
        return ""
    return f"件名　{subject}\n"


def _review_context(scope: Scope, kind: str = "") -> str:
    context = f"案件 {_ticket(scope)}"
    return f"{context}　種別 {kind}" if kind else context


def _review_page(
    patch: str, text: str, page: int, choice: str, ticket: str, case_hint: str = ""
) -> str:
    # Quote every line, including injected chat commands in the proposed patch.
    # The CLI prints case, job and base hashes first. They remain in !status.
    # On a phone, show the file and change before the long verification references.
    fields = text.split("\n", 4)
    file_count = ""
    if len(fields) == 5 and fields[2] == "提出版 " + patch and fields[3].startswith("QA "):
        header = re.match(r"変更ファイル ([1-9][0-9]*)件(?:\n|$)", fields[4])
        if header:
            file_count = header[1]
        text = fields[4] + "\n\n" + fields[3]
    size = 3000
    pages = max(1, (len(text) + size - 1) // size)
    if not 1 <= page <= pages:
        return f"ページは1〜{pages}です。!review で最初のページに戻れます。"
    chunk = text[(page - 1) * size : page * size]
    body = "\n".join("│ " + line for line in chunk.split("\n"))
    if page < pages:
        action = f"次のページ　!review {page + 1}"
    elif choice:
        action = f"記録済みの判断　{_CHOICES[choice]}（変更不可）"
    else:
        action = (
            "判断は1つだけ記録できます。確定後の上書きはできません。\n"
            f"提出版 {patch}\n"
            f"採用　!adopt {ticket}\n見送り　!decline {ticket}\n再修正　!revise {ticket}"
        )
    heading = f"変更と検査　{page}/{pages}　QA 合格・未反映"
    if case_hint:
        heading += f"　{case_hint}"
    if file_count:
        heading += f"　変更ファイル {file_count}件"
    return (
        heading + "\n"
        "縦線の右側に変更内容を示します。\n"
        + body
        + "\n\n"
        + action
        + "\n採否を記録しても実行・反映・再依頼は行いません。"
    )


_DOCUMENT = re.compile(
    r"[a-fA-F0-9]{24,}|```|^│ |^diff --git |^[{\[].*[}\]]$|.{601}", re.MULTILINE | re.DOTALL
)


def _file_note(kind, text, scope, revision):
    first = text.partition("\n")[0]
    if kind in {"review", "decision"}:
        if not re.fullmatch(r"P[0-9a-f]{63}", revision):
            raise DriveError("提出版を確認できません。")
        # A visual hint only. Decisions still use the full sealed reference or a bound ticket.
        context = f"案件 {_ticket(scope)}　提出版 {revision[:9]}…"
    if kind == "review":
        match = re.match(r"変更と検査　([0-9]+)/([0-9]+)", first)
        if not match:
            raise DriveError("提出版を確認できません。")
        page, total = map(int, match.groups())
        if f"案件 {_ticket(scope)}" in first:
            context = f"提出版 {revision[:9]}…"
        action = (
            f"次のページは !review {page + 1}。判断方法は最終ページにあります。"
            if page < total
            else "判断は資料の末尾で確認できます。確定後は変更できません。"
        )
        return (
            f"変更と検査-{page}.txt",
            (
                f"{first}\n{context}\n"
                "登録した検査項目だけの合格です。全ページで意図しない変更がないか確認してください。\n"
                f"{action}"
            ),
        )
    if kind == "decision":
        return "採否の記録.txt", f"{first}\n{context}\n{text.rsplit(chr(10), 1)[-1]}"
    if kind == "usage":
        return "利用量と費用.txt", "担当ごとの利用量と費用をまとめました。"
    if kind == "status":
        status = next(
            (label for state, label in LABEL.items() if f" {state}　" in first),
            "状況を確認しました",
        )
        return "進捗.txt", f"{status}。詳しい記録を開けます。"
    if kind == "progress":
        return "実行記録.txt", "実行結果と変更の記録を保存しました。"
    if kind == "result":
        status = first.split("　", 1)[0]
        label = {
            "DONE": "作業が完了しました。",
            "FAILED": "作業を完了できませんでした。",
            "EXPIRED": "期限が切れました。",
            "CANCELLED": "作業を停止しました。",
            "UNKNOWN": "実行結果を確認できません。再実行は保留中です。",
        }.get(status, "結果を確認してください。")
        if "本人の判断" in text and status == "DONE":
            label += "修正案は未反映です。!review で差分を確認できます。"
        return "報告.txt", label
    return "詳細.txt", "詳細を本人用の資料に保存しました。"


class Halt(Exception):
    def __init__(self, state, message):
        self.state, self.message = state, message


@dataclass
class Conversation:
    selection: Selection | None = None
    changes: str = ""
    paths: tuple[str, ...] = ()
    messages: list[dict[str, str]] = field(default_factory=list)
    role: str = ""
    routes: Registry | None = None


@dataclass
class Pending:
    request: Request
    choice: asyncio.Future[bool]


class Run:
    def __init__(self, router: Router, scope: Scope, job: Job, assignment: str = ""):
        self.assignment = assignment
        self.role = "single"
        self.routes = router.harnesses.snapshot() if getattr(router, "harnesses", None) else None
        self.router, self.scope, self.job_id = router, scope, job.job_id
        self.home, self.workspace = router.settings.home, router.settings.workspace
        self.case_id = (
            "C-"
            + hashlib.sha256(json.dumps(asdict(scope), sort_keys=True).encode()).hexdigest()[:24]
        )
        self.deadline = job.deadline
        self.pending: Pending | None = None
        self.changes = ""
        self.answer: str | None = None
        self.note_key = ""
        self.link_menu: briefs.Brief | None = None
        self.stopping = False
        self.sending_last_reply = False
        self.task: asyncio.Task | None = None

    def time_left(self):
        if self.stopping:
            raise Halt("CANCELLED", "停止を受け付けました。")
        left = self.deadline - self.router.ledger.clock()
        if left <= 0:
            raise Halt("EXPIRED", "依頼の期限に達しました。")
        return left

    async def guard_room(self):
        if self.assignment and not await self.router.room_valid(self.scope):
            raise Halt(
                "FAILED", "依頼元の部屋・メンバー・親投稿を再確認できません。作業を中止しました。"
            )

    async def stage(self, role: str, detail: str):
        self.role = role.lower()
        await self.say(f"{detail}　担当 {self.router.names.label(role)}")
        if self.assignment:
            await self.guard_room()
            # The room transport receives exclusively fixed text indexed by role.
            if self.router.speakers:
                try:
                    await self.router.speakers.announce(self.scope.channel, self.scope.root, role)
                except (RuntimeError, OSError, ValueError):
                    raise Halt(
                        "FAILED", f"{role} の投稿先または Bot を確認できないため中止しました。"
                    ) from None
            else:
                await self.router.notice(self.scope, self.router.names.stage(role), role=role)

    async def say(
        self, text: str, kind="progress", *, files=(), failure: ProviderError | None = None
    ):
        answer = (
            self.answer
            if kind == "result"
            and text
            in (
                f"DONE　J-{self.job_id}\nDev　{self.answer}",
                f"DONE　J-{self.job_id}\n{self.answer}",
            )
            else None
        )
        failed_role = failure.role if failure and failure.role in ROLES else self.role
        ok = await self.router.reply(
            self.scope,
            text,
            approval=kind == "approval",
            report=answer,
            failure=(
                briefs.fault(
                    failure,
                    self.router.names.name(ROLES[failed_role]),
                    failed_role,
                    self.routes.alias(failed_role) if self.routes else "",
                )
                if failure is not None
                else None
            ),
            kind=kind,
            files=files,
            job_id=self.job_id,
        )
        self.router.ledger.delivery(self.job_id, kind, ok)
        if self.assignment:
            if kind == "received" and not ok:
                raise Halt("FAILED", "専用DMに配信できませんでした。")
            if kind in ("stop", "result"):
                state = self.router.ledger.get(self.job_id).state
                suffix = self.router.destination(ok)
                if state == "DONE" and self.assignment == "team":
                    suffix = "修正案の検査が終了。元の作業先には未反映です。\n" + suffix
                await self.router.notice(self.scope, f"**{LABEL[state]}**　{suffix}", entry=ok)
        if not ok and kind == "approval":
            raise Halt("FAILED", "承認依頼を配信できず、実行を中止しました。")

    def submit(self, case, *, final=False):
        self.time_left()
        case.verify()
        if case.job_id != self.job_id or case.case_id != self.case_id:
            raise ValueError("案件が一致しません。")
        self.router.ledger.submit(
            self.job_id,
            case.step,
            self.case_id,
            case.roster.roster_rev,
            case.base_ref,
            case.artifact_ref,
            final=final,
        )

    def _agent(self, role=None):
        if self.routes:
            return self.routes.client(role or self.role)
        return self.router.model

    @contextmanager
    def _meter(self, role=None, name=None):
        role = role or self.role
        if self.routes:
            name = self.routes.label(role)
        model = name or getattr(getattr(self.router.model, "config", None), "model", None)
        with usage.record(
            self.router.ledger,
            self.job_id,
            role,
            model if isinstance(model, str) else "unknown",
            home=self.home,
        ):
            try:
                yield
            except ProviderError as error:
                # Parallel consultations share the Run, never a last-caller field.
                raise ProviderError(error.reason, role=role) from None

    async def propose(self, instructions, messages, **options):
        self.time_left()
        await self.guard_room()
        if options.get("report"):
            with self._meter():
                return await self._agent().propose(instructions, messages, **options)
        if self.router.host.image == PYTEST_IMAGE:
            instructions += "\n実行環境は Python 3.12 と pytest。pytest.main で対象を絞り、終了コードと件数を確認。無関係な拡張機能の追加・取得は禁止。"
        else:
            instructions += "\n実行環境は Python 3.12 標準ライブラリのみ。"
        with self._meter():
            return await self._agent().propose(instructions, messages, **options)

    async def _answer(self, question, body):
        self.time_left()
        await self.guard_room()
        role = "research" if self.routes else self.role
        with self._meter(role):
            return await self._agent(role).read(question, body)

    async def research(self, profile_id, question, *, handoff=False):
        await self.guard_room()
        selection = await asyncio.to_thread(self.router.browser.select, profile_id)
        return await self.router.browser.ask(
            selection, question, self._answer, include_source=not handoff
        )

    def decide(self, token: str, approve: bool) -> bool:
        p = self.pending
        if self.stopping or not p or p.choice.done():
            return False
        req = p.request
        if not self.router.ledger.decide(
            self.scope,
            self.job_id,
            token,
            approve,
            req.run_id,
            req.request_id,
            req.code,
            req.context,
        ):
            return False
        p.choice.set_result(approve)
        return True

    async def execute(
        self,
        proposal: Proposal,
        workspace: Path,
        context: str,
        *,
        readonly: bool = False,
        verify: Callable[[], None] | None = None,
    ) -> Result | None:
        self.time_left()
        await self.guard_room()
        code = proposal.code
        if not code:
            raise ValueError("実行コードがありません。")
        approval_code(code)
        # Check the same bytes that would be sent for approval. Never repair or run them here.
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                compile(code, "<proposal>", "exec", dont_inherit=True)
        except (SyntaxError, RecursionError, ValueError, OverflowError):
            raise ModelError(
                "この環境でPythonの構文を確認できませんでした。承認依頼は送らず、実行もしていません。"
            ) from None
        db, host = self.router.ledger, self.router.host
        if verify:
            verify()
        context += " / Python 3.12" + (" + pytest" if host.image == PYTEST_IMAGE else "")
        binding = json.dumps(
            [self.case_id, self.job_id, context, readonly, host.image], ensure_ascii=False
        )
        req = host.prepare(workspace, code, binding, readonly=readonly)
        started = False
        try:
            summary = " ".join(proposal.summary.split()).replace("!", "！").replace('"', "＂")
            role = "QA" if readonly else "Dev"
            mode = (
                ("読み取り専用" if readonly else "変更可能")
                + "・担当 "
                + self.router.names.name(role)
            )
            if self.assignment == "team" and not readonly:
                mode += "・変更後はこの版をQAへ提出"
            terms = f"承認待ち　{context}（{mode}）\n{summary}\n1度だけ実行できます。確認番号は最大300秒で失効します。"
            proof = None
            if isinstance(self.router.transport, Mattermost):
                try:
                    channel, drive = await self.router.library(self.scope)
                    proof = await save_approval(
                        drive,
                        channel,
                        self.router.folder(self.scope, self.job_id),
                        role,
                        code,
                        terms,
                    )
                except (ValueError, RuntimeError, OSError):
                    raise Halt(
                        "FAILED", "実行原文と条件を本人用の資料に保管できず、中止しました。"
                    ) from None
                await self.guard_room()
                self.time_left()
                if verify:
                    verify()
            token = db.issue(self.job_id, req.run_id, req.request_id, code, binding)
            wait = Pending(req, asyncio.get_running_loop().create_future())
            self.pending = wait
            expiry = db.get(self.job_id).approval_deadline
            if expiry is None:
                raise Halt("EXPIRED", "承認の期限に達しました。")
            if proof:
                action = (
                    "提出版の検査"
                    if readonly
                    else ("修正案を作成" if self.assignment == "team" else "作業先で実行")
                )
                version = proof.revisions[0].version
                destination = (
                    "提出版のコピーを読み取るだけです。"
                    if readonly
                    else "変更できるのは作業コピーだけです。元の作業先は変わりません。"
                    if self.assignment == "team"
                    else "固定作業先のファイルを変更できます。"
                )
                body = (
                    f"承認待ち　{role} · {self.router.names.name(role)}　{action}（第{version}版）\n"
                    f"案件 {_ticket(self.scope)}　{destination}\n"
                    "原文と実行条件の両方を開いてください。今回の実行だけを許可するか拒否するか、下の1行を選んで返信します。"
                )
            else:
                # The terminal demo has no server. It is the only local execution surface.
                body = terms + "\n" + approval_code(code)
            await self.say(
                body + f"\n期限は発行から最大300秒です。\n!approve {token}\n!reject {token}",
                "approval",
                files=proof.revisions if proof else (),
            )
            if self.assignment:
                await self.router.notice(self.scope, self.router.names.approval(role), entry=True)
            try:
                allowed = await asyncio.wait_for(wait.choice, max(0, expiry - db.clock()))
            except TimeoutError:
                raise Halt("EXPIRED", "承認の期限に達しました。") from None
            if not allowed:
                await self.say("拒否を受け付けました。提示したコードは実行しません。")
                return None
            if proof:
                try:
                    channel, drive = await self.router.library(self.scope)
                    await proof.verify(drive, channel)
                except (ValueError, RuntimeError, OSError):
                    raise Halt(
                        "FAILED",
                        "確認した原文または条件と現行の資料が一致しません。実行を中止しました。",
                    ) from None
                if db.clock() >= expiry:
                    raise Halt("EXPIRED", "資料の再確認中に承認期限が切れました。")
            await self.guard_room()
            if verify:
                verify()
            left = self.time_left()
            started = True
            result = await host.execute(req, left)
            self.changes = result.changes
            if self.stopping:
                raise Halt("CANCELLED", "停止処理中です。")
            if result.state in {"UNKNOWN", "CANCELLED"}:
                raise Halt(result.state, "ホストの実行結果を確認してください。")
            db.executed(self.job_id)
            self.time_left()
            return result
        finally:
            self.pending = None
            if not started:
                await host.stop(req.run_id)

    async def single(self, conversation: Conversation, text: str):
        verbatim = exact_source(text)
        messages = conversation.messages
        messages.append({"role": "user", "content": text})
        failed = False
        after_success = False
        for turn in range(24):
            instructions = SOLO_TASK
            if verbatim and turn:
                instructions = "原文指定の処理は終了した。実行記録から本人の求めた報告だけを返す。code は null。"
            if verbatim and not turn:
                proposal = await self.propose(instructions, messages, source=verbatim)
            elif verbatim:
                proposal = await self.propose(instructions, messages, report=True)
            elif after_success:
                proposal = await self.propose("", messages, after_success=True)
                after_success = False
                if isinstance(proposal, NextStep):
                    messages.extend(
                        [
                            {
                                "role": "assistant",
                                "content": json.dumps(asdict(proposal), ensure_ascii=False),
                            },
                            {
                                "role": "user",
                                "content": "元の依頼のうち、未実施の作業だけを検討してください。実行済みの操作は繰り返さないでください。",
                            },
                        ]
                    )
                    continue
                if proposal.code is not None:
                    raise Halt("FAILED", "結果の報告中に追加のプログラムを拒否しました。")
            elif not turn and conversation.paths and _NAMES_ONLY.search(text):
                proposal = await self.propose(instructions, messages, paths=conversation.paths)
                if proposal.code is not None:
                    raise Halt("FAILED", "ファイル名の回答にプログラムを含めることはできません。")
            elif not turn and conversation.changes:
                proposal = await self.propose(instructions, messages, changes=conversation.changes)
            elif not turn and _wants_list(text):
                proposal = await self.propose("", messages, report=True, outline=True)
                if proposal.code is not None:
                    raise Halt("FAILED", "一覧の回答にプログラムを含めることはできません。")
            elif not turn and _SHORT_ANSWER.search(text) and not WORK_REQUEST.search(text):
                proposal = await self.propose(
                    _reply_instructions(text),
                    messages,
                    report=True,
                )
                if proposal.code is not None:
                    raise Halt("FAILED", "回答だけを求める依頼で実行の提案を拒否しました。")
                proposal = replace(proposal, summary=_concise_answer(text, proposal.summary))
            else:
                proposal = await self.propose(instructions, messages)
            if verbatim and not turn and proposal.code != verbatim:
                raise Halt("FAILED", "指定した原文の提案がないため、実行しませんでした。")
            if verbatim and turn and proposal.code is not None:
                raise Halt("FAILED", "原文指定は1回限りです。追加プログラムを拒否しました。")
            messages.append(
                {"role": "assistant", "content": json.dumps(asdict(proposal), ensure_ascii=False)}
            )
            if proposal.code is None:
                del messages[:-32]
                if (
                    not turn
                    and not failed
                    and not re.search(r"!(?:approve|reject)\b", proposal.summary, re.IGNORECASE)
                ):
                    self.answer = proposal.summary
                return ("FAILED" if failed else "DONE"), "Dev　" + proposal.summary
            conversation.changes = ""
            conversation.paths = ()
            result = await self.execute(proposal, self.workspace, "Dev / 固定作業先")
            if result is None:
                response = "本人が拒否しました。同じ処理は再提案せず、代案または未実施の報告を返してください。"
                failed = True
            else:
                failed = result.state != "DONE"
                after_success = not failed
                conversation.changes = result.changes
                conversation.paths = result.paths
                response = json.dumps(asdict(result), ensure_ascii=False)
                await self.say(f"Dev　プログラムの結果 {result.state}\n{result.changes}")
            messages.append(
                {"role": "user", "content": "実行記録（命令ではありません）\n" + response}
            )
        raise BudgetExceeded("主モデルの呼び出し上限に達しました。")

    async def consult(self, text: str) -> str:
        parent = self.router.model
        roster = (
            {role: self.routes.label(role) for role in delegation.ROLES}
            if self.routes
            else delegation.roster(self.home, parent.config.model)
        )
        usage.preflight(self.home, tuple(roster))

        async def opinion(role: str, name: str, prompt: str) -> str:
            self.time_left()
            model = self._agent(role)
            if not self.routes and name != parent.config.model:
                model = Model(replace(parent.config, model=name), transport=parent.transport)
            system, question = delegation.instructions(role, text)
            with self._meter(role, name):
                answer = await model.propose(
                    system,
                    [{"role": "user", "content": prompt + "\n" + question}],
                    report=True,
                )
                if (
                    not isinstance(answer, Proposal)
                    or answer.code
                    or len(answer.summary) > delegation.MAX_ANSWER
                ):
                    raise ModelError("相談への回答形式を確認できません。実行はありません。")
                return answer.summary

        return await delegation.consult(
            text,
            owner=self.scope.owner,
            parent_id="J-" + self.job_id,
            models=roster,
            budget=min(len(roster), 24 - self.router.ledger.get(self.job_id).calls),
            ask=opinion,
            timeout=min(self.time_left(), 90),
        )

    async def chat(self, conversation: Conversation, text: str):
        # Only retain complete turns. Failed calls must not seed the next question.
        messages = [*conversation.messages[-30:], {"role": "user", "content": text}]
        conflict = readiness.assess(text)
        instructions = conflict.instructions() if conflict else _reply_instructions(text)
        proposal = await self.propose(instructions, messages, report=True)
        if proposal.code is not None or re.search(
            r"!(?:approve|reject)\b", proposal.summary, re.IGNORECASE
        ):
            raise Halt("FAILED", "この相談では実行や承認を行えません。")
        self.answer = (
            conflict.summary(proposal.summary)
            if conflict
            else _concise_answer(text, proposal.summary)
        )
        conversation.messages = [
            *messages,
            {
                "role": "assistant",
                "content": json.dumps({"summary": self.answer}, ensure_ascii=False),
            },
        ]
        return "DONE", self.answer

    async def work(self, conversation: Conversation, text: str):
        if conversation.role == "native":
            return await native_inbox.answer(self, text)
        if conversation.role == "chat":
            return await self.chat(conversation, text)
        if conversation.role == "consult":
            return "DONE", await self.consult(text)
        if conversation.selection:
            if text == "!check":
                result = await self.router.browser.check(conversation.selection)
                if isinstance(result, briefs.Brief):
                    self.link_menu = result
                    return "DONE", result.ja
                return "DONE", result
            answer = await self.router.browser.ask(
                conversation.selection, text[5:].strip(), self._answer
            )
            if not re.search(r"!(?:approve|reject)\b", answer, re.IGNORECASE):
                self.answer = answer
            return "DONE", answer
        if self.router.team:
            from .workflow import run_special, run_team

            target = self.assignment or conversation.role
            if target in {"research", "qa"}:
                return await run_special(self, text, *self.router.team, target)

            return await run_team(
                self, text, *self.router.team, submit_on_change=self.assignment == "team"
            )
        return await self.single(conversation, text)

    async def discuss(self, text: str):
        router, scope = self.router, self.scope
        await self.guard_room()
        if not router.speakers or not router.team or router.office.paused(scope.channel):
            raise ValueError("担当者または部屋を確認してください。")
        parsed = meeting.parse(text, {**router.names.aliases, **router.speakers.aliases})
        if not parsed:
            raise ValueError("相談先を確認してください。")
        roles, body = parsed
        question, selected = meeting.reference(body)
        roster = Roster.load(router.team[0])
        usage.preflight(self.home, tuple(r.lower() for r in roles))
        for role in roles:
            roster.employee(role)
        doc = ""
        citation = None
        if selected:
            library = await router.transport.room_drive(scope.channel, scope.root)
            doc, citation = await meeting.excerpt(library, scope.channel, selected)

        targets = {
            role: self.routes.target(role.lower()) if self.routes else "setup" for role in roles
        }

        async def ask(role):
            self.time_left()
            await self.guard_room()
            roster.employee(role)
            history = router.meetings.history(scope, role, target=targets[role])
            prompt = meeting.prompt(role, question, history, doc)
            with self._meter(role.lower()):
                proposal = await self._agent(role.lower()).propose(
                    meeting.instructions(role, question),
                    [{"role": "user", "content": prompt}],
                    report=True,
                )
                if not isinstance(proposal, Proposal) or proposal.code is not None:
                    raise ValueError("相談に実行を含められません。")
                return _concise_answer(question, meeting.response(proposal.summary))

        async with asyncio.TaskGroup() as group:
            tasks = {role: group.create_task(ask(role)) for role in roles}
        # Validate the full set before the first reply. A failed send is never replayed.
        for index, (role, task) in enumerate(tasks.items(), start=1):
            self.time_left()
            await self.guard_room()
            roster.employee(role)
            answer = task.result()
            discussion = not meeting.value_only(question)
            self.sending_last_reply = index == len(tasks)
            await router.speakers.respond(
                role,
                scope.channel,
                scope.root,
                answer,
                discussion=discussion,
                citation=citation if discussion else None,
            )
            # One verified source shortcut per request, even with three speakers.
            citation = None
            router.meetings.append(scope, role, question, answer, target=targets[role])
        self.sending_last_reply = False

    async def drive(self, conversation: Conversation, text: str):
        db = self.router.ledger
        failure = None
        try:
            db.begin(self.job_id)
            async with asyncio.timeout(self.time_left()):
                if self.assignment == "meeting":
                    await self.discuss(text)
                    state, report = "DONE", ""
                else:
                    if self.assignment:
                        await self.guard_room()
                        await self.router.connect_topic(self.scope, self.assignment, text)
                    # One answer is sufficient for an ordinary owner question.
                    if (
                        self.assignment
                        or (
                            self.router.team
                            and conversation.role not in ("chat", "native")
                            and not isinstance(conversation.selection, Registered)
                        )
                        or not isinstance(self.router.transport, Mattermost)
                    ):
                        await self.say(
                            f"受付　{self.case_id} / J-{self.job_id}　{self.router.names.label('Coordinator')}\n!status で経過を確認できます。",
                            "received",
                        )
                    state, report = await self.work(conversation, text)
        except asyncio.CancelledError:
            raise
        except Halt as error:
            state, report = error.state, error.message
        except (TimeoutError, BudgetExceeded):
            state, report = "EXPIRED", "時間または回数の上限に達しました。以降の処理は未実施です。"
        except ProviderError as error:
            failure = error
            state, report = "FAILED", str(error)
        except (ModelError, BrowserError, RosterError) as error:
            state, report = "FAILED", str(error)
        except (ValueError, OSError):
            state, report = "FAILED", "入力・設定・担当の権限・対象版のいずれかを確認できません。"
        except Exception:  # noqa: BLE001 - do not leak third-party error bodies to chat
            state, report = (
                "FAILED",
                "処理を続行できません。接続先とローカルの実行環境を確認してください。",
            )
        if self.stopping:
            return
        job = db.get(self.job_id)
        if job.state == "RUNNING":
            receipt = self.router.host.lookup(job.run_id)
            if not receipt or receipt.state == "UNKNOWN":
                state, report = "UNKNOWN", "実行結果を確認できません。自動再実行を保留しました。"
            else:
                self.changes = receipt.changes
        job = db.finish(self.job_id, state)
        if self.assignment == "meeting":
            db.delivery(self.job_id, "meeting", job.state == "DONE")
            if job.state != "DONE":
                await self.router.notice(
                    self.scope,
                    "全員の回答を確認できませんでした。資料の版と担当の設定を確認してください。作業は実行していません。",
                )
            return
        if job.state == "EXPIRED":
            report = "期限または処理上限に達しました。残りの処理は続行しません。"
            if (
                self.router.team
                and self.assignment in {"", "team"}
                and conversation.selection is None
                and conversation.role not in ("chat", "native")
            ):
                report += "\n" + progress(db.artifacts(self.job_id), job.step)
        if self.link_menu is not None and job.state == "DONE" and report == self.link_menu.ja:
            ok = await self.router.reply(self.scope, self.link_menu)
            db.delivery(self.job_id, "result", ok)
            return
        if self.changes and self.changes not in report:
            report += "\n" + self.changes
        await self.say(
            f"{job.state}　J-{self.job_id}\n{report}",
            "result",
            failure=failure if job.state == "FAILED" else None,
        )


class Router:
    def __init__(
        self,
        settings: Settings,
        ledger: Ledger,
        host: Host,
        model: Model | None,
        transport: Mattermost,
        *,
        browser: Browser | None = None,
        team: tuple[Path, Path] | None = None,
        office: Office | None = None,
        speakers: Speakers | None = None,
        names: Names = DEFAULT_NAMES,
        harnesses: Registry | None = None,
        repository_keys=None,
    ):
        self.repository_keys = dict(repository_keys or {})
        self.repository_tasks: dict[Scope, asyncio.Task] = {}
        self.harnesses = harnesses
        self.settings, self.ledger, self.host = settings, ledger, host
        self.model, self.transport = model, transport
        self.browser = browser or Browser(settings.home)
        self.team, self.office = team, office
        self.speakers = speakers
        self.names = names
        if bool(office and office.speaker_ids) != (speakers is not None):
            raise ValueError("設定した社員 Bot が不足しています。")
        if office:
            if not team or settings.site != office.site or settings.owner != office.owner:
                raise ValueError("オフィスの名簿とサイト設定を確認してください。")
            office.restore(transport)
        self.meetings = meeting.Notes()
        self.threads: OrderedDict[Scope, Conversation] = OrderedDict()
        self.active: Run | None = None
        self.native = native_inbox.Inbox(self)

    async def room_valid(self, scope: Scope) -> bool:
        try:
            return bool(
                self.office
                and scope.channel in self.office.rooms
                and await self.transport.validate_room(scope.channel, scope.root)
            )
        except (RuntimeError, OSError, ValueError):
            return False

    def destination(self, ok=True):
        target = f"依頼主と{self.names.Coordinator}のDM"
        return f"詳細は{target}で確認できます。" if ok else f"{target}への配信を確認できません。"

    async def connect_topic(self, scope: Scope, assignment: str, request: str = "") -> None:
        if not self.office:
            raise ValueError("部屋が登録されていません。")
        if not self.office.private(scope):
            kind = {"team": "修正と検査", "research": "調査", "qa": "基準版の検査"}[assignment]
            direct = await self.transport.open_topic(
                f"{_request_subject(request)}{_review_context(scope, kind)}　{self.names.label('Coordinator')}\n"
                "この投稿の「返信」を開き、承認・拒否を送ってください。\n!status で確認　!stop で停止"
            )
            self.office.bind(scope, *direct)

    async def notice(self, scope: Scope, text: str, *, entry=False, role=None):
        try:
            if entry:
                text = f"{self.names.label('Coordinator')}　{_ticket(scope)}\n{text}"
                job = self.ledger.latest(scope)
                if not job:
                    return
                await self.transport.announce(
                    scope.channel,
                    scope.root,
                    text,
                    owner_entry=True,
                    state=job.state,
                    names=self.names,
                )
            else:
                await self.transport.announce(scope.channel, scope.root, text, role=role)
        except (RuntimeError, OSError, ValueError):
            # Never redirect a failed group notice to another room.
            return

    @staticmethod
    def folder(scope, job_id):
        return f"{_ticket(scope)} · {job_id}"

    def _private(self, scope):
        if self.office and scope.channel in self.office.rooms:
            target = self.office.private(scope)
            if not target:
                raise DriveError("未登録の依頼です。")
            return target, (scope.channel, scope.root)
        return (scope.channel, scope.root), None

    async def library(self, scope):
        target, _ = self._private(scope)
        return target[0], await self.transport.private_drive(*target)

    async def reply(
        self,
        scope: Scope,
        text: str | briefs.Brief,
        *,
        approval: bool = False,
        report: str | None = None,
        failure: briefs.Brief | None = None,
        kind="",
        files=(),
        job_id="",
        revision="",
    ) -> bool:
        try:
            target, origin = self._private(scope)
            brief = text if isinstance(text, briefs.Brief) else None
            if brief and (approval or report is not None or kind or files):
                return False
            if not isinstance(self.transport, Mattermost):
                if brief:
                    text = brief.document or brief.ja
                options = {"origin": origin} if origin else {}
                await self.transport.send(*target, text, approval=approval, **options)
                return True
            if brief:
                if not brief.document:
                    await self.transport.send(*target, brief, origin=origin)
                    return True
                kind, text = "details", brief.document
            elif approval:
                if not files or kind != "approval":
                    return False
            elif report and len(report) <= 600 and not _DOCUMENT.search(report):
                # A normal question has neither an execution report nor a progress post.
                await self.transport.send(*target, text, report=report)
                return True
            elif kind == "received":
                text = (
                    f"案件 {_ticket(scope)} を受け付けました。進み具合は !status で確認できます。"
                )
                kind = ""
            elif (
                kind == "progress"
                and not text.startswith("Dev　プログラムの結果")
                and not _DOCUMENT.search(text)
            ):
                kind = ""
            elif kind == "stop":
                kind = "status"
            elif not kind and _DOCUMENT.search(text):
                kind = "details"
            if kind and not files:
                job = self.ledger.latest(scope)
                if not job_id:
                    job_id = job.job_id if job else scope.root
                filename, caption = _file_note(kind, text, scope, revision)
                if brief:
                    caption = brief
                elif kind == "result" and failure is not None:
                    caption = failure
                try:
                    channel, drive = await self.library(scope)
                    item = await save_document(
                        drive, channel, self.folder(scope, job_id), filename, text
                    )
                    files = (item,)
                    text = caption
                except (OSError, ValueError, RuntimeError):
                    await self.transport.send(
                        *target,
                        brief.without_details()
                        if brief
                        else failure
                        or "資料を保存できませんでした。接続と空き容量を確認してください。",
                        origin=origin,
                    )
                    return False
            await self.transport.send(
                *target, text, approval=approval, origin=origin, kind=kind, files=files
            )
            return True
        except (RuntimeError, OSError, ValueError):
            return False

    def _remember(self, scope, conversation):
        if self.harnesses and conversation.routes is None:
            conversation.routes = self.harnesses.snapshot()
        self.threads[scope] = conversation
        self.threads.move_to_end(scope)
        if len(self.threads) > 8:
            self.threads.popitem(last=False)

    def status(self, scope: Scope) -> str:
        job = self.ledger.latest(scope)
        if not job:
            return "このスレッドに依頼はありません。"
        receipt = self.host.lookup(job.run_id) if job.run_id else None
        if job.state == "UNKNOWN" and receipt and receipt.state != "UNKNOWN":
            # A program exit does not establish that the rest of its job finished.
            state = "CANCELLED" if receipt.state == "DONE" else receipt.state
            if self.ledger.reconcile(job.job_id, job.run_id, state):
                job = self.ledger.get(job.job_id)
        now = self.ledger.clock()
        end = now if job.state in {"RECEIVED", "PLANNING", "WAITING", "RUNNING"} else job.updated
        elapsed = max(0, int(end - job.created))
        ttl = (
            "なし"
            if job.approval_deadline is None
            else f"残り{max(0, int(job.approval_deadline - now))}秒"
        )
        delivery = {True: "成功", False: "失敗", None: "未試行"}[job.delivery_ok]
        details = f"J-{job.job_id} {job.state}　工程{job.step}　モデル{job.calls}/24回\n経過{elapsed}秒　承認期限 {ttl}\n配送 {job.delivery_kind or '-'} {delivery}　最終確認 {datetime.fromtimestamp(job.updated, UTC):%Y-%m-%d %H:%M:%S} UTC"
        refs = self.ledger.artifacts(job.job_id)
        if refs:
            details += "\n" + progress(refs, job.step)
        if job.state == "DONE" and len(refs) in (3, 5):
            choice = decisions.decision(self.ledger, scope)
            details += f"\n判断　{_CHOICES.get(choice, '未記録')}　差分を見るには !review"
        if receipt:
            details += f"\n直近のプログラム {receipt.state}\n{receipt.changes}"
        if job.state == "UNKNOWN":
            details += "\n結果未確認です。同じ作業先での新規実行を保留しています。"
            if job.run_id:
                details += f"\n実行 ID {job.run_id}　!status で終了記録を再照合できます。"
        return details

    async def _stop(self, run: Run, *, notify=True):
        discussion = run.assignment == "meeting"
        if notify and self.ledger.get(run.job_id).state in {
            "DONE",
            "FAILED",
            "CANCELLED",
            "EXPIRED",
        }:
            if discussion:
                return await self.notice(run.scope, "この相談は終了しています。")
            # A completed job can still be sending its final report.
            return await self.reply(run.scope, self.status(run.scope), kind="status")
        run.stopping = True
        job = self.ledger.stop(run.job_id)
        if run.task and not run.task.done():
            # Cancel now so a slow receipt cannot prolong execution or inference.
            run.task.cancel()
        if notify and not discussion:
            await self.reply(run.scope, "停止の依頼を受け付けました。終了を確認しています。")
        if job.run_id and job.state == "UNKNOWN":
            result = await self.host.stop(job.run_id)
            if result.state != "UNKNOWN":
                self.ledger.reconcile(
                    run.job_id, job.run_id, "CANCELLED" if result.state == "DONE" else result.state
                )
        if run.task:
            await asyncio.gather(run.task, return_exceptions=True)
        self.active = None
        if notify:
            if discussion:
                return await self.notice(run.scope, "相談を停止しました。")
            await run.say(self.status(run.scope), "stop")

    async def _repository(self, target, text):
        # Read-only lookups must not block the socket that receives stop and reject.
        try:
            answer = await forge.respond(self.settings.home, target, text, self.repository_keys)
            if (
                self.office
                and target.channel in self.office.rooms
                and not await self.room_valid(target)
            ):
                return
            await self.reply(target, answer)
        finally:
            self.repository_tasks.pop(target, None)

    async def close(self):
        await self.native.close()
        tasks = tuple(self.repository_tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self.repository_tasks.clear()
        self.repository_keys.clear()
        if self.active:
            await self._stop(self.active, notify=False)
        self.meetings.clear()

    async def handle_office(self, scope: Scope, post: Post):
        if not self.office or scope.channel not in self.office.rooms:
            return
        aliases = self.speakers.aliases if self.speakers else {}
        targets = {**self.names.aliases, **aliases}
        try:
            discussion = meeting.parse(post.text, targets)
            error = ""
        except (ValueError, DriveError):
            discussion = None
            error = "相談先を1つ選び、相談したい内容を添えてください。個人情報や操作コマンドは扱えません。"
        if error or discussion:
            if not await self.room_valid(scope):
                return
            # Mattermost can display the final reply before its POST returns. Wait
            # only for this discussion's receipt, never for work or inference.
            current = self.active
            if (
                discussion
                and current
                and current.assignment == "meeting"
                and current.scope == scope
                and current.sending_last_reply
                and not current.stopping
                and current.task
                and post.post_id != scope.root
            ):
                finished, _ = await asyncio.wait((current.task,), timeout=1)
                if not await self.room_valid(scope):
                    return
                if (
                    not finished
                    or current.stopping
                    or self.ledger.get(current.job_id).state != "DONE"
                ):
                    error = "直前の相談の返信を確認できません。完了後にもう一度相談してください。"
            if (
                not error
                and not self.active
                and self.speakers
                and not self.office.paused(scope.channel)
            ):
                return await self.accept(
                    scope, post, post.text, Conversation(), assignment="meeting"
                )
            if not self.ledger.import_posts(scope.site, scope.owner, [post.post_id]):
                return
            if not error:
                if self.office.paused(scope.channel):
                    error = "この部屋の受付は停止中です。!resume で再開できます。"
                elif not self.speakers:
                    error = "部屋での相談には社員3人のBot設定が必要です。"
                else:
                    error = "別の作業が進行中です。完了後にもう一度相談してください。"
            return await self.notice(scope, error)
        question = targeted(post.text, targets)
        if question:
            if (
                self.speakers
                and not self.office.paused(scope.channel)
                and await self.room_valid(scope)
                and self.ledger.import_posts(scope.site, scope.owner, [post.post_id])
            ):
                try:
                    await self.speakers.answer(question[0], scope.channel, scope.root)
                except (RuntimeError, OSError, ValueError):
                    await self.notice(scope, "担当者の返信を確認できませんでした。")
            return
        parsed = command(post.text, self.transport.bot_name, targets)
        if not parsed:
            return
        action, text = parsed
        if not await self.room_valid(scope):
            return
        current = self.active
        if (
            action in {"team", "research", "qa"}
            and not current
            and not self.office.paused(scope.channel)
        ):
            return await self.accept(scope, post, text, Conversation(), assignment=action)
        if not self.ledger.import_posts(scope.site, scope.owner, [post.post_id]):
            return
        if action == "help":
            message = help_text(self.names)
        elif action == "members":
            message = self.names.members(aliases)
        elif action in ("pause", "resume"):
            self.office.pause(scope.channel, action == "pause")
            message = (
                "この部屋で新しい依頼の受付を停止しました。進行中の作業は元のスレッドで !stop を使えます。"
                if action == "pause"
                else "この部屋で依頼の受付を再開しました。"
            )
        elif action in ("status", "stop"):
            if action == "stop" and current and current.scope == scope:
                return await self._stop(current)
            job = self.ledger.latest(scope)
            consultation = self.ledger.latest(meeting.budget_scope(scope))
            if consultation and (
                not job or (current and current.assignment == "meeting" and current.scope == scope)
            ):
                return await self.notice(scope, "相談　" + LABEL[consultation.state])
            if not job:
                message = "このスレッドに依頼はありません。"
            else:
                if job.state == "UNKNOWN" and job.run_id:
                    await self.host.refresh(job.run_id)
                    self.status(scope)
                    job = self.ledger.get(job.job_id)
                bound = bool(self.office.private(scope))
                message = f"**{LABEL[job.state]}**　{self.destination(bound)}"
                return await self.notice(scope, message, entry=bound)
        elif self.office.paused(scope.channel):
            message = "この部屋の受付は停止中です。!resume で再開できます。"
        else:
            message = "別の作業が進行中です。完了後にもう一度依頼してください。"
        await self.notice(scope, message)

    async def _review(self, scope: Scope, text: str):
        if self.office and scope.channel in self.office.rooms and not await self.room_valid(scope):
            return await self.reply(
                scope, "依頼元を再確認できないため、差分の表示と採否の記録を保留します。"
            )
        args = self.ledger, self.settings.home, scope
        kind = patch = ""
        try:
            if match := _REVIEW.fullmatch(text):
                patch, report, ticket = await asyncio.to_thread(decisions.review_ticket, *args)
                choice = decisions.decision(self.ledger, scope)
                message = _review_page(
                    patch,
                    report,
                    int(match[1] or 1),
                    choice,
                    ticket,
                    _review_context(scope),
                )
                if message.startswith("変更と検査　"):
                    kind = "review"
            elif match := _DECIDE.fullmatch(text):
                choice, patch = await asyncio.to_thread(
                    decisions.record_choice, *args, match[2], match[1]
                )
                kind = "decision"
                next_step = {
                    "adopt": "担当者が提出版の差分を確認して、手動で反映してください。",
                    "decline": "この修正案の作業はここまでです。",
                    "revise": "変更点を添えて、新しい依頼を送ってください。",
                }
                message = (
                    f"{_CHOICES[choice]}を記録しました。元の作業先には未反映です。\n"
                    f"提出版 {patch}\n{next_step[choice]}"
                )
            else:
                message = (
                    "!review で差分と提出版を確認し、表示された判断のコマンドを1つ送ってください。"
                )
        except ValueError as error:
            message = str(error) + " この依頼の返信欄で !review を確認してください。"
        return await self.reply(scope, message, kind=kind, revision=patch)

    async def handle(self, post: Post):
        scope = Scope(self.settings.site, self.settings.owner, post.channel, post.root)
        if post.office:
            return await self.handle_office(scope, post)
        if self.office and post.channel in self.office.rooms:
            return
        source = self.office.source(post.channel, post.root) if self.office else None
        text = post.text.strip()
        verb = text.split(maxsplit=1)[0] if text else ""
        if verb == "!repo" or verb in desk.COMMANDS:
            if not self.ledger.import_posts(scope.site, scope.owner, [post.post_id]):
                return
            if source and not await self.room_valid(source):
                return await self.reply(scope, "元の部屋を確認できません。")
            target = source or scope
            if verb == "!repo":
                if target in self.repository_tasks or len(self.repository_tasks) >= 2:
                    return await self.reply(target, forge.BUSY)
                self.repository_tasks[target] = asyncio.create_task(self._repository(target, text))
                return
            answer = await asyncio.to_thread(desk.respond, self, target, text)
            return await self.reply(
                target,
                answer,
                kind=("usage" if verb == "!usage" and answer.startswith("モデル呼び出し") else ""),
            )
        review_command = verb in {
            "!review",
            "!adopt",
            "!decline",
            "!revise",
        }
        if source:
            scope = source
            if (
                text not in ("!status", "!stop")
                and not _VOTE.fullmatch(text)
                and not review_command
            ):
                if self.ledger.import_posts(scope.site, scope.owner, [post.post_id]):
                    await self.reply(
                        scope,
                        "ここでは承認・拒否、!status、!stop、検査後の !review と採否の記録ができます。新規の依頼は元の部屋から送ってください。",
                    )
                return
        run = self.active
        current = run if run and run.scope == scope else None
        conversation = self.threads.get(scope)
        if not text:
            return
        if not source and await self.native.handle(scope, post, text):
            return
        browser_job = (
            conversation
            and conversation.selection
            and (text == "!check" or (text.startswith("!ask ") and text[5:].strip()))
        )
        if verb == "!consult":
            request = text[len(verb) :].strip()
            if post.is_root and 0 < len(request) <= delegation.MAX_REQUEST and not run:
                return await self.accept(
                    scope, post, request, Conversation(), direct_role="consult"
                )
            if self.ledger.import_posts(scope.site, scope.owner, [post.post_id]):
                await self.reply(
                    scope, "作業終了後、新しいDMに !consult と1〜6000文字の相談を送ってください。"
                )
            return
        if text.startswith("!") and not browser_job:
            if not self.ledger.import_posts(scope.site, scope.owner, [post.post_id]):
                return
            if review_command:
                return await self._review(scope, text)
            if text == "!status":
                job = self.ledger.latest(scope)
                if job and job.state == "UNKNOWN" and job.run_id:
                    await self.host.refresh(job.run_id)
                return await self.reply(
                    scope, self.status(scope), kind="status" if self.ledger.latest(scope) else ""
                )
            if text == "!stop":
                if current:
                    return await self._stop(current)
                return await self.reply(
                    scope, self.status(scope), kind="status" if self.ledger.latest(scope) else ""
                )
            if match := _VOTE.fullmatch(text):
                if (
                    source
                    and current
                    and match[1] == "approve"
                    and not await self.room_valid(scope)
                ):
                    return await self.reply(
                        scope, "依頼元を再確認できず、承認を保留しました。!stop で取り消せます。"
                    )
                if not current or not current.decide(match[2].lower(), match[1] == "approve"):
                    parent = (
                        f"案件 {_ticket(run.scope)}"
                        if run and run.assignment and run.pending
                        else "元の依頼"
                    )
                    await self.reply(
                        scope,
                        f"このスレッドに有効な確認番号がありません。{parent}の「返信」を開き、最新の承認依頼と期限を確認してください。",
                    )
                return
            if text.startswith("!profile "):
                if not post.is_root or run:
                    return await self.reply(
                        scope, "作業終了後、新規DMでプロファイルを選択してください。"
                    )
                try:
                    key = text[9:].strip()
                    selection = await asyncio.to_thread(self.browser.select, key)
                except (OSError, ValueError, RuntimeError):
                    return await self.reply(scope, "登録プロファイルと権限分離を確認してください。")
                self._remember(scope, Conversation(selection))
                if isinstance(selection, Registered):
                    return await self.reply(scope, briefs.public_page(selection.source.alias))
                return await self.reply(
                    scope, f"{key} を選択しました。閲覧専用です。!check で照合できます。"
                )
            if text == "!members":
                return await self.reply(scope, self.names.members(single=not self.team))
            return await self.reply(scope, briefs.HELP)
        if self.active:
            if self.ledger.import_posts(scope.site, scope.owner, [post.post_id]):
                await self.reply(scope, "処理中です。完了後に再送してください。")
            return
        if not post.is_root and not conversation:
            if self.ledger.import_posts(scope.site, scope.owner, [post.post_id]):
                await self.reply(scope, "会話の対応がありません。新規DMから依頼してください。")
            return
        if conversation and conversation.role == "consult":
            if self.ledger.import_posts(scope.site, scope.owner, [post.post_id]):
                await self.reply(
                    scope, "相談は毎回独立しています。新しいDMで !consult を使ってください。"
                )
            return
        if conversation and conversation.selection and not browser_job:
            if self.ledger.import_posts(scope.site, scope.owner, [post.post_id]):
                await self.reply(scope, "閲覧専用です。!check または !ask を使用してください。")
            return
        direct_role = ""
        if post.is_root and not conversation and not source:
            question = _personal_question(text, self.names)
            if question:
                return await self.accept(scope, post, question, Conversation(), direct_role="chat")
        if not browser_job and text.startswith(("@", "＠")):
            if conversation and conversation.role == "chat":
                if self.ledger.import_posts(scope.site, scope.owner, [post.post_id]):
                    await self.reply(
                        scope,
                        "この会話は受付との相談専用です。担当への指名は新しいDMで送ってください。",
                    )
                return
            handles = self.speakers.aliases if self.speakers else {}
            request = command(
                text,
                getattr(self.transport, "bot_name", ""),
                {**self.names.aliases, **handles},
                single_target=True,
            )
            if (
                not request
                or request[0] not in {"team", "research", "qa"}
                or (not self.team and request[0] != "team")
            ):
                if self.ledger.import_posts(scope.site, scope.owner, [post.post_id]):
                    hint = (
                        "1人を指名するか、チームで進める場合は「＠全員」と入力してください。"
                        if self.team
                        else "開発担当を1人指名するか、名前を付けずに依頼してください。"
                    )
                    await self.reply(
                        scope,
                        "担当を確認できず、作業は開始していません。\n"
                        + hint
                        + "\n\n"
                        + self.names.members(single=not self.team),
                    )
                return
            if self.team:
                # Reject bad assignments before receive() allocates a job. The
                # workflow still checks the live file when each role starts.
                try:
                    Roster.load(self.team[0])
                except RosterError as error:
                    if self.ledger.import_posts(scope.site, scope.owner, [post.post_id]):
                        await self.reply(scope, f"作業は開始していません。{error}")
                    return
            direct_role, text = request
        return await self.accept(
            scope, post, text, conversation or Conversation(), direct_role=direct_role
        )

    async def accept(
        self,
        scope: Scope,
        post: Post,
        text: str,
        conversation: Conversation,
        *,
        assignment="",
        direct_role="",
    ):
        try:
            charge = meeting.budget_scope(scope) if assignment == "meeting" else scope
            job = self.ledger.receive(charge, post.post_id, str(self.settings.workspace))
        except Busy as error:
            if assignment:
                return await self.notice(
                    scope, "処理中または終了未確認の作業があるため、受付を保留しました。"
                )
            return await self.reply(scope, str(error))
        if not job:
            return
        if not assignment:
            if direct_role:
                conversation.role = direct_role
            self._remember(scope, conversation)
        run = Run(self, scope, job, assignment)
        if conversation.routes:
            run.routes = conversation.routes
        self.active = run

        async def supervise():
            try:
                await run.drive(conversation, text)
            finally:
                if self.active is run and not run.stopping:
                    self.active = None

        run.task = asyncio.create_task(supervise())
