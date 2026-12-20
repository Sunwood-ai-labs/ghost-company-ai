"""Validated display names and kana aliases for the four office roles."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

_LABELS = {"Coordinator": "受付", "Research": "調査", "Dev": "開発", "QA": "QA"}
_INVALID = "名前の設定が不正です"
_KANA = re.compile(r"[ぁ-ゖァ-ヶ](?:ー?[ぁ-ゖァ-ヶ])+")
_HIRAGANA = str.maketrans({i: i - 0x60 for i in range(ord("ァ"), ord("ヶ") + 1)})
_KATAKANA = str.maketrans({v: k for k, v in _HIRAGANA.items()})


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError(_INVALID)
    return result


@dataclass(frozen=True, slots=True)
class Names:
    Coordinator: str = "リン"
    Research: str = "シオリ"
    Dev: str = "タクミ"
    QA: str = "ミオ"

    def __post_init__(self) -> None:
        seen = {"みんな"}
        for value in self.mapping.values():
            if not isinstance(value, str) or len(value) > 10 or not _KANA.fullmatch(value):
                raise ValueError(_INVALID)
            key = value.translate(_HIRAGANA)
            if key in seen:
                raise ValueError(_INVALID)
            seen.add(key)

    @classmethod
    def load(cls, path: Path) -> "Names":
        try:
            with path.open("rb") as stream:
                raw = stream.read(4097)
            if len(raw) > 4096:
                raise ValueError(_INVALID)
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        except (OSError, ValueError, RecursionError):
            raise ValueError(_INVALID) from None
        if not isinstance(data, dict) or data.keys() != _LABELS.keys():
            raise ValueError(_INVALID)
        return cls(**data)

    def name(self, role: str) -> str:
        if role not in _LABELS:
            raise ValueError("役割が不正です")
        return getattr(self, role)

    def label(self, role: str) -> str:
        return f"{self.name(role)}（{_LABELS[role]}）"

    @property
    def mapping(self) -> dict[str, str]:
        return {role: self.name(role) for role in _LABELS}

    @property
    def aliases(self) -> dict[str, str]:
        result = {}
        for role, value in self.mapping.items():
            target = "team" if role == "Coordinator" else role.lower()
            result[value] = target
            result[value.translate(_HIRAGANA)] = target
            result[value.translate(_KATAKANA)] = target
        return result

    def members(self, handles: dict[str, str] | None = None, *, single: bool = False) -> str:
        rows = ["担当メンバー"]
        for role in _LABELS:
            if single and role not in {"Coordinator", "Dev"}:
                continue
            alias = next(
                (name for name, target in (handles or {}).items() if target == role.lower()), None
            )
            rows.append(self.label(role) + (f"　＠{alias}" if alias else ""))
        if single:
            rows.append("本人 DM で依頼してください。調査と独立 QA には3人構成が必要です。")
        else:
            rows.append("名前を先頭に付けて指名できます。修正は調査・開発・QA の順に進みます。")
        return "\n".join(rows)

    def stage(self, role: str) -> str:
        action = {
            "Research": "登録資料を調べています。",
            "Dev": "修正案を作っています。",
            "QA": "読み取り専用で検査します。",
        }[role]
        return f"**{self.label(role)}**　{action}"

    def approval(self, role: str) -> str:
        return f"**{self.name(role)}の承認待ち**　依頼主と{self.Coordinator}のDMで確認"


DEFAULT_NAMES = Names()


def reading(name: str) -> str:
    return name.translate(_HIRAGANA)
