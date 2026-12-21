"""Offline regression checks for the installed external-agents extension."""

import os
import unittest
from pathlib import Path

from ghostco.native import checked
from tools.lab_native_discovery import exercise


@unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
class DiscoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))

    def test_listing_and_explicit_preparation(self):
        result = exercise(self.root)
        self.assertEqual(result["denied"], [])
        self.assertEqual(result["initial"], {"acp:antigravity": "found"})
        self.assertEqual(result["available"], ["acp:fixture"])
        self.assertEqual(
            result["final"], {"acp:antigravity": "connected", "acp:custom/sample": "connected"}
        )
        self.assertTrue(result["native_argv"])
        self.assertTrue(result["custom_argv"])
        self.assertEqual(result["would_install"], "fixture")
        self.assertFalse(result["installed"])
        self.assertEqual(
            result["changes"],
            {
                "list": [],
                "registry": ["packages/acp-registry/catalog.json"],
                "native": ["packages/acp-registry/installed/antigravity.json"],
                "add": ["packages/external-agents.json"],
                "configured": [],
                "relist": [],
                "blocked": [],
            },
        )

    def test_cold_prepare_caches_catalog_even_when_install_blocked(self):
        result = exercise(self.root, cold=True)
        self.assertEqual(result["denied"], [])
        self.assertEqual(result["would_install"], "fixture")
        self.assertFalse(result["installed"])
        self.assertEqual(
            result["changes"], {"cold_prepare": ["packages/acp-registry/catalog.json"]}
        )
