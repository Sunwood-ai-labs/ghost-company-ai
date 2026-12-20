import json
from dataclasses import FrozenInstanceError

import pytest

from ghostco.names import Names

DEFAULTS = {"Coordinator": "リン", "Research": "シオリ", "Dev": "タクミ", "QA": "ミオ"}


def test_defaults():
    names = Names()
    assert names.mapping == DEFAULTS
    assert [names.label(role) for role in DEFAULTS] == [
        "リン（受付）",
        "シオリ（調査）",
        "タクミ（開発）",
        "ミオ（QA）",
    ]
    assert names.aliases == {
        "リン": "team",
        "りん": "team",
        "シオリ": "research",
        "しおり": "research",
        "タクミ": "dev",
        "たくみ": "dev",
        "ミオ": "qa",
        "みお": "qa",
    }


def test_custom(tmp_path):
    data = {
        "Coordinator": "ゆき",
        "Research": "ルーカ",
        "Dev": "はる",
        "QA": "アイウエオカキクケコ",
    }
    path = tmp_path / "names.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    names = Names.load(path)
    assert json.loads(json.dumps(names.mapping)) == data
    assert names.name("Coordinator") == "ゆき"
    assert names.label("Dev") == "はる（開発）"
    assert names.aliases["ユキ"] == "team"
    assert names.aliases["るーか"] == "research"
    assert names.aliases["ハル"] == "dev"
    assert names.aliases["あいうえおかきくけこ"] == "qa"
    assert "リン" not in names.aliases


def test_immutable():
    names = Names()
    names.mapping.clear()
    names.aliases.clear()
    assert names.mapping == DEFAULTS
    assert names.aliases["りん"] == "team"
    with pytest.raises(FrozenInstanceError):
        names.Dev = "はる"
    with pytest.raises(ValueError, match="^役割が不正です$"):
        names.label("secret")


@pytest.mark.parametrize(
    "value",
    [
        None,
        12,
        True,
        [],
        {},
        "",
        "ア",
        "アイウエオカキクケコサ",
        "ーア",
        "アー",
        "アーーイ",
        "ーー",
        "ｱｲ",
        "アイ\n",
        "ア\u200bイ",
        "ア イ",
        "ア・イ",
        "太郎",
        "@secret",
        "<ア>",
        "みんな",
        "ミンナ",
        "みンな",
        "しおり",
        "シオリ",
        "リん",
    ],
)
def test_invalid_name(tmp_path, value):
    path = tmp_path / "names.json"
    path.write_text(json.dumps(DEFAULTS | {"QA": value}), encoding="utf-8")
    with pytest.raises(ValueError, match="^名前の設定が不正です$"):
        Names.load(path)


@pytest.mark.parametrize(
    "raw",
    [
        b"[]",
        b"null",
        b'{"secret":',
        b"{}",
        b"\xff",
        json.dumps(DEFAULTS).encode("utf-16"),
        json.dumps(DEFAULTS | {"secret": "ゆき"}).encode(),
        json.dumps(DEFAULTS).replace('"QA"', '"qa"').encode(),
        json.dumps(DEFAULTS).replace('"QA"', '"QA":"secret","QA"').encode(),
    ],
)
def test_invalid_document(tmp_path, raw):
    path = tmp_path / "names.json"
    path.write_bytes(raw)
    with pytest.raises(ValueError, match="^名前の設定が不正です$"):
        Names.load(path)


def test_mention_requires_the_start_and_a_separate_name():
    from ghostco.office import command

    aliases = Names().aliases
    for name, result in (
        ("リン", "team"),
        ("しおり", "research"),
        ("しオリ", "research"),
        ("シオリ", "research"),
        ("たくみ", "team"),
        ("みお", "qa"),
    ):
        assert command(f"@{name}、お願い", "desk", aliases) == (result, "お願い")
    for text in (
        "別の話 @シオリ 調査",
        "@しおりさん 調査",
        "@シオリ @unknown 調査",
        "@リン !approve 12345678",
        "@みお!stop",
    ):
        assert command(text, "desk", aliases) is None
    assert command("@しおり @みお お願い", "desk", aliases) == ("help", "")
    assert command("@みんな 依頼", "desk", aliases) == ("team", "依頼")


def test_cli_prints_defaults_and_loads_a_custom_file(monkeypatch, capsys, tmp_path):
    import sys

    from ghostco import cli

    monkeypatch.setattr(sys, "argv", ["ghostco", "names"])
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out) == DEFAULTS
    names = tmp_path / "names.json"
    names.write_text(json.dumps(DEFAULTS | {"QA": "ネネ"}))
    monkeypatch.setattr(sys, "argv", ["ghostco", "names", "--names", str(names)])
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out)["QA"] == "ネネ"
