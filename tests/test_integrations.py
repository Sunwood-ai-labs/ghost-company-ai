import pytest

from ghostco.integrations import describe

NAMES = {"mattermost", "model", "host", "browser", "team", "speakers", "office", "repo"}


def send(text, available):
    return describe(text, owner="owner", requester="owner", available=available)


@pytest.mark.parametrize(
    "owner, requester",
    [("", ""), (" ", " "), ("unknown", "unknown"), ("owner", ""), ("owner", "other")],
)
def test_private(owner, requester):
    for text in ("!tools", "!tools help", "!tools host"):
        assert describe(text, owner=owner, requester=requester, available=NAMES) == (
            "登録本人の DM でのみ確認できます。"
        )


@pytest.mark.parametrize("name", sorted(NAMES))
def test_only_router_configuration_counts(name):
    listing = send("!tools", {name, "private-key"})
    assert listing.count("設定済み") == 1 and listing.count("未設定") == len(NAMES) - 1
    assert f"- {name}（設定済み）" in listing
    assert "private-key" not in listing
    for available, state in [(set(), "未設定"), ({name}, "設定済み")]:
        reply = send(f"!tools {name}", available)
        assert f"- {name}（{state}）" in reply
        for label in ("動作場所", "許可範囲", "取消担当と方法", "疎通未確認"):
            assert label in reply


def test_help_and_invalid_requests_do_not_echo_or_run(tmp_path):
    help_text = send("!tools help", NAMES)
    for word in ("!tools browser", "上流 CLI", "パッケージ", "MCP", "Git", "PR", "管理対象外"):
        assert word in help_text
    marker = tmp_path / "private-key"
    for text in ("!tools private-key", f"!tools host ; touch {marker}", "!tool host", ""):
        assert send(text, NAMES) == "指定を確認してください。" + help_text
    assert not marker.exists()
