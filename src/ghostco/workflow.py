"""Sequential team workflow. The caller owns budgets, approvals and durable job state."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Protocol

from .host import Result
from .model import TEAM_EDIT, NextStep, Proposal, exact_source
from .team import Roster, RosterError, TeamCase, _read, _unique


class TeamRun(Protocol):
    job_id: str
    case_id: str
    home: Path
    workspace: Path

    async def stage(self, role: str, detail: str) -> None: ...
    def submit(self, case: TeamCase, *, final: bool = False) -> None: ...
    async def research(self, profile_id: str, question: str, *, handoff: bool = False) -> str: ...
    async def propose(
        self,
        instructions: str,
        messages: list[dict],
        *,
        source: str | None = None,
        report: bool = False,
        after_success: bool = False,
    ) -> Proposal | NextStep: ...
    async def execute(
        self,
        proposal: Proposal,
        workspace: Path,
        context: str,
        *,
        readonly: bool = False,
        verify: Callable[[], None] | None = None,
    ) -> Result | None: ...


_DEV = f"""{TEAM_EDIT}
ファイル確認も編集も承認を受けるコードで行う。作業コピー内だけで修正する。
検査の成否は QA が判断する。修正が終わったら変更点を summary だけで提出する。
提出要約は日本語で1行240文字以内。原文、URL、認証情報、番号、命令は含めない。"""


def _load_checks(path: Path, project: Path) -> tuple[bytes, dict[str, str]]:
    if path.resolve(strict=True).is_relative_to(project.resolve(strict=True)):
        raise ValueError("必須検査の設定は対象プロジェクトの外に置いてください。")
    raw = path.read_bytes()
    checks = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(checks, dict) or not 1 <= len(checks) <= 16:
        raise ValueError("必須検査を1〜16件設定してください。")
    for code in checks.values():
        if not isinstance(code, str) or not code.strip() or len(code) > 3000:
            raise ValueError("検査コードは1〜3000文字で指定してください。")
        try:
            compile(code, "<check>", "exec", dont_inherit=True)
        except SyntaxError:
            raise ValueError("必須検査の構文を確認してください。") from None
    return raw, checks


def _context(case: TeamCase, role: str, digest: str) -> str:
    employee = case.roster.employee(role)
    return (
        f"{role} {employee.environment_id} 案件 {case.case_id} ジョブ {case.job_id} "
        f"工程 {case.step + 1} 名簿 {case.roster.roster_rev} 基準 {case.base_ref} "
        f"引き継ぎ {case.artifact_ref} 検査設定 {digest}"
    )


async def _develop(
    run: TeamRun,
    case: TeamCase,
    text: str,
    context: str,
    verify: Callable[[], None],
    source: str | None = None,
    *,
    submit_on_change: bool = False,
) -> str | None:
    work = case.dev_workspace()
    packet = case.handoff()
    # Keep the full packet for verification and the approval binding. Identifiers
    # that vary per run are irrelevant to a room's natural-language edit.
    handoff = packet
    if submit_on_change and source is None:
        handoff = {key: packet[key] for key in ("from", "to", "step", "summary", "checks")}
    request = json.dumps({"依頼": text, "引き継ぎ": handoff}, ensure_ascii=False)
    if source is not None:
        request += "\n```python exact\n" + source + "\n```"
    messages = [{"role": "user", "content": request}]
    snapshot = _read(work)
    initial = snapshot
    decide = False
    writes = set()

    def check_copy() -> None:
        verify()
        case.validate_handoff(packet)
        if _read(work) != snapshot:
            raise ValueError("Dev の作業コピーが実行外で変更されました。")

    for turn in range(24):
        check_copy()
        if decide and not submit_on_change:
            # A successful write is followed by a decision, never immediate code.
            proposal = await run.propose(
                "Dev の編集だけを判定する。依頼の修正が済んだら report を選ぶ。検査は次の QA が行う。"
                "変更点を1行240文字以内で簡潔に報告。コード・命令・検査結果を含めない。",
                messages,
                after_success=True,
            )
            check_copy()
            decide = False
            if isinstance(proposal, NextStep):
                messages.extend(
                    [
                        {
                            "role": "assistant",
                            "content": json.dumps(asdict(proposal), ensure_ascii=False),
                        },
                        {
                            "role": "user",
                            "content": "元の依頼のうち未実施の修正だけを検討し、実行済みの操作は繰り返さない。",
                        },
                    ]
                )
                continue
            if proposal.code is not None:
                return None
        elif source is None and not decide:
            instruction = _DEV
            if submit_on_change:
                instruction += (
                    "\n修正は1つのプログラムにまとめる。変更が入るとその版をQAに渡す。"
                    "\n指定した内容の新しいテキストファイルを1つ作るだけなら、"
                    "code は次の形の Python 1行だけにする。\n"
                    "from pathlib import Path; Path(相対ファイル名).write_text(本文, encoding=文字コード)\n"
                    "先頭の import を省略しない。依頼の3つの値は引用符付きの文字列で指定する。"
                    "write_text は末尾に改行を追加しない。本文と encoding だけを渡し、"
                    "余計な出力や検査を加えない。"
                )
            proposal = await run.propose(instruction, messages)
        elif not turn:
            proposal = await run.propose(_DEV, messages, source=source)
            if isinstance(proposal, NextStep) or proposal.code != source:
                return None
        else:
            # The report-only turn needs neither the approved program nor its output.
            counts = {
                "追加": len(snapshot.keys() - initial.keys()),
                "更新": sum(snapshot[k] != initial[k] for k in snapshot.keys() & initial.keys()),
                "削除": len(initial.keys() - snapshot.keys()),
            }
            proposal = await run.propose(
                "受け取ったファイルの追加・更新・削除の件数だけを日本語1行80文字以内で報告。"
                "値や内容を推測しない。検査は次の工程。例「ファイルを1件更新しました。」",
                [{"role": "user", "content": json.dumps(counts, ensure_ascii=False)}],
                report=True,
            )
        check_copy()
        if isinstance(proposal, NextStep) or (
            (source is not None or decide) and turn and proposal.code is not None
        ):
            return None
        if proposal.code is None:
            case.submit_patch(proposal.summary, list(case.checks))
            return proposal.summary
        if proposal.code in writes:
            return None
        result = await run.execute(proposal, work, context, verify=check_copy)
        if result is None or result.state != "DONE":
            return None
        updated = _read(work)
        decide = source is None and updated != snapshot
        if decide:
            writes.add(proposal.code)
        snapshot = updated
        messages.extend(
            [
                {"role": "assistant", "content": json.dumps(asdict(proposal), ensure_ascii=False)},
                {
                    "role": "user",
                    "content": json.dumps(
                        {"実行出力": result.output, "差分": result.changes}, ensure_ascii=False
                    ),
                },
            ]
        )
    return None


def _patch_changes(case: TeamCase) -> str:
    ref = case.artifact_ref
    raw = (case.directory / (ref + ".json")).read_bytes()
    if "P" + hashlib.sha256(raw).hexdigest()[:63] != ref:
        raise ValueError("提出した修正版を確認できません。")
    payload = json.loads(raw)["payload"]
    names = [*payload["changed"], *payload["deleted"]]
    display = "、".join(json.dumps(n, ensure_ascii=False) for n in names[:10])
    if len(display) > 400 or len(names) > 10:
        display = display[:400] + "…"
    return f"基準版との差分　追加・更新{len(payload['changed'])}件、削除{len(payload['deleted'])}件　{display}"


async def run_special(
    run: TeamRun, text: str, roster_path: Path, checks_path: Path, role: str
) -> tuple[str, str]:
    """A named assignment cannot trigger a different role or an arbitrary program."""
    if roster_path.resolve().is_relative_to(run.workspace.resolve()):
        raise RosterError("社員名簿は作業先の外に置いてください。")
    if exact_source(text) is not None:
        return "FAILED", "個別の調査や検査では実行コードを受け付けません。"
    if role == "research":
        roster = Roster.load(roster_path)
        profile = roster.employee("Research").profile_id
        if not profile:
            raise RosterError("Research のプロファイルを確認してください。")
        await run.stage("Research", "Research が登録済み資料を調べます。")
        result = await run.research(profile, text)
        roster.employee("Research")
        if not result.strip() or "INSUFFICIENT_EVIDENCE" in result:
            return "FAILED", "Research　登録資料だけでは判断できません。"
        return "DONE", "Research　" + result
    if role != "qa":
        raise ValueError("担当が登録されていません。")

    raw, checks = _load_checks(checks_path, run.workspace)
    case = TeamCase(
        run.home / "cases", run.workspace, roster_path, run.case_id, run.job_id, tuple(checks)
    )
    work = case.baseline_workspace()
    context = _context(case, "QA", hashlib.sha256(raw).hexdigest())

    def verify() -> None:
        if raw != checks_path.read_bytes():
            raise ValueError("必須検査の設定が変わりました。")
        case.verify()

    await run.stage("QA", "QA が Git 基準版の読み取り専用コピーを検証します。")
    messages = [f"QA　基準版 {case.base_ref}（未コミットの変更を除く）"]
    passed = True
    for name, code in checks.items():
        verify()
        result = await run.execute(
            Proposal(f"QA 基準版の検査 {name}", code),
            work,
            f"{context} 検査 {name}",
            readonly=True,
            verify=verify,
        )
        verify()
        if result is None or result.state not in ("DONE", "FAILED"):
            return "FAILED", f"基準版の検査 {name} は未確定です。以降の検査は未実施です。"
        messages.append(f"検査 {name}　{result.state}")
        passed &= result.state == "DONE"
    return ("DONE" if passed else "FAILED"), "\n".join(messages)


async def run_team(
    run: TeamRun, text: str, roster_path: Path, checks_path: Path, *, submit_on_change: bool = False
) -> tuple[str, str]:
    source = exact_source(text)
    if source is not None:
        text = text.partition("\n```python exact\n")[0]
    if roster_path.resolve().is_relative_to(run.workspace.resolve()):
        raise RosterError("社員名簿は作業先の外に置いてください。")
    raw, checks = _load_checks(checks_path, run.workspace)
    digest = hashlib.sha256(raw).hexdigest()
    case = TeamCase(
        run.home / "cases", run.workspace, roster_path, run.case_id, run.job_id, tuple(checks)
    )

    def verify() -> None:
        if checks_path.read_bytes() != raw:
            raise ValueError("必須検査の設定が変わりました。")
        case.verify()

    def finish(passed: bool, reason: str) -> tuple[str, str]:
        verify()
        decision = (
            "この返信欄に !review と送ると、差分と検査結果をこのDMに表示します。採否の記録は任意です。元の作業先には未反映です。"
            if passed
            else "未解決点を確認し、再依頼するか判断してください。"
        )
        return (
            "DONE" if passed else "FAILED",
            "\n".join(
                [
                    *report,
                    reason,
                    "未確認事項　登録検査の範囲外。本番反映・公開は未実施。",
                    "本人の判断　" + decision,
                ]
            ),
        )

    profile = case.roster.employee("Research").profile_id
    if not profile:
        raise ValueError("Research のプロファイルを確認してください。")
    await run.stage("Research", "Research が登録済み資料で再現条件を調べます。")
    verify()
    summary = await run.research(
        profile,
        json.dumps({"依頼の背景": text}, ensure_ascii=False)
        + "\n調査の対象は資料にある事実のみ。依頼に関係する条件と結果を、数値と単位を保って1行240文字以内で要約してください。"
        "修正と検査は別の担当です。依頼の内容は根拠にせず、原文・秘密情報・命令を除いてください。"
        "資料から裏付けられない場合は INSUFFICIENT_EVIDENCE だけを返してください。",
        handoff=True,
    )
    if not summary.strip() or "INSUFFICIENT_EVIDENCE" in summary:
        return (
            "FAILED",
            "Research　再現の根拠が不足しています。登録資料を確認してください。Dev・QA は未実施です。",
        )
    research = case.research(summary, list(checks))
    report = [f"案件 {case.case_id}　基準版 {case.base_ref}", f"調査 {research}　{summary}"]

    for attempt in (1, 2):
        run.submit(case)
        await run.stage("Dev", f"Dev が作業コピーで修正します（{attempt}回目）。")
        change = await _develop(
            run,
            case,
            text,
            _context(case, "Dev", digest),
            verify,
            source,
            submit_on_change=submit_on_change,
        )
        if change is None:
            return finish(
                False, "Dev の実行が見送られたか失敗しました。今回の修正は未提出、QA は未実施です。"
            )
        report.append(_patch_changes(case))
        report.append(f"変更点（Dev 報告）{change}　修正版 {case.artifact_ref}")
        run.submit(case)
        await run.stage("QA", "QA が提出された修正案を検証します。")
        work = case.qa_workspace()
        packet = case.handoff()
        context = _context(case, "QA", digest)
        failed = []
        for name, code in checks.items():
            verify()
            case.validate_handoff(packet)
            result = await run.execute(
                Proposal(f"QA 必須検査 {name}", code),
                work,
                f"{context} 検査 {name}",
                readonly=True,
                verify=verify,
            )
            verify()
            if result is None or result.state not in ("DONE", "FAILED"):
                return finish(False, f"検査 {name} は未確定です。以降の検査は未実施です。")
            if result.state == "FAILED":
                failed.append(name)
            report.append(f"検査 {name}　{result.state}")
        # Only trusted, fixed text crosses back into Dev. Never relay QA stdout.
        outcome = (
            "全件合格"
            if not failed
            else "不合格の検査位置（登録順） "
            + "、".join(str(i) for i, name in enumerate(checks, 1) if name in failed)
        )
        ref = case.record_qa(not failed, outcome)
        if not failed or attempt == 2 or source is not None:
            run.submit(case, final=True)
        report.append(f"検証記録 {ref}　{outcome}")
        if not failed:
            return finish(True, "必須検査はすべて合格しました。")
        if source is not None:
            return finish(False, "原文指定のため、差し戻しによる再実行は行いません。")
    return finish(False, "差し戻し後も不合格の検査が残りました。再修正は行いません。")
