"""Owner-only Ghost console. A passive catalog must not start or install agents."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from ghostco.native_console import _address, _catalog, _serve


def test_empty_and_saved_agent_catalog_never_installs_or_discovers(tmp_path):
    original = Mock(side_effect=AssertionError("unexpected request"))
    app = SimpleNamespace(
        providers=SimpleNamespace(is_agent=lambda name: name.startswith("acp:")),
        offered=original,
    )
    models = SimpleNamespace(
        _read=Mock(
            return_value=[
                {
                    "provider": "acp:alpha",
                    "model": "a",
                    "enabled": True,
                    "name": "One",
                    "token": "private",
                },
                {"provider": "acp:beta", "model": "b", "enabled": True},
                {"provider": "acp:alpha", "model": "c", "enabled": False},
                {"provider": "acp:alpha", "model": "d", "efforts": ["low"]},
            ]
        )
    )
    result = _catalog(app, models)
    assert result(tmp_path, "acp:alpha")["models"] == []
    assert not list(tmp_path.iterdir())
    models._read.assert_not_called()
    (tmp_path / "models.json").write_text("[]")
    choices = result(tmp_path, "acp:alpha", "d", refresh=True)
    assert choices == {
        "models": [{"id": "a", "name": "One"}, {"id": "d", "name": "d", "efforts": ["low"]}],
        "current": None,
        "efforts": ["low"],
    }
    assert "private" not in json.dumps(choices)
    original.assert_not_called()
    original.side_effect = None
    result(tmp_path, "ollama", "model", key="example")
    assert original.call_count == 1


@pytest.mark.parametrize(
    "url",
    [
        "https://host.invalid",
        "http://127.0.0.1:80/path",
        "http://127.0.0.1:70000",
        "http://127.0.0.1:80?unexpected",
        "http://127.0.0.1:0",
        "http://127.0.0.1:80@elsewhere.invalid",
    ],
)
def test_refuse_foreign_or_malformed_host_before_connect(tmp_path, url):
    path = tmp_path / "host.json"
    path.write_text(json.dumps({"url": url, "pid": 1, "token": "hidden"}))
    with pytest.raises(ValueError):
        _address(path)


@pytest.mark.parametrize("field", ["busy", "current", "queues", "approvals", "_queued"])
def test_idle_counts_real_work_and_unresolved_decisions_only(field):
    import threading

    from ghostco.native_console import _has_work

    item = SimpleNamespace(
        alive=True,
        busy=set(),
        current={},
        queues={"idle": []},
        _queued={},
        approvals=SimpleNamespace(pending=list),
        _ready=threading.Condition(),
    )
    service = SimpleNamespace(active=lambda: [item])
    assert not _has_work(service)
    if field == "approvals":
        item.approvals.pending = lambda: ["pending"]
    else:
        setattr(item, field, {"one": [object()]})
    assert _has_work(service)
    item.alive = False
    assert not _has_work(service)


def test_no_duplicate_host(tmp_path):
    path = tmp_path / "host.json"
    assert _address(path) is None
    path.write_text(json.dumps({"url": "http://127.0.0.1:11233", "pid": 12, "token": "local"}))
    assert _address(path)["pid"] == 12
    serve = Mock()
    with pytest.raises(ValueError):
        _serve(serve, object(), 1800)
    serve.assert_not_called()
    assert _serve(serve, None, 7200) is serve.return_value
    serve.assert_called_once_with(port=0, idle=7200)


def test_console_status_is_read_only_without_runtime(tmp_path, monkeypatch):
    from ghostco.native import main

    loc = tmp_path / "new"
    monkeypatch.setenv("GHOSTCO_HOME", str(loc))
    assert main(["console", "status"]) == 1
    assert not loc.exists()


def test_stopped_console_status_does_not_create_state(tmp_path, monkeypatch, capsys):
    from ghostco import native

    operator = tmp_path / "native" / "operator"
    operator.mkdir(mode=0o700, parents=True)
    monkeypatch.setenv("GHOSTCO_HOME", str(tmp_path))
    monkeypatch.setattr(native, "checked", lambda root: root)
    monkeypatch.setattr(native.subprocess, "run", Mock(side_effect=AssertionError("launch")))
    assert native.main(["console", "status"]) == 0
    assert capsys.readouterr().out == "stopped\n"
    assert not list(operator.iterdir())
