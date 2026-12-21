import hashlib
import json
from dataclasses import FrozenInstanceError

import pytest

from ghostco.browser import sources

START = "https://docs.python.org/ja/3/"
PAGE = START + "tutorial/index.html"
ENTRY = {"start": START}


@pytest.fixture
def config(tmp_path):
    path = tmp_path / "browser" / "sources.json"
    path.parent.mkdir()
    return path


def write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def reject(path, alias="python"):
    with pytest.raises(ValueError) as error:
        sources.load(path.parent.parent, alias)
    assert str(error.value) == "Invalid browser source."


def test_load_and_replace(config, tmp_path):
    write(config, {"python": {"start": START, "links": [PAGE, START + "faq/"]}})
    source = sources.load(tmp_path, "python")
    assert source == sources.Source(
        "python", START, (PAGE, START + "faq/"), hashlib.sha256(config.read_bytes()).hexdigest()
    )
    with pytest.raises(FrozenInstanceError):
        source.alias = "other"
    replacement = config.with_suffix(".new")
    write(replacement, {"python": ENTRY})
    replacement.replace(config)
    updated = sources.load(tmp_path, "python")
    assert updated.links == ()
    assert source.revision != updated.revision
    config.write_bytes(config.read_bytes() + b"\n")
    assert sources.load(tmp_path, "python").revision != updated.revision


def test_missing_unknown_and_size(config, tmp_path):
    reject(config)
    write(config, {"python": ENTRY})
    reject(config, "unknown")
    reject(config, [])
    config.write_bytes(config.read_bytes().ljust(32768))
    assert sources.load(tmp_path, "python").start == START
    config.write_bytes(config.read_bytes() + b" ")
    reject(config)


@pytest.mark.parametrize(
    "raw",
    [
        b"\xff",
        b"{",
        b"[]",
        b"null",
        b"[" * 2000 + b"]" * 2000,
        b'{"python":null,"python":{"start":"https://docs.python.org/"}}',
        b'{"python":{"start":null,"st\\u0061rt":"https://docs.python.org/"}}',
    ],
)
def test_bad_bytes(config, raw):
    config.write_bytes(raw)
    reject(config)


@pytest.mark.parametrize(
    "alias",
    [
        "work",
        "public",
        "personal",
        "all",
        "here",
        "channel",
        "A",
        "a\n",
        "1a",
        "a_b",
        "a" * 25,
        "",
    ],
)
def test_invalid_second_alias(config, alias):
    write(config, {"python": ENTRY, alias: ENTRY})
    reject(config)


@pytest.mark.parametrize(
    "entry",
    [
        None,
        {},
        [],
        {"start": 1},
        {"start": START, "session": False},
        {"start": START, "links": None},
        {"start": START, "links": PAGE},
        {"start": START, "links": [{}]},
        {"start": START, "links": [PAGE, PAGE]},
        {"start": START, "links": ["https://www.python.org/"]},
    ],
)
def test_invalid_second_entry(config, entry):
    write(config, {"python": ENTRY, "other": entry})
    reject(config)


def test_counts(config, tmp_path):
    alias = "a-" + "1" * 22
    pages = [START + str(i) for i in range(12)]
    data = {f"p{i}": ENTRY for i in range(19)}
    data[alias] = {"start": START, "links": pages}
    write(config, data)
    assert sources.load(tmp_path, alias).links == tuple(pages)
    write(config, {**data, "extra": ENTRY})
    reject(config, alias)
    pages.append(PAGE)
    write(config, data)
    reject(config, alias)


@pytest.mark.parametrize(
    "url",
    [
        "http://docs.python.org/",
        "https://docs.python.org",
        "HTTPS://docs.python.org/",
        "https://Docs.python.org/",
        "https://docs.python.org./",
        "https://a..org/",
        "https://-a.org/",
        "https://a-.org/",
        "https://a_b.org/",
        "https://a.x/",
        "https://localhost/",
        "https://dev.localhost/",
        "https://a.internal/",
        "https://a.local/",
        "https://a.home.arpa/",
        "https://a.test/",
        "https://a.example.org/",
        "https://example.com/",
        "https://a.invalid/",
        "https://127.0.0.1/",
        "https://[::1]/",
        "https://0x7f.0x1/",
        "https://user:pass@docs.python.org/",
        "https://docs.python.org:443/",
        "https://docs.python.org:8080/",
        "https://xn--bcher-kva.de/",
        "https://" + "a" * 64 + ".org/",
        *[
            START + suffix
            for suffix in (
                "?",
                "?secret=x",
                "#",
                "#frag",
                ".",
                "../x",
                "x/./",
                "/x",
                "%2e%2e/",
                "%252f",
                "%2F",
                "%zz",
                "a b",
                "a\\b",
                "a\n",
                "\x00",
                "\u3042",
            )
        ],
    ],
)
def test_unsafe_pages_in_both_positions(config, url):
    write(config, {"python": {"start": url}})
    reject(config)
    write(config, {"python": {"start": START, "links": [url]}})
    reject(config)


@pytest.mark.parametrize("directory", [False, True])
def test_symlink(config, directory):
    write(config, {"python": ENTRY})
    path = config.parent if directory else config
    target = path.with_name("target")
    path.rename(target)
    try:
        path.symlink_to(target, target_is_directory=directory)
    except OSError as exc:
        pytest.skip(str(exc))
    reject(config)


def test_windows_junction(config):
    winapi = pytest.importorskip("_winapi")
    write(config, {"python": ENTRY})
    target = config.parent.with_name("target")
    config.parent.rename(target)
    winapi.CreateJunction(str(target), str(config.parent))
    reject(config)
