"""Read the label + JSON records printed by opencode models opencode --verbose."""

import json
import re
from decimal import Decimal, InvalidOperation


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate catalog field")
    return data


def _invalid_number(_):
    raise ValueError("invalid catalog number")


def _zero(value):
    return type(value) in (int, Decimal) and value == 0


def _free(cost):
    if not isinstance(cost, dict) or not all(_zero(cost.get(k)) for k in ("input", "output")):
        return False
    if "cache" in cost:
        cache = cost["cache"]
        if not isinstance(cache, dict) or not all(_zero(cache.get(k)) for k in ("read", "write")):
            return False
        if not all(_zero(v) for v in cache.values()):
            return False
    return all(_zero(v) for k, v in cost.items() if k != "cache")


def available(text: str) -> tuple[str, ...]:
    """Return eligible IDs in catalog order. Reject malformed or ambiguous records."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty catalog")
    decoder = json.JSONDecoder(
        object_pairs_hook=_unique, parse_float=Decimal, parse_constant=_invalid_number
    )
    seen = set()
    result = []
    pos = 0
    for match in re.finditer(r"(?m)^opencode/([A-Za-z0-9][A-Za-z0-9._:+-]*)\r?\n", text):
        if match.start() < pos:
            raise ValueError("overlapping catalog records")
        if text[pos : match.start()].strip():
            raise ValueError("unexpected catalog content")
        name = match[1]
        if name in seen:
            raise ValueError("duplicate model")
        seen.add(name)
        try:
            model, pos = decoder.raw_decode(text, match.end())
        except (InvalidOperation, RecursionError, json.JSONDecodeError):
            raise ValueError("invalid catalog JSON") from None
        if (
            not isinstance(model, dict)
            or model.get("providerID") != "opencode"
            or model.get("id") != name
        ):
            raise ValueError("invalid model identity")
        if model.get("status") in ("active", "beta") and _free(model.get("cost")):
            result.append(f"opencode/{name}")
    if not seen or text[pos:].strip():
        raise ValueError("unexpected catalog content")
    return tuple(result)
