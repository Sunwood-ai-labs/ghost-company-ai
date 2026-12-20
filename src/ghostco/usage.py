"""One durable reservation per model call. No prompts or response bodies."""

import asyncio
import json
import re
from collections import Counter, defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .ledger import BudgetExceeded, Ledger

ROLES = ("single", "research", "dev", "qa")
_current: ContextVar[list[int | None] | None] = ContextVar("model_usage", default=None)


def capture_tokens(value: object) -> None:
    target = _current.get()
    if target is None or not isinstance(value, dict):
        return
    for i, key in enumerate(("prompt_tokens", "completion_tokens")):
        n = value.get(key)
        if type(n) is int and 0 <= n < 2**63:
            target[i] = n


def _settings(home: Path | None) -> tuple[dict, dict]:
    if home is None:
        return {}, {}
    try:
        raw = (home / "data/usage.json").read_text(encoding="utf-8")
        config = json.loads(raw, parse_float=Decimal)
        if not isinstance(config, dict) or config.keys() - {"limits", "prices"}:
            raise ValueError
        limits = config.get("limits", {})
        prices = config.get("prices", {})
        if not isinstance(limits, dict) or not isinstance(prices, dict):
            raise TypeError
        for role, limit in limits.items():
            if role not in ROLES or type(limit) is not int or not 0 <= limit <= 24:
                raise ValueError
        for model, price in prices.items():
            if (
                not model.strip()
                or not isinstance(price, dict)
                or set(price) != {"currency", "input_per_million", "output_per_million"}
            ):
                raise ValueError
            if not re.fullmatch("[A-Z]{3}", price["currency"]):
                raise ValueError
            for key in ("input_per_million", "output_per_million"):
                n = price[key]
                if type(n) not in (int, Decimal) or not 0 <= n <= 10**12:
                    raise ValueError
                if n and Decimal(n).adjusted() < -30:
                    raise ValueError
        return limits, prices
    except FileNotFoundError:
        return {}, {}
    except (OSError, ValueError, TypeError, RecursionError, InvalidOperation):
        raise BudgetExceeded("data/usage.json の形式と読み取り権限を確認してください。") from None


def preflight(home: Path, roles: tuple[str, ...]) -> None:
    """Reject a fresh consultation before sending anything to a disabled role."""
    limits, _ = _settings(home)
    if any(limits.get(role, 24) < count for role, count in Counter(roles).items()):
        raise BudgetExceeded("担当別の相談回数を超えます。")


@contextmanager
def record(ledger: Ledger, job_id: str, role: str, model_name: str, *, home: Path | None = None):
    if role not in ROLES:
        raise ValueError("役割が不正です。")
    limits, _ = _settings(home)
    seq = ledger.reserve_call(job_id, role=role, model=model_name, limit=limits.get(role, 24)).calls
    tokens: list[int | None] = [None, None]
    previous = _current.set(tokens)
    outcome = "unknown"
    try:
        yield
    except asyncio.CancelledError:
        outcome = "cancelled"
        raise
    except Exception:
        outcome = "failed"
        raise
    else:
        outcome = "success"
    finally:
        _current.reset(previous)
        ledger.finish_call(job_id, seq, outcome, (tokens[0], tokens[1]))


def _units(values: list[int | None]) -> str:
    known = [n for n in values if n is not None]
    if not known:
        return "不明"
    missing = len(values) - len(known)
    return f"{sum(known)} token" + (f"（ほか{missing}回不明）" if missing else "")


def report(ledger: Ledger, job_id: str, *, home: Path | None = None) -> str:
    total, rows = ledger.call_history(job_id)
    lines = [f"モデル呼び出し 合計{total}回（上限24回）"]
    try:
        _, prices = _settings(home)
    except BudgetExceeded as exc:
        lines.append(str(exc))
        prices = {}
    for role in ROLES:
        calls = [row for row in rows if row["role"] == role]
        if not calls:
            continue
        counts = Counter(row["outcome"] for row in calls)
        targets = list(
            dict.fromkeys(
                r["model"]
                for r in calls
                if re.fullmatch(
                    r"(?:zai|zhipu|claude-glm|opencode)/[A-Za-z0-9._:+-]{1,100}", r["model"]
                )
            )
        )
        if targets:
            lines.append(f"{role} 実行先 / Runtime " + ", ".join(targets))
        lines.append(
            f"{role} {len(calls)}回（成功{counts['success']}・取消{counts['cancelled']}・"
            f"失敗{counts['failed']}・不明{counts['unknown']}）"
        )
        lines.append(
            f"実測（API報告） 入力{_units([r['input_tokens'] for r in calls])} / "
            f"出力{_units([r['output_tokens'] for r in calls])}"
        )
        costs = defaultdict(Decimal)
        missing = 0
        for row in calls:
            price = prices.get(row["model"])
            a, b = row["input_tokens"], row["output_tokens"]
            if not price or a is None or b is None:
                missing += 1
                continue
            costs[price["currency"]] += (
                Decimal(a) * price["input_per_million"] + Decimal(b) * price["output_per_million"]
            ) / 1_000_000
        parts = [f"{cost.normalize():f} {currency}" for currency, cost in costs.items()]
        if missing:
            parts.append(f"{missing}回分不明")
        lines.append("推定費用 " + "、".join(parts))
    if total > len(rows):
        lines.append(f"役割不明 {total - len(rows)}回（結果・token・費用不明）")
    return "\n".join(lines)
