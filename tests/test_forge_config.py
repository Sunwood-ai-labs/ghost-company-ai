import json
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from ghostco.forge_config import Repository, add, load, remove

LOCAL = Repository(
    "hinata", "gitea", "http://127.0.0.1:18679", "komorebi/hinata", "GHOSTCO_FORGE_HINATA"
)
PUBLIC = Repository("main", "github", "https://github.com", "Owner/project_2.0")


def test_round_trip(tmp_path, monkeypatch):
    monkeypatch.setenv(LOCAL.token_env, "secret")
    assert load(tmp_path) == {}
    add(tmp_path, LOCAL)
    add(tmp_path, PUBLIC)
    assert load(tmp_path) == {"hinata": LOCAL, "main": PUBLIC}
    remove(tmp_path, "main")
    assert json.loads((tmp_path / "repositories.json").read_text()) == {
        "version": 1,
        "repositories": {
            "hinata": {
                "provider": "gitea",
                "base_url": LOCAL.base_url,
                "repo": LOCAL.repo,
                "token_env": LOCAL.token_env,
            }
        },
    }
    with pytest.raises(ValueError):
        add(tmp_path, LOCAL)
    with pytest.raises(ValueError):
        remove(tmp_path, "main")
    assert load(tmp_path) == {"hinata": LOCAL}


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:80",
        "http://127.0.0.1",
        "http://127.0.0.1:0",
        "http://127.0.0.1:080",
        "https://localhost",
        "https://host.localhost",
        "https://127.1",
        "https://0177.0.0.1",
        "https://0x7f000001",
        "https://2130706433",
        "https://1.2.3.256",
        "https://[::1]",
        "https://git.test:65536",
        "https://git.test/",
        "https://git.test?",
        "https://git.test#",
        "https://git.test\\@evil",
        "https://secret@git.test",
        "https://git.test%2f",
        "https://git.test\n",
        "https://git..test",
        "https://git.test.",
        "https://git.test/..",
    ],
)
def test_invalid_origin(url):
    with pytest.raises(ValueError):
        replace(LOCAL, base_url=url)


@pytest.mark.parametrize("url", ["https://git.example.com:3000", "https://192.168.1.2"])
def test_https(url):
    assert replace(LOCAL, base_url=url).base_url == url


@pytest.mark.parametrize(
    "change",
    [
        {"alias": "0abc"},
        {"alias": "A"},
        {"alias": "x" * 25},
        {"provider": "unknown"},
        {"base_url": "https://github.com.evil"},
        {"repo": "a/.."},
        {"repo": "./a"},
        {"repo": "a/b/c"},
        {"repo": "a/" + "b" * 101},
        {"repo": "a/%20"},
        {"repo": "a/猫"},
        {"token_env": "TOKEN"},
        {"token_env": "GHOSTCO_FORGE_"},
        {"token_env": None},
    ],
)
def test_invalid_fields(change):
    with pytest.raises(ValueError):
        replace(PUBLIC, **change)


@pytest.mark.parametrize(
    "raw",
    [
        b"secret",
        b"\xff",
        b"[]",
        b'{"version":true,"repositories":{}}',
        b'{"version":1,"repositories":{},"secret":0}',
        b'{"version":1,"repositories":[]}',
        b'{"version":1,"repositories":{},"repositories":{}}',
        b'{"version":1,"repositories":{"abc":{"provider":"github","repo":"a/b","base_url":"https://github.com","token":"secret"}}}',
    ],
)
def test_invalid_registry(tmp_path, raw):
    path = tmp_path / "repositories.json"
    path.write_bytes(raw)
    with pytest.raises(ValueError) as exc:
        add(tmp_path, PUBLIC)
    assert "secret" not in str(exc.value)
    assert path.read_bytes() == raw


def test_link(tmp_path):
    path = tmp_path / "repositories.json"
    try:
        path.symlink_to(tmp_path / "missing")
    except OSError:
        pytest.skip("symlink unavailable")
    with pytest.raises(ValueError):
        add(tmp_path, LOCAL)


def test_concurrent_and_limit(tmp_path):
    def insert(i):
        add(tmp_path, replace(PUBLIC, alias=f"a{i}"))

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(insert, range(8)))
    with pytest.raises(ValueError):
        insert(8)
    assert set(load(tmp_path)) == {f"a{i}" for i in range(8)}


def test_failed_replace(tmp_path, monkeypatch):
    add(tmp_path, LOCAL)

    def fail(*args):
        raise OSError("secret")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError) as exc:
        add(tmp_path, PUBLIC)
    assert "secret" not in str(exc.value)
    assert load(tmp_path) == {"hinata": LOCAL}
