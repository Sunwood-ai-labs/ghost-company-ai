"""A published release must render the exact cover, even for an older tag."""

from pathlib import Path

import pytest

from tools.release_notes import publication


def test_pin_existing_art_without_changing_historical_tag():
    title, body = publication(Path.cwd(), "v0.1.4", 50564577294, "a" * 40)
    assert title == "v0.1.4 Address Rin, Shiori, Takumi and Mio by name"
    assert body.startswith("![Ghost Company v0.1.4")
    assert f"/{'a' * 40}/assets/release-header-v0.1.4.svg)" in body
    assert "/blob/v0.1.4/docs/guides/v0.1.4.md)" in body
    assert "/actions/runs/50564577294)" in body
    assert "# v0.1.4 " not in body
    assert "## On screen" in body
    assert body.count(f"/{'a' * 40}/assets/screens/v0.1.4/names.png)") == 2
    assert "../../assets/" not in body


@pytest.mark.parametrize("ref", [None, "b" * 40])
def test_linked_portraits_share_the_immutable_release_tree(ref):
    _, body = publication(Path.cwd(), "v0.1.10", 50589692455, ref)
    base = f"https://raw.githubusercontent.com/Sunwood-ai-labs/ghost-company-ai/{ref or 'v0.1.10'}"
    for page in ("calendar", "schedule"):
        url = f"{base}/assets/screens/v0.1.10/{page}.png"
        assert body.count(f'href="{url}"') == 1
        assert body.count(f'src="{url}"') == 1
    assert "../../assets/" not in body


def test_default_pins_version():
    _, body = publication(Path.cwd(), "v0.1.0", 50554721313)
    assert "/v0.1.0/assets/release-header-v0.1.0.svg)" in body
    assert body.count("/v0.1.0/assets/screens/v0.1.0/profiles.png)") == 2


@pytest.mark.parametrize(
    "tag,run,ref",
    [("v0.1.4", 0, None), ("v0.1.4", 1, "develop"), ("../x", 1, None), ("v0.1.4", 1, "v0.1.1")],
)
def test_reject_moving_or_unrelated_references(tag, run, ref):
    with pytest.raises(ValueError):
        publication(Path.cwd(), tag, run, ref)
