import os
import unittest

from tools.lab_native_identities import exercise


@unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
class IdentityTests(unittest.TestCase):
    def test_native_identity_round_trip(self):
        self.assertEqual(
            exercise(),
            {"created": 2, "distinct_fingerprints": 2, "renamed": 2, "deleted": 2},
        )
