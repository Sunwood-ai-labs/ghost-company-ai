import json
import tempfile
import unittest
from pathlib import Path

from ghostco.ledger import Ledger, Scope
from ghostco.office import Office, command

O, B, C, M, D, R, P = (c * 26 for c in "obcmdrp")


class OfficeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.path = self.base / "office.json"
        self.room = {"channel_id": C, "type": "G", "members": [O, B, M]}
        self.scope = Scope("lab", O, C, R)
        self.ledger = Ledger(self.base / "state.sqlite")

    def load(self, rooms=None):
        self.path.write_text(json.dumps({"rooms": [self.room] if rooms is None else rooms}))
        return Office.load(self.path, self.ledger, "lab", O)

    def test_assignment_requires_explicit_address(self):
        for text in [
            "@all 修正",
            "@CHANNEL: 修正",
            "@labrobot　修正",
            "みんな、修正",
            "指示：修正",
            "全員へ　修正",
            "＠全員、修正",
            "!team 修正",
            "@Research @Dev @QA 修正",
            "@here 修正",
            "@dev 修正",
        ]:
            self.assertEqual(command(text, "labrobot"), ("team", "修正"), text)
        for text in ["@QA 検査", "@qa: 検査", "!qa 検査"]:
            self.assertEqual(command(text, "labrobot"), ("qa", "検査"))
        self.assertEqual(command("@research 調査", "labrobot"), ("research", "調査"))
        for text in [
            "@allison 修正",
            "普通の会話",
            "引用 @all 修正",
            "@CEO hello",
            "指示を確認中です",
            "指示：@other 相談",
            "@all @unknown test",
            "!approve deadbeef",
            "!profile work",
            "@all !approve deadbeef",
            "> @here test",
            "`@all test`",
        ]:
            self.assertIsNone(command(text, "labrobot"), text)
        self.assertEqual(command("@all", "labrobot"), ("help", ""))
        self.assertEqual(command("!members", "labrobot"), ("members", ""))

    def test_example_can_be_loaded_outside_the_project(self):
        path = Path(__file__).resolve().parents[1] / "examples" / "office.example.json"
        office = Office.load(path, self.ledger, "lab", O)
        self.assertEqual(office.rooms, {C: ("G", frozenset((O, B, M)))})

    def test_configuration_is_pinned(self):
        self.assertEqual(self.load().rooms, {C: ("G", frozenset((O, B, M)))})
        for changes in [
            {"type": "O"},
            {"type": "D"},
            {"members": [O, O, B]},
            {"members": [B, M]},
            {"channel_id": "x"},
            {"extra": True},
        ]:
            with self.assertRaises(ValueError):
                self.load([dict(self.room, **changes)])
        with self.assertRaises(ValueError):
            self.load([self.room, self.room])
        with self.assertRaises(ValueError):
            self.load([])

    def test_binding_survives_restart_and_never_crosses_rooms(self):
        office = self.load()
        office.bind(self.scope, D, P)
        self.assertEqual(self.load().private(self.scope), (D, P))
        self.assertEqual(self.load().source(D, P), self.scope)
        self.assertIsNone(self.load().source(C, P))
        with self.assertRaises(ValueError):
            office.bind(Scope("lab", O, C, M), D, P)
        self.assertFalse(office.paused(C))
        office.pause(C, True)
        self.assertTrue(self.load().paused(C))
        self.load().pause(C, False)
        self.assertFalse(office.paused(C))
        altered = self.load([dict(self.room, members=[O, B, "a" * 26])])
        self.assertIsNone(altered.source(D, P))
        self.assertIsNone(altered.private(self.scope))
