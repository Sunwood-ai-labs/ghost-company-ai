"""Opt in with GHOSTCO_NATIVE_LAB_HOME pointing at the dedicated offline installation."""

import os
from pathlib import Path

import pytest

from ghostco.native import checked
from tools.lab_native import CASES, library


def test_social_case_registered():
    assert CASES.count("social") == 1


def test_social_disposable_home():
    home = os.environ.get("GHOSTCO_NATIVE_LAB_HOME")
    if not home:
        pytest.skip("dedicated native lab installation required")
    root = checked(Path(home))
    report = library(root, "social")
    assert report == {
        "group_events": 4,
        "addressed": 3,
        "channel_refusals": 3,
        "visible_after_revocation": 0,
        "unread_partial": 2,
        "unread_full": 0,
        "other_shelf_refusals": 2,
        "guest_showcase_refusals": 2,
        "shared_items": 2,
        "guest_feed_refusals": 1,
        "private_deliveries": 1,
        "feed_room_posts": 0,
        "owner_receipt_rejections": 2,
    }
