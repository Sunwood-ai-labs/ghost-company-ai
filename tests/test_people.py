import re

import pytest

from ghostco.people import handle, remember

ACTORS = {"research": "bot1", "dev": "bot2", "qa": "bot3"}
SCOPE = ("site", "owner", "room")


def send(home, text, actors=ACTORS, scope=SCOPE):
    return handle(home, *scope, text, actors)


def add(home):
    assert "shiori" in send(home, "!identity bind research shiori")
    result = send(home, "!memory add research post-42 日本語で short")
    return re.search(r"[0-9a-f]{32}", result)[0]


def read(home, key):
    return remember(home, *SCOPE, "research", "bot1", key)


def permit(home, key):
    detail = send(home, f"!memory show research {key}")
    assert "post-42" in detail and "日本語で short" in detail
    send(home, f"!memory allow research {key}")
    assert read(home, key) == "日本語で short"


def test_consent(tmp_path):
    key = add(tmp_path)
    assert not read(tmp_path, key)
    send(tmp_path, f"!memory allow research {key}")
    assert not read(tmp_path, key)
    permit(tmp_path, key)
    assert key in send(tmp_path, "!memory list research")
    send(tmp_path, f"!memory revoke research {key}")
    assert not read(tmp_path, key)
    permit(tmp_path, key)
    send(tmp_path, f"!memory delete research {key}")
    assert not read(tmp_path, key)
    assert "日本語" not in send(tmp_path, f"!memory show research {key}")


@pytest.mark.parametrize(
    "scope", [("other", "owner", "room"), ("site", "x", "room"), ("site", "owner", "other")]
)
def test_scope(tmp_path, scope):
    key = add(tmp_path)
    permit(tmp_path, key)
    send(tmp_path, "!identity bind research shiori", scope=scope)
    assert not remember(tmp_path, *scope, "research", "bot1", key)
    assert "日本語" not in send(tmp_path, f"!memory show research {key}", scope=scope)
    send(tmp_path, f"!memory delete research {key}", scope=scope)
    assert read(tmp_path, key)


@pytest.mark.parametrize("op", ["migrate", "rename", "copy", "unbind"])
def test_replace(tmp_path, op):
    key = add(tmp_path)
    permit(tmp_path, key)
    send(tmp_path, f"!identity {op} research" + ("" if op == "unbind" else " new"))
    if op != "unbind":
        assert "人格 new" in send(tmp_path, "!identity show")
    assert not read(tmp_path, key)
    send(tmp_path, "!identity unbind research")
    send(tmp_path, "!identity bind research shiori")
    assert key not in send(tmp_path, "!memory list research")


def test_actor_change(tmp_path):
    key = add(tmp_path)
    permit(tmp_path, key)
    assert not remember(tmp_path, *SCOPE, "dev", "bot2", key)
    assert not remember(tmp_path, *SCOPE, "research", "bot2", key)
    changed = dict(ACTORS, research="newbot")
    assert "変更" in send(tmp_path, "!identity show", changed)
    assert not read(tmp_path, key)
    assert not remember(tmp_path, *SCOPE, "research", "newbot", key)
    send(tmp_path, "!identity migrate research shiori", changed)
    assert key not in send(tmp_path, "!memory list research", changed)


def test_invalid(tmp_path):
    for name in ("../key", "CON", "x;drop", "--identity"):
        assert name not in send(tmp_path, f"!identity bind dev {name}")
    assert "bot2" not in send(tmp_path, "!identity show")
    key = add(tmp_path)
    send(tmp_path, "!identity bind dev SHIORI")
    assert "bot2" not in send(tmp_path, "!identity show")
    assert "日本語" not in send(tmp_path, f"!memory show dev {key}")
    assert "日本語" not in send(tmp_path, f"!memory show research {key}", {})
    assert "日本語" not in send(tmp_path, f"!memory show research {key}", dict(ACTORS, dev="bot1"))
    assert not re.search(r"[0-9a-f]{32}", send(tmp_path, "!memory add research body"))


def test_individual_permission_and_failed_migration(tmp_path):
    first = add(tmp_path)
    permit(tmp_path, first)
    second = re.search(r"[0-9a-f]{32}", send(tmp_path, "!memory add research memo don't reuse"))[0]
    assert not read(tmp_path, second)
    send(tmp_path, "!identity bind qa mio")
    assert "登録済み" in send(tmp_path, "!identity migrate research mio")
    assert read(tmp_path, first)
    assert "日本語" not in send(tmp_path, f"!memory show qa {first}")
    send(tmp_path, f"!memory delete qa {first}")
    assert read(tmp_path, first)
    send(tmp_path, f"!memory revoke research {first}")
    send(tmp_path, f"!memory allow research {first}")
    assert not read(tmp_path, first)


def test_missing_authority(tmp_path):
    assert not remember(tmp_path, *SCOPE, "research", "bot1", "x")
    for actors in ({}, dict(ACTORS, qa="owner"), dict(ACTORS, dev="bot1")):
        assert "確認できません" in send(tmp_path, "!identity bind qa mio", actors)
    assert "未登録" in send(tmp_path, "!identity show")
    assert "確認できません" in send(tmp_path, "!identity bind dev test", scope=("site", "", "room"))


def test_db_failure(tmp_path):
    (tmp_path / "data").mkdir()
    path = tmp_path / "data/people.sqlite3"
    path.write_bytes(b"invalid database" * 10)
    assert not read(tmp_path, "a" * 32)
    assert "保存先" in send(tmp_path, "!identity show")
