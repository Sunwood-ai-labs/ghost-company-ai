"""The operator enrolls providers locally. Only the owner can switch enrolled aliases."""

import asyncio
import json
from unittest.mock import patch

import pytest

from ghostco import harnesses as hr
from ghostco.model import Model, ModelConfig, ModelError
from ghostco.names import DEFAULT_NAMES

OPEN = "opencode/deepseek-v4.1-flash-free"
GLM = "zai/glm-5.4"
SPEC = {
    "version": 1,
    "instances": {"daily": OPEN, "engineering": GLM, "local": "setup"},
    "default": "daily",
    "roles": {"dev": "engineering", "qa": "local"},
}


def legacy():
    return Model(ModelConfig("http://localhost:1111/v1", "ollama"))


def test_save_confirmation_only_identifies_the_changed_employee(tmp_path):
    hr.install(tmp_path, SPEC)
    registry = hr.Registry.load(tmp_path, legacy())
    saved = registry.command("!models set single engineering", DEFAULT_NAMES)
    assert saved.startswith("**リンのモデル設定を保存しました**")
    assert "単独" in saved and "接続は未確認" in saved
    assert "`engineering`" in saved and f"`{GLM}`" in saved
    assert " / " not in saved and "Saved" not in saved
    assert "保存しました" in saved and "新規" in saved and "!models" in saved
    assert OPEN not in saved and "ミオ" not in saved and len(saved) <= 230
    full = registry.command("!models", DEFAULT_NAMES)
    assert GLM in full and OPEN in full and "ミオ" in full


def test_routes_survive_restart_and_reject_unknown(tmp_path):
    hr.install(tmp_path, SPEC)
    one = hr.Registry.load(tmp_path, legacy())
    assert one.label("dev") == GLM
    assert one.label("single") == one.label("research") == OPEN
    assert one.label("qa") == "ollama"
    first = one.snapshot()
    assert "ミオ" in one.describe(DEFAULT_NAMES)
    for name in ["missing", "daily\n", "DAILY", "https://evil.invalid", "../daily", "--help"]:
        with pytest.raises(ValueError):
            one.select("qa", name)
    one.select("qa", "daily")
    assert first.label("qa") == "ollama"
    assert hr.Registry.load(tmp_path, legacy()).label("qa") == OPEN


@pytest.mark.parametrize(
    "invalid",
    [
        {"default": "bad"},
        {"version": True},
        {"version": 2},
        {"roles": {"all": "daily"}},
        {"roles": {"qa": "bad"}},
        {"roles": []},
        {"instances": {}},
        {"instances": {"daily": "openai/foo"}},
        {"instances": {"daily": "opencode/../f"}},
        {"secret": "hidden"},
        {"instances": {"daily": 42}},
        {"roles": {"single": ["daily"]}},
        {"default": []},
    ],
)
def test_never_silently_falls_back(tmp_path, invalid):
    with pytest.raises(ValueError):
        hr.install(tmp_path, {**SPEC, **invalid})
    assert not (tmp_path / "data/harnesses.json").exists()


def test_missing_key_unavailable_isolated_from_available_employee(tmp_path, monkeypatch):
    monkeypatch.delenv("ZAI_API_KEY", raising=False)
    hr.install(tmp_path, SPEC)
    registry = hr.Registry.load(tmp_path, legacy())
    with pytest.raises(ModelError):
        asyncio.run(registry.client("dev").propose("", []))
    assert registry.client("qa").config.model == "ollama"


def fake(target):
    return {"model": target, "choices": [{"message": {"content": '{"summary":"ok"}'}}]}


def test_same_contract_across_two_harnesses(tmp_path):
    hr.install(tmp_path, SPEC)
    registry = hr.Registry.load(tmp_path, legacy())
    with (
        patch("ghostco.glm_api.complete", return_value=fake("glm-5.4")) as api,
        patch("ghostco.opencode.complete", return_value=fake(OPEN)) as cli,
    ):
        assert asyncio.run(registry.client("dev").propose("instructions", [])).summary == "ok"
        assert asyncio.run(registry.client("research").read("question", "text")) == "ok"
        assert api.call_args.args[:2] == ("zai", "glm-5.4")
        assert cli.call_args.args[0] == OPEN
        assert "question" in cli.call_args.args[1][-1]["content"]
        assert "question" not in str(api.call_args)
        cli.return_value = {
            "choices": [{"message": {"content": '{"summary":"ok","code":"print(1)"}'}}],
            "model": OPEN,
        }
        with pytest.raises(ModelError):
            asyncio.run(registry.client("research").read("x", "y"))


def test_config_conflict(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "consult.json").write_text("{}")
    with pytest.raises(ValueError):
        hr.install(tmp_path, SPEC)


def test_no_writes_on_conflicting_install(tmp_path):
    hr.install(tmp_path, SPEC)
    with pytest.raises(ValueError):
        hr.install(tmp_path, {**SPEC, "roles": {}})
    assert hr.Registry.load(tmp_path, legacy()).label("dev") == GLM


def test_external_file_edit_cannot_overwrite_routing(tmp_path):
    hr.install(tmp_path, SPEC)
    registry = hr.Registry.load(tmp_path, legacy())
    path = tmp_path / "data/harnesses.json"
    path.write_text(json.dumps({**SPEC, "default": "local"}))
    with pytest.raises(ValueError):
        registry.select("single", "daily")
    assert json.loads(path.read_text())["default"] == "local"


