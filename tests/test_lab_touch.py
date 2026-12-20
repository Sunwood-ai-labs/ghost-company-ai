"""Ensure the test client cannot vote for another case or obsolete prompt."""

from types import SimpleNamespace
from unittest import TestCase

from tools.lab_touch import check_prompt, matching_post

MM = SimpleNamespace(owner="ceo", bot="rin", dm="dm")
TEXT = "```\n承認待ち　Dev\n!approve synthetic\n!reject synthetic\n```"
SENT = {
    "id": "sent",
    "user_id": "ceo",
    "root_id": "topic",
    "channel_id": "dm",
    "message": "!approve synthetic",
    "type": "",
    "delete_at": 0,
    "edit_at": 0,
    "props": {},
}
TICKET = dict(SENT, user_id="rin", id="ticket", message=TEXT)


class TouchGuard(TestCase):
    def test_only_new_unedited_posts_in_the_expected_thread(self):
        def check(*rows):
            return matching_post(rows, {"old"}, "ceo", "dm", "topic", SENT["message"])

        self.assertIsNone(check(dict(SENT, id="old")))
        self.assertEqual(check(dict(SENT, id="old"), SENT), SENT)
        self.assertIsNone(check(dict(SENT, user_id="other")))
        with self.assertRaises(ValueError):
            check(SENT, dict(SENT, id="duplicate"))
        for key, value in (
            ("root_id", ""),
            ("channel_id", "room"),
            ("edit_at", 1),
            ("delete_at", 1),
            ("type", "system_post"),
            ("props", {"from_webhook": "true"}),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check(dict(SENT, **{key: value}))

    def test_prompt_must_match_the_rendered_private_message(self):
        def check(post, text):
            check_prompt(MM, post, "topic", TEXT, "synthetic", text)

        rendered = "承認待ち　Dev\n!approve synthetic\n!reject synthetic"
        check(TICKET, rendered)
        for key, value in (
            ("root_id", "other"),
            ("channel_id", "room"),
            ("user_id", "ceo"),
            ("edit_at", 1),
            ("message", TEXT + "changed"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check(dict(TICKET, **{key: value}), rendered)
        for missing in ("!approve synthetic", "!reject synthetic", "承認待ち　Dev"):
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                check(TICKET, rendered.replace(missing, ""))
