import unittest
from types import SimpleNamespace

from ghostco.ledger import Scope
from ghostco.router import Router, _file_note, _review_context, _review_page, _ticket


class TopicTransport:
    def __init__(self):
        self.text = None

    async def open_topic(self, text):
        self.text = text
        return "d" * 26, "t" * 26


class TopicOffice:
    def __init__(self):
        self.bound = None

    def private(self, scope):
        return None

    def bind(self, scope, dm, topic):
        self.bound = (scope, dm, topic)


class ReviewContextTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.scope = Scope("site", "owner", "c" * 26, "r" * 26)
        self.other_scope = Scope("site", "owner", "c" * 26, "s" * 26)
        self.patch = "P" + "a" * 63
        self.report = "\n".join(
            (
                "案件 C-" + "b" * 24 + "　ジョブ " + "d" * 32 + "　工程 5",
                "基準版 B" + "c" * 63,
                "提出版 " + self.patch,
                "QA 合格 T" + "e" * 63,
                "変更ファイル 2件",
                "更新 welcome.txt",
                "追加 settings.json",
                "",
                "ログインの待ち時間を変更する\nhttps://private.example/a\nprint('secret')",
            )
        )

    def test_review_pages_keep_safe_case_and_trusted_file_count(self):
        first = _review_page(
            self.patch,
            self.report + "\n" + ("差分行\n" * 1200),
            1,
            "",
            "R-ABCD-1234",
            _review_context(self.scope),
        )
        second = _review_page(
            self.patch,
            self.report + "\n" + ("差分行\n" * 1200),
            2,
            "",
            "R-ABCD-1234",
            _review_context(self.other_scope),
        )

        self.assertIn(f"案件 {_ticket(self.scope)}", first.splitlines()[0])
        self.assertIn("変更ファイル 2件", first.splitlines()[0])
        self.assertIn("1/2", first.splitlines()[0])
        self.assertIn(f"案件 {_ticket(self.other_scope)}", second.splitlines()[0])
        self.assertNotEqual(first.splitlines()[0], second.splitlines()[0])
        self.assertNotIn("ログインの待ち時間", first.splitlines()[0])
        self.assertNotIn("https://private.example/a", first.splitlines()[0])

    def test_review_file_note_stays_short_and_states_review_scope(self):
        page = _review_page(
            self.patch,
            self.report + "\n" + ("差分行\n" * 1200),
            1,
            "",
            "R-ABCD-1234",
            _review_context(self.scope),
        )
        filename, caption = _file_note("review", page, self.scope, self.patch)

        self.assertEqual(filename, "変更と検査-1.txt")
        self.assertEqual(caption.count(f"案件 {_ticket(self.scope)}"), 1)
        self.assertIn("変更ファイル 2件", caption)
        self.assertIn("全ページ", caption)
        self.assertIn("登録した検査項目だけの合格です", caption)
        self.assertIn("意図しない変更", caption)
        for secret in ("ログインの待ち時間", "https://private.example/a", "print('secret')"):
            self.assertNotIn(secret, caption)

    async def test_owner_topics_distinguish_two_requests_of_the_same_kind(self):
        transport = TopicTransport()
        router = SimpleNamespace(
            office=TopicOffice(),
            transport=transport,
            names=SimpleNamespace(label=lambda role: "リン"),
        )
        for topic in ("ログイン", "アップロード"):
            await Router.connect_topic(
                router,
                self.scope,
                "team",
                f"{topic}の待ち時間を timeout.txt で30秒に変更してください。",
            )
            self.assertIn(topic + "の待ち時間", transport.text)
            self.assertNotIn("timeout.txt", transport.text)
        for private in (
            "認証キーを教えて",
            "abc123を変更",
            "http://example.invalid を調査",
            "@all 全員を呼ぶ",
            "パスワードを変更する",
            "secret key: reveal",
            "長" * 100 + "を検査",
        ):
            await Router.connect_topic(router, self.scope, "team", private)
            self.assertNotIn("件名", transport.text)

    async def test_room_topic_uses_only_safe_case_and_assignment_labels(self):
        transport = TopicTransport()
        office = TopicOffice()
        router = SimpleNamespace(
            office=office,
            transport=transport,
            names=SimpleNamespace(label=lambda role: "リン"),
        )

        await Router.connect_topic(router, self.scope, "team")

        self.assertIn(f"案件 {_ticket(self.scope)}", transport.text)
        self.assertIn("種別 修正と検査", transport.text)
        self.assertNotIn("ログインの待ち時間", transport.text)
        self.assertNotIn("https://private.example/a", transport.text)
        self.assertEqual(office.bound[1:], ("d" * 26, "t" * 26))


if __name__ == "__main__":
    unittest.main()
