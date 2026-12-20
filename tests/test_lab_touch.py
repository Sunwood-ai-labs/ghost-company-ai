"""Ensure the test client cannot vote for another case or obsolete prompt."""

import json
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, call, patch

from tools.lab_touch import Phone, can_confirm, check_prompt, matching_post

MM = SimpleNamespace(owner="ceo", bot="rin", dm="dm")
TOKEN = "ab12cd34"
TEXT = f"承認待ち　Dev 集計処理\n資料を確認してください\n!approve {TOKEN}\n!reject {TOKEN}"
SOURCE = "if True:\n    print(42)\n"
FILE = {"id": "a" * 32, "name": "集計.py", "version": 2}
TERMS = {"id": "b" * 32, "name": "集計-実行条件.txt", "version": 1}
PROPS = {"ghostco_kind": "approval", "ghostco_drive": json.dumps([FILE, TERMS])}
SENT = {
    "id": "sent",
    "user_id": "ceo",
    "root_id": "topic",
    "channel_id": "dm",
    "message": f"!approve {TOKEN}",
    "type": "",
    "delete_at": 0,
    "edit_at": 0,
    "props": {},
}
TICKET = dict(SENT, user_id="rin", id="t" * 26, message=TEXT, props=PROPS)


class TouchGuard(TestCase):
    def test_only_explicit_lab_channel_notification_can_be_confirmed(self):
        text = "チャンネル全体へ通知を行う\n@allや@channelを利用すると 6人 へ通知を送信することになります。"
        self.assertTrue(can_confirm("@all 依頼", "lab-office", "P", text))
        for cols in (
            ("依頼", "lab-office", "P", text),
            ("@all 依頼", "lab-office", "D", text),
            ("@all 依頼", "other", "P", text),
            ("@all 依頼", "lab-office", "P", "別の確認"),
            ("@all 依頼", "lab-office", "P", text.replace("@all", "@here")),
        ):
            with self.subTest(cols=cols):
                self.assertFalse(can_confirm(*cols))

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
        rendered = "Rin\n" + " ".join(TEXT.split()) + "\n資料を開く"
        check_prompt(MM, TICKET, "topic", TEXT, TOKEN, rendered)
        qa = TEXT.replace("Dev", "QA")
        check_prompt(MM, dict(TICKET, message=qa), "topic", qa, TOKEN, qa)
        for key, value in (
            ("root_id", "other"),
            ("channel_id", "room"),
            ("user_id", "ceo"),
            ("edit_at", 1),
            ("delete_at", 1),
            ("message", TEXT + "changed"),
            ("props", dict(PROPS, from_webhook="true")),
            ("props", dict(PROPS, ghostco_kind="result")),
            ("props", {"ghostco_kind": "approval"}),
        ):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                check_prompt(MM, dict(TICKET, **{key: value}), "topic", TEXT, TOKEN, rendered)
        for missing in TEXT.splitlines():
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                check_prompt(MM, TICKET, "topic", TEXT, TOKEN, TEXT.replace(missing, ""))

    def test_invalid_prompts_even_when_post_and_display_agree(self):
        for token in ("", "abcdefg1", "ABCDEF12", "abcdef1", "abcdef123"):
            text = TEXT.replace(TOKEN, token)
            with self.subTest(token=token), self.assertRaises(ValueError):
                check_prompt(MM, dict(TICKET, message=text), "topic", text, token, text)
        with self.assertRaises(ValueError):
            check_prompt(MM, dict(TICKET, root_id=""), "", TEXT, TOKEN, TEXT)
        for text in (
            "```\n" + TEXT + "\n```",
            TEXT.replace("Dev", "Ops"),
            TEXT.replace("集計処理", "```"),
            TEXT.replace("集計処理", "~~~"),
            TEXT.replace("集計処理", "!approve ab12cd34"),
            TEXT.replace("集計処理", "!reject ab12cd34"),
            TEXT.replace(TOKEN, "12345678", 1),
            TEXT.replace("!reject ab12cd34", "!reject 12345678"),
            TEXT + "\n追記",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                check_prompt(MM, dict(TICKET, message=text), "topic", text, TOKEN, text)


class TouchPreview(IsolatedAsyncioTestCase):
    def setUp(self):
        self.mm = SimpleNamespace(**vars(MM), api=AsyncMock(return_value=TICKET))
        self.page = Mock()
        self.page.keyboard.press = AsyncMock()
        self.button = AsyncMock()
        self.button.get_attribute.return_value = FILE["id"]
        self.button.inner_text.return_value = "資料を開く"
        card = Mock()
        card.locator.return_value.first = self.button
        self.dialog = Mock(count=AsyncMock(return_value=0), wait_for=AsyncMock())
        self.page.locator.side_effect = {
            f'#threadViewerScrollContainer [id$="{TICKET["id"]}"]': card,
            ".gc-drive:visible": self.dialog,
        }.__getitem__
        self.preview = AsyncMock()
        self.preview.inner_text.return_value = SOURCE
        self.preview.evaluate.return_value = True
        self.name = AsyncMock(return_value=FILE["name"])
        self.version = AsyncMock(return_value=str(FILE["version"]))
        self.dialog.locator.side_effect = {
            'pre[data-drive="preview"]': self.preview,
            ".gc-library h3": SimpleNamespace(inner_text=self.name),
            '[data-drive="version"]': SimpleNamespace(input_value=self.version),
        }.__getitem__
        self.phone = Phone(self.mm, self.page)
        self.phone.visible = AsyncMock(return_value=TEXT)
        self.phone.send = AsyncMock()
        self.enterContext(patch("tools.lab_touch.approval_files", return_value=(SOURCE, "条件")))
        self.vote = self.enterContext(patch("tools.lab_touch.checked_vote", return_value=TOKEN))

    def assert_closed(self):
        self.page.keyboard.press.assert_awaited_once_with("Escape")
        self.assertEqual(self.dialog.wait_for.await_args_list, [call(), call(state="hidden")])

    async def test_vote_after_preview_and_second_prompt_check(self):
        await self.phone.vote("topic", TICKET, TOKEN)
        self.button.tap.assert_awaited_once()
        self.assert_closed()
        self.assertEqual(self.mm.api.await_args_list, [call(f"/posts/{TICKET['id']}")] * 2)
        self.phone.send.assert_awaited_once_with(f"!approve {TOKEN}", "topic")

    async def test_wrong_button_or_ticket_never_opens_or_votes(self):
        self.vote.return_value = "deadbeef"
        with self.assertRaises(ValueError):
            await self.phone.vote("topic", TICKET, TOKEN)
        self.vote.return_value = TOKEN
        self.button.get_attribute.return_value = TERMS["id"]
        with self.assertRaises(ValueError):
            await self.phone.vote("topic", TICKET, TOKEN)
        self.button.tap.assert_not_awaited()
        self.phone.send.assert_not_awaited()

    async def test_mismatch_closes_preview_without_voting(self):
        for field, wrong in (
            (self.name, "別.py"),
            (self.version, "1"),
            (self.preview.inner_text, SOURCE.rstrip()),
            (self.preview.evaluate, False),
        ):
            with self.subTest(wrong=wrong):
                self.page.keyboard.press.reset_mock()
                self.dialog.wait_for.reset_mock()
                original = field.return_value
                field.return_value = wrong
                with self.assertRaises(ValueError):
                    await self.phone.vote("topic", TICKET, TOKEN)
                field.return_value = original
                self.assert_closed()
                self.phone.send.assert_not_awaited()

    async def test_changed_reference_after_preview_blocks_vote(self):
        changed = dict(PROPS, ghostco_drive=json.dumps([dict(FILE, version=3), TERMS]))
        self.mm.api.side_effect = [TICKET, dict(TICKET, props=changed)]
        with self.assertRaises(ValueError):
            await self.phone.vote("topic", TICKET, TOKEN)
        self.assert_closed()
        self.phone.send.assert_not_awaited()
