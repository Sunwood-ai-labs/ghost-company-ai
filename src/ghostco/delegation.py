"""Independent, text-only consultations within a caller-reserved model budget."""

import asyncio
import hashlib
import json
import math
import re
from collections.abc import Awaitable, Callable
from pathlib import Path

MAX_REQUEST = 6000
MAX_ANSWER = 600


ROLES = {
    "research": (
        "調査担当への質問です。依頼文から分かる事実を一つ引用し、"
        "不足する情報を得るために誰に何を聞くか、具体的な質問を一つ書いてください。"
    ),
    "dev": (
        "開発担当への質問です。依頼文で実際に言及された作業だけを対象に、"
        "その作業をどう進めるかとその影響を一文で提案してください。"
        "対象が不明なら、推測せず確認すべきことを答えてください。"
    ),
    "qa": (
        "検査担当への質問です。数量の指定があれば、確認済みの数は途中経過として扱い、"
        "必要な全数を基準にしてください。何をどう確かめ、どんな結果なら合格か、"
        "試験方法と合格条件だけを具体的に一文で答えてください。"
    ),
}


_EN_ROLES = {
    "research": (
        "Cite one fact from the request. Identify the missing information and ask "
        "one specific question of the person who can supply it."
    ),
    "dev": (
        "Propose one concrete step for the work described and explain its impact "
        "in one sentence. If the task is unclear, ask for clarification."
    ),
    "qa": (
        "Describe one test and its pass condition for the entire requested scope in one sentence. "
        "If quantities are given, the count already confirmed is progress only. "
        "State the required total and how to check the outstanding items."
    ),
}


def _english(request: str) -> bool:
    """Localize the role questions without rewriting the request or its answer."""
    explicit = re.search(
        r"\b(?:reply|respond|answer|write) in (English|Japanese)\b|(英語|日本語)で",
        request,
        re.IGNORECASE,
    )
    if explicit:
        return (explicit[1] or explicit[2]).casefold() in {"english", "英語"}
    return bool(re.search(r"[a-zA-Z]", request) and not re.search(r"[ぁ-ヿ一-鿿]", request))


def instructions(role: str, request: str) -> tuple[str, str]:
    if _english(request):
        system = (
            f"You are the {role} employee. Answer only your question after the request. "
            "Reply in English unless the requester specifies another language. "
            "Give one short opinion. Do not assume equipment or requirements. "
            "Do not execute, decide, approve, use tools, write code or delegate."
        )
        return system, _EN_ROLES[role]
    system = (
        f"担当 {role}。依頼文の後にある自分への質問だけに答えてください。"
        "依頼者が指定した言語か依頼文と同じ言語で、短い意見を一つだけ述べます。"
        "質問にない設備や仕様を前提にしないでください。実行や決定はできません。"
        "ツール、コード、操作、再委任は禁止です。"
    )
    return system, ROLES[role]


def roster(home: Path, default: str) -> dict[str, str]:
    """Only select model names at the already configured provider."""
    try:
        raw = (home / "data/consult.json").read_text(encoding="utf-8")
    except FileNotFoundError:
        return dict.fromkeys(ROLES, default)
    try:
        mapped = json.loads(raw)
    except RecursionError:
        raise ValueError("相談先の設定を確認してください。") from None
    if (
        not isinstance(mapped, dict)
        or not 2 <= len(mapped) <= 3
        or not mapped.keys() <= ROLES.keys()
    ):
        raise ValueError("相談先は research, dev, qa のうち2〜3名を指定してください。")
    return {role: mapped[role] for role in ROLES if role in mapped}


async def consult(
    request: str,
    *,
    owner: str,
    parent_id: str,
    models: dict[str, str],
    budget: int,
    ask: Callable[[str, str, str], Awaitable[str]],
    timeout: float = 60,
) -> str:
    """Ask each configured role once. The caller owns authorization and accounting."""
    if not isinstance(models, dict) or not 2 <= len(models) <= 3:
        raise ValueError("相談先は2〜3名で指定してください。")
    roster = tuple(models.items())
    labels = [owner, parent_id, *models.keys(), *models.values()]
    if any(
        not isinstance(label, str)
        or not label.strip()
        or not label.isprintable()
        or len(label) > 128
        or label != label.strip()
        for label in labels
    ):
        raise ValueError("担当者・親ID・社員名・モデル名を確認してください。")
    if type(budget) is not int or budget < len(roster):
        raise ValueError("親のモデル呼び出し予算が不足しています。")
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("相談の期限が不正です。")
    if not isinstance(request, str) or not request.strip() or len(request) > MAX_REQUEST:
        raise ValueError(f"相談文は1〜{MAX_REQUEST}文字で指定してください。")

    preface = (
        "This consultation is read-only. No actions, approvals or delegation. "
        f"Use at most {MAX_ANSWER} characters."
        if _english(request)
        else "読み取り専用の相談です。操作・承認・再委任はできません。"
        f"回答は{MAX_ANSWER}文字以内です。"
    )
    prompt = preface + "\n" + json.dumps({"request": request}, ensure_ascii=False)

    async def opinion(role: str, model: str) -> str:
        answer = await ask(role, model, prompt)
        if not isinstance(answer, str) or not answer.strip() or len(answer) > MAX_ANSWER:
            raise ValueError("相談結果が空か、形式または文字数が不正です。")
        return answer.strip()

    async with asyncio.timeout(timeout):
        tasks = [asyncio.create_task(opinion(*pair)) for pair in roster]
        try:
            answers = await asyncio.gather(*tasks)
        finally:
            # gather alone leaves siblings running when one raises or self-cancels.
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    status = (
        "回答に食い違いの可能性あり（文面が異なります）" if len(set(answers)) > 1 else "文面一致"
    )
    lines = [
        (
            f"親ID={parent_id} 担当者={owner} 入力範囲=ユーザー文のみ（{len(request)}文字）"
            f" 予算={len(roster)}/{budget}回 ツール権限なし"
        ),
        f"{status}。自動採用なし。担当者が判断してください。",
    ]
    for (role, model), answer in zip(roster, answers, strict=True):
        digest = hashlib.sha256(answer.encode()).hexdigest()
        lines.append(
            f"社員={role} モデル={model} 出力参照=sha256:{digest}\n"
            + json.dumps(answer, ensure_ascii=False)
        )
    return "\n".join(lines)
