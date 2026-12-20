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
    assert "リン (single)  engineering  " + GLM in saved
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
