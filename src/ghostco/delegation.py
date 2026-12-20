"""Independent, text-only consultations within a caller-reserved model budget."""

import asyncio
import hashlib
import json
import math
from collections.abc import Awaitable, Callable
from pathlib import Path

MAX_REQUEST = 6000
MAX_ANSWER = 600


ROLES = {"research": "根拠と不足情報", "dev": "実現方法と影響範囲", "qa": "検証方法とリスク"}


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

    prompt = (
        "読み取り専用の相談です。操作・承認・再委任はできません。"
        f"次のユーザー文について意見だけを{MAX_ANSWER}文字以内で返してください。\n"
        + json.dumps({"request": request}, ensure_ascii=False)
    )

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
