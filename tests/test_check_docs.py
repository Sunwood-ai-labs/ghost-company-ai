from urllib.parse import quote

import pytest

from tools.check_docs import check


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "docs/sub").mkdir(parents=True)
    (tmp_path / "README.md").write_text("# Start\n", encoding="utf-8")
    (tmp_path / "CONTRIBUTING.md").write_text("[home](README.md#start)", encoding="utf-8")
    return tmp_path


def test_anchors_and_assets(repo):
    (repo / "docs/sub/page.md").write_text(
        "## `PyTest` を使う環境！\n## PyTest を使う環境！\n"
        "[here](#pytest-を使う環境-1)\n<img src='../../a b.png'>",
        encoding="utf-8",
    )
    (repo / "a b.png").touch()
    (repo / "README.md").write_text(
        "# Start\n[go](docs/sub/page.md#" + quote("pytest-を使う環境") + ")\n![pic](a%20b.png)",
        encoding="utf-8",
    )
    assert check(repo) == []


def test_examples_and_remote(repo):
    (repo / "docs/example.md").write_text(
        "```md\n[x](missing)\n```\n~~~\n<img src='missing'>\n~~~\n"
        "`[x](missing)` <!-- [x](missing) -->\n    [x](missing)\n"
        "[x](https://example.org/a#b) [mail](mailto:user@example.org) <img src=//example.org/x>",
        encoding="utf-8",
    )
    assert check(repo) == []


def test_failures(repo):
    (repo / "docs/sub/page.md").write_text(
        "[bad](#absent)\n[bad](../../README.md#wrong)\n![bad](missing.png)\n"
        '<img src="bad.svg">\n[x](%2e%2e/../../escape)\n[ref]: missing.md',
        encoding="utf-8",
    )
    errors = check(repo)
    assert len(errors) == 6
    for line, reason in enumerate(
        ["anchor", "anchor", "missing target", "missing target", "outside", "missing target"], 1
    ):
        assert f"docs/sub/page.md:{line}:" in errors[line - 1]
        assert reason in errors[line - 1]


def test_release(repo):
    (repo / "pyproject.toml").write_text('[project]\nversion="0.3.1"', encoding="utf-8")
    (repo / "README.md").write_text("# Start\nv0.3.10", encoding="utf-8")
    assert check(repo, "v0.3.1") == [
        "README.md must mention v0.3.1",
        "missing docs/releases/v0.3.1.md",
    ]
    assert len(check(repo, "v0.3.2")) == 3
    assert check(repo, "v1.0.0") == ["expected --tag v0.x.y"]
    (repo / "docs/releases").mkdir()
    (repo / "docs/releases/v0.3.1.md").touch()
    (repo / "README.md").write_text("# Start\nv0.3.1", encoding="utf-8")
    assert check(repo, "v0.3.1") == []


def test_translation_targets_and_release_version(repo):
    (repo / "README.ja.md").write_text("[導入](missing.md)", "utf-8")
    assert "README.ja.md:1: missing.md missing target" in check(repo)
    (repo / "README.ja.md").write_text("v0.4.10", "utf-8")
    assert "README.ja.md must mention v0.4.1" in check(repo, "v0.4.1")
