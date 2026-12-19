import unittest
from datetime import UTC, datetime, timedelta, timezone
from unittest.mock import patch

from tools import pilot_notices as notices


class PilotNoticesTest(unittest.TestCase):
    def test_accounts_and_conditions(self):
        cases = {
            "P-15": (["W1 未対応", "W2 未対応"], ["P1 未対応"]),
            "P-16": (["W3 要返信", "W4 要返信"], ["P2 要返信"]),
            "P-17": (["W5 期限", "W6 期限"], []),
            "P-18": (["W7 要返信", "W8 要返信", "W9 共有のみ"], []),
            "P-19": (["処理済み"] * 3, []),
            "P-20": (["W10 重要度4", "W11 重要度3", "W12 重要度2", "W13 重要度1"], []),
        }
        for case, groups in cases.items():
            with self.subTest(case=case):
                notices.verify(case)
                pages = notices.files(case)
                self.assertEqual(set(pages), {"work.html", "personal.html"})
                for name, login, expected in zip(
                    ("work.html", "personal.html"), ("alice", "bob"), groups, strict=True
                ):
                    html = pages[name]
                    self.assertIn(f'<meta name="user-login" content="{login}">', html)
                    self.assertNotIn("!ask", html)
                    self.assertEqual(html.count("<li>"), len(expected))
                    for prefix in set(expected):
                        self.assertEqual(html.count("<li>" + prefix), expected.count(prefix))
        self.assertIn("4が最高", notices.files("P-20")["work.html"])

    def test_jst_year_boundary(self):
        instant = datetime(2026, 12, 30, 15, 1, tzinfo=UTC)
        with patch.object(notices, "datetime") as clock:
            clock.now.side_effect = instant.astimezone
            html = notices.files("P-17")["work.html"]
            clock.now.assert_called_once_with(timezone(timedelta(hours=9)))
            self.assertIn("W5 期限 2026-12-31", html)
            self.assertIn("W6 期限 2027-01-01", html)
            notices.verify("P-17")

    def test_corrupt_pages(self):
        for old, new in [
            ("alice", "bob"),
            ("W1", "P1"),
            ("未対応", "処理済み"),
            ("</ul>", "<li>追加</li></ul>"),
        ]:
            pages = notices.files("P-15")
            pages["work.html"] = pages["work.html"].replace(old, new)
            with (
                self.subTest(old=old),
                patch.object(notices, "files", return_value=pages),
                self.assertRaises(ValueError),
            ):
                notices.verify("P-15")

    def test_unknown_case(self):
        with self.assertRaises(ValueError):
            notices.files("P-21")
