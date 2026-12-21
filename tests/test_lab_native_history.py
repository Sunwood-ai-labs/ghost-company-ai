"""Checks for the separate, local-only Git lab."""

import io
import json
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from tools import lab_native
from tools import lab_native_history as history


class HistoryTest(unittest.TestCase):
    def test_no_default_home_or_unisolated_child(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                history.main()
            with self.assertRaises(ValueError):
                history._child()
        self.assertNotIn("history", lab_native.CASES)

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires native lab")
    def test_native_history(self):
        output = io.StringIO()
        with (
            patch.dict(os.environ, GIT_DIR=os.devnull, GIT_WORK_TREE=os.devnull),
            redirect_stdout(output),
        ):
            history.main()
        result = json.loads(output.getvalue())
        tree = result["tree"]
        self.assertEqual(tree["order"], [500, 501, 500])
        self.assertEqual(tree["schema"], ["upgrade_available", "current", "upgrade_available"])
        self.assertEqual(len(set(tree["commits"])), 3)
        for sha in tree["commits"]:
            self.assertRegex(sha, r"^[a-f0-9]{40}$")
        original, changed, restored = result["skill"]["revisions"]
        self.assertNotEqual(original, changed)
        self.assertEqual(original, restored)
        self.assertTrue(result["peer_unchanged"])