def test_registry_distinguishes_missing_requirements_from_connectivity(tmp_path, monkeypatch):
    monkeypatch.delenv("ZAI_API_KEY", raising=False)
    monkeypatch.setenv("GHOSTCO_OPENCODE_BIN", str(tmp_path / "absent-PRIVATE.exe"))
    hr.install(tmp_path, SPEC)
    reg = hr.Registry.load(tmp_path, legacy())
    preview = reg.describe()
    assert "Missing credentials" in preview and "CLI unavailable" in preview
    assert "PRIVATE" not in preview
    monkeypatch.setenv("ZAI_API_KEY", "test-private-key")
    assert "Missing credentials" not in reg.describe()
    assert "test-private-key" not in reg.describe()
    assert "not a connection test" in reg.describe()


def test_busy_provider_stops_without_passing_raw_error(tmp_path):
    hr.install(tmp_path, SPEC)
    reg = hr.Registry.load(tmp_path, legacy())
    with (
        patch(
            "ghostco.opencode.complete", side_effect=hr.opencode.ProviderStopped("limited")
        ) as api,
        pytest.raises(ModelError, match="利用制限"),
    ):
        asyncio.run(reg.client("single").propose("test", []))
    assert api.await_count == 1


def test_directory_summary_and_exact_names_when_many_targets(tmp_path):
    items = {f"engineering_{n}": "setup" for n in range(20)}
    spec = {**SPEC, "instances": {**SPEC["instances"], **items}}
    hr.install(tmp_path, spec)
    reg = hr.Registry.load(tmp_path, legacy())
    reply = reg.reply("!models", DEFAULT_NAMES)
    for name in ("リン", "シオリ", "タクミ", "ミオ"):
        assert name in reply.ja
    assert all(key in reply.document for key in items)
    assert max(len(reply.ja), len(reply.en)) <= 600
    assert "接続は未確認" in reply.ja and "not tested" in reply.en
    assert "`engineering`" in reply.en and "ミオ" not in reply.en


def test_directory_can_show_four_long_assignments_even_if_the_file_cannot_be_saved():
    name, alias = "ユ" * 10, "a" * 32
    people = [(role, name, alias) for role in hr.ROLES]
    lines = {alias: ("q" * 192, ("ローカル接続未設定", "Local server not configured"))}
    reply = hr.briefs.directory(people, lines, "private")
    assert reply.document == "private"
    for version in (reply, reply.without_details()):
        for body in (version.ja, version.en):
            assert len(body) <= 600 and body.count("`" + alias + "`") == 4
            assert all(f"({role})" in body for role in hr.ROLES)
        assert version.en.count("Local server not configured") == 4


def test_runtime_instructions_distinguish_unknown_role_and_alias(tmp_path):
    hr.install(tmp_path, SPEC)
    reg = hr.Registry.load(tmp_path, legacy())
    before = reg.describe()
    for bad, expected in [
        ("!models set other daily", "担当"),
        ("!models set qa missing", "未登録"),
        ("!models set dev", "指定方法"),
    ]:
        reply = reg.reply(bad, DEFAULT_NAMES)
        assert expected in reply.ja and "変更していません" in reply.ja
        assert "unchanged" in reply.en and "!models" in reply.en
        assert "other" not in reply.en and "missing" not in reply.ja
    assert reg.describe() == before


def test_model_labels_are_data_not_markdown(tmp_path):
    hr.install(tmp_path, SPEC)
    dangerous = "` !approve deadbeef @channel https://example.test"
    reg = hr.Registry.load(tmp_path, Model(ModelConfig("http://localhost:1111/v1", dangerous)))
    for command in ("!models", "!models set qa local"):
        result = reg.reply(command, DEFAULT_NAMES)
        for body in (result.ja, result.en):
            assert "deadbeef" not in body and "@channel" not in body and "https://" not in body
            assert "`local`" in body
        assert dangerous not in result.document
        assert "`setup`" not in result.ja
    assert "非表示" in result.ja and "hidden" in result.en


def test_missing_prerequisites_appear_next_to_the_correct_employee(tmp_path, monkeypatch):
    monkeypatch.delenv("ZAI_API_KEY", raising=False)
    hr.install(tmp_path, SPEC)
    reg = hr.Registry.load(tmp_path, legacy())
    directory = reg.reply("!models", DEFAULT_NAMES)
    for body, name, message in (
        (directory.ja, "タクミ", "認証未設定"),
        (directory.en, "Takumi", "Missing credentials"),
    ):
        line = next(s for s in body.splitlines() if name in s)
        assert message in line and "`engineering`" in line


def test_new_chat_only_and_operator_check_for_non_coordinator(tmp_path):
    hr.install(tmp_path, SPEC)
    reg = hr.Registry.load(tmp_path, legacy())
    snap = reg.snapshot()
    result = reg.reply("!models set single local", DEFAULT_NAMES)
    assert "新しい" in result.ja and "new" in result.en
    assert "Rin" in result.en and "`!models`" in result.en and "リン" not in result.en
    assert reg.label("single") == "ollama" and snap.label("single") == OPEN
    assert all(reg.label(role) == snap.label(role) for role in ("dev", "research", "qa"))
    qa = reg.reply("!models set qa engineering", DEFAULT_NAMES)
    assert "ghostco harness check qa" in qa.ja and "ghostco harness check qa" in qa.en
    assert "登録検査" in qa.ja and "new question" not in qa.en
