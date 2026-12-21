"""Opt in only with a dedicated offline native lab installation."""

import os
from pathlib import Path

import pytest

from ghostco.native import checked
from tools.lab_native import CASES, library


def test_channels_case_registered():
    assert CASES.count("channels") == 1


def test_channels_disposable_home():
    home = os.environ.get("GHOSTCO_NATIVE_LAB_HOME")
    if not home:
        pytest.skip("dedicated native lab installation required")
    assert library(checked(Path(home)), "channels") == {
        "candidates": 2,
        "history_after_rejoin": 3,
        "owner_bound": True,
        "pair_revoked": True,
        "pair_refusals": 2,
        "wrong_identity_refused": True,
        "connection": "synthetic_transport",
        "configured_groups": 2,
        "account_removed": True,
    }
