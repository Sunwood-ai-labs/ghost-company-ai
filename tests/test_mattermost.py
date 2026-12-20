import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from ghostco import briefs
from ghostco.mattermost import Mattermost, Post, approval_code, format_message

OWNER, BOT, CHANNEL, ROOT, REPLY = (c * 26 for c in "obcrp")


def post(**changes):
    return dict(
        {
            "id": ROOT,
            "user_id": OWNER,
            "channel_id": CHANNEL,
            "root_id": "",
            "type": "",
            "props": {},
            "edit_at": 0,
            "delete_at": 0,
            "message": "依頼",
        },
        **changes,
    )


def event(body):
    return {"event": "posted", "data": {"channel_type": "D", "post": json.dumps(body)}}


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.me = {"id": BOT, "is_bot": True}
        self.channel = {"id": CHANNEL, "type": "D"}
        self.members = [{"user_id": uid, "channel_id": CHANNEL} for uid in (BOT, OWNER)]
        self.posts = {ROOT: post(), REPLY: post(id=REPLY, root_id=ROOT)}
        self.sent = []
        self.status = 201
        self.mm = Mattermost("https://example.test/sub", OWNER, "secret")
        await self.mm._client.aclose()
        self.mm._client = httpx.AsyncClient(transport=httpx.MockTransport(self.rest))
        self.addAsyncCleanup(self.mm.close)

    def rest(self, request):
        self.assertEqual(request.headers["Authorization"], "Bearer secret")
        self.assertTrue(request.url.path.startswith("/sub/api/v4/"))
        path = request.url.path.removeprefix("/sub/api/v4/")
        if path == "posts":
            data = json.loads(request.content)
            self.sent.append(data)
            return httpx.Response(self.status, json=dict(data, id="s" * 26, user_id=BOT))
        routes = {
            "users/me": self.me,
            f"users/{OWNER}": {"id": OWNER, "locale": getattr(self, "locale", "ja")},
            f"channels/{CHANNEL}": self.channel,
            f"channels/{CHANNEL}/members": self.members,
            **{f"posts/{key}": value for key, value in self.posts.items()},
        }
        return httpx.Response(200, json=routes[path])

    async def test_localized_reply_is_readable_with_or_without_the_plugin(self):
        brief = briefs.saved("リン", "single", "local", "opencode-local/qwen2.5:3b", ("", ""))
        for self.locale, lang in (("ja", "ja"), ("en-GB", "en")):
            with self.subTest(locale=self.locale):
                await self.mm.send(CHANNEL, ROOT, brief)
                sent = self.sent[-1]
                primary, alternate = brief.localize(lang)
                self.assertEqual(sent["message"], primary)
                self.assertIn("`opencode-local/qwen2.5:3b`", primary)
                self.assertEqual(
                    sent["props"],
                    {
                        "ghostco_reader": OWNER,
                        "ghostco_lang": lang,
                        "ghostco_brief": "saved",
                        "ghostco_alt": alternate,
                    },
                )
        for kwargs in (
            {"approval": True},
            {"report": "a"},
            {"kind": "approval"},
            {"kind": "models"},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                await self.mm.send(CHANNEL, ROOT, brief, **kwargs)
        self.assertEqual(len(self.sent), 2)

    async def test_conversation_inline_examples_cannot_become_commands_or_links(self):
        report = "**選択**\n- `qwen2.5:3b`\n- `@all` `https://example.test` `!models`"
        await self.mm.send(CHANNEL, ROOT, "DONE　J-" + "1" * 32 + "\n" + report, report=report)
        message = self.sent[-1]["message"]
        self.assertIn("**選択**\n- `qwen2.5:3b`", message)
        for risky in ("@all", "https:", "`!models`"):
            self.assertNotIn(risky, message)

    async def test_owner_model_tags_survive_display_escaping(self):
        await self.mm._login()
        text = (
            "リン (single)  direct  qwen2.5:3b\n"
            "local  opencode-local/glm-4.7-flash:q4_K_M\n"
            "notes  https://example.test @all `code`\n"
            "link  javascript:alert(1)"
        )
        await self.mm.send(CHANNEL, ROOT, text, kind="models")
        sent = self.sent[-1]["message"]
        self.assertIn("direct  qwen2.5:3b", sent)
        self.assertIn("local  opencode-local/glm-4.7-flash:q4_K_M", sent)
        self.assertNotIn("https:", sent)
        self.assertNotIn("javascript:", sent)
        self.assertNotIn("@all", sent)
        self.assertNotIn("`code`", sent)
        await self.mm.send(CHANNEL, ROOT, text)
        self.assertNotIn("qwen2.5:3b", self.sent[-1]["message"])
        with self.assertRaises(ValueError):
            await self.mm.send(CHANNEL, ROOT, text, kind="models", approval=True)

    async def test_thread(self):
        await self.mm._login()
        for key in (ROOT, REPLY):
            msg = await self.mm._posted(event(self.posts[key]))
            self.assertEqual(msg, Post(key, CHANNEL, ROOT, "依頼"))
            self.assertEqual(msg.is_root, key == ROOT)
        await self.mm.send(CHANNEL, ROOT, "答え")
        self.assertEqual(self.sent, [{"channel_id": CHANNEL, "root_id": ROOT, "message": "答え"}])

    async def test_command_hint_preserves_the_registered_model_reply(self):
        text = "保存しました。\n!models で全員の設定を確認できます。"
        await self.mm.send(CHANNEL, ROOT, text, kind="models")
        self.assertEqual(self.sent[-1]["message"], text)
        self.assertEqual(self.sent[-1]["props"], {"ghostco_hints": "1"})
        await self.mm.send(CHANNEL, ROOT, "こんにちは！")
        self.assertNotIn("props", self.sent[-1])

    async def test_rich_report_preserves_fallback_and_never_formats_votes(self):
        report = "# 観測\n**確認**\n```mermaid\ngraph LR\nA-->B\n```"
        text = "DONE　J-" + "1" * 32 + "\nDev　" + report
        await self.mm.send(CHANNEL, ROOT, text, report=report)
        self.assertEqual(self.sent[-1]["message"], report)
        self.assertEqual(
            self.sent[-1]["props"], {"ghostco_kind": "answer", "ghostco_reader": OWNER}
        )
        await self.mm.send(CHANNEL, ROOT, "承認待ち\n!approve 12345678", approval=True)
        self.assertNotIn("props", self.sent[-1])
        for msg, raw, vote in (
            (text, "別の報告", False),
            (text, report, True),
            (text.replace("DONE", "FAILED"), report, False),
            (text + "\n!approve 12345678", report + "\n!approve 12345678", False),
        ):
            with self.subTest(msg=msg, vote=vote), self.assertRaises(ValueError):
                await self.mm.send(CHANNEL, ROOT, msg, approval=vote, report=raw)
        self.assertEqual(len(self.sent), 2)

    async def test_rejected_events(self):
        await self.mm._login()
        for change in (
            {"user_id": BOT},
            {"user_id": "x" * 26},
            {"edit_at": 1},
            {"delete_at": 1},
            {"message": " "},
            {"type": "system_join_channel"},
            {"props": {"from_webhook": "true"}},
            {"props": {"override_username": "x"}},
            {"id": "../"},
            {"message": "changed"},
            {"root_id": REPLY},
        ):
            with self.subTest(change=change):
                self.assertIsNone(await self.mm._posted(event(post(**change))))
        self.assertIsNone(await self.mm._posted(dict(event(post()), event="post_edited")))
        for kind in ("G", "O", "P"):
            self.channel["type"] = kind
            self.assertIsNone(await self.mm._posted(event(post())))
        self.channel["type"] = "D"
        self.members.append(self.members[0])
        self.assertIsNone(await self.mm._posted(event(post())))
        with self.assertRaises(RuntimeError):
            await self.mm.send(CHANNEL, ROOT, "no")
        self.assertFalse(self.sent)

    async def test_rest_mismatch(self):
        await self.mm._login()
        reply = self.posts[REPLY]
        incoming = event(reply)
        for change in (
            {"user_id": BOT},
            {"channel_id": "x" * 26},
            {"root_id": ""},
            {"edit_at": 2},
            {"props": {"from_webhook": True}},
        ):
            with self.subTest(change=change):
                self.posts[REPLY] = reply | change
                self.assertIsNone(await self.mm._posted(incoming))
        self.posts[REPLY] = reply
        self.posts[ROOT]["channel_id"] = "x" * 26
        self.assertIsNone(await self.mm._posted(incoming))

    async def test_identity_and_delivery(self):
        await self.mm._login()
        for status in (302, 403, 500):
            self.status = status
            with self.assertRaises(RuntimeError) as failure:
                await self.mm.send(CHANNEL, ROOT, "x")
            self.assertNotIn("secret", str(failure.exception))
        for identity in (
            {"id": OWNER, "is_bot": True},
            {"id": BOT, "is_bot": False},
            {"id": "x" * 26, "is_bot": True},
        ):
            self.me = identity
            with self.assertRaises(RuntimeError):
                await self.mm._login()

    async def test_serve(self):
        socket = AsyncMock()
        socket.recv.side_effect = [
            json.dumps({"event": "hello"}),
            json.dumps({"seq_reply": 1, "status": "OK"}),
            json.dumps(event(post())),
        ]
        seen = []

        async def handle(message):
            seen.append(message)
            await self.mm.close()

        with patch("ghostco.mattermost._Connect") as connect:
            connect.return_value.__aenter__.return_value = socket
            await asyncio.wait_for(self.mm.serve(handle), 2)
            self.assertEqual(connect.call_args.args[0], "wss://example.test/sub/api/v4/websocket")
        self.assertEqual(
            json.loads(socket.send.call_args.args[0])["action"], "authentication_challenge"
        )
        self.assertEqual(seen, [Post(ROOT, CHANNEL, ROOT, "依頼")])

    def test_format(self):
        self.assertIn("省略", format_message("a" * 11001))
        self.assertEqual(
            format_message("``` @all https://example.test"), "｀｀｀ ＠all https：//example.test"
        )
        self.assertNotIn("](", format_message("![out](/x) [internal](//example.test)"))
        self.assertNotIn("www.", format_message("www.example.test"))
        self.assertEqual(format_message("一つ目\n二つ目"), "一つ目\n二つ目")
        source = "` @all https://example.test \\u0040"
        encoded = approval_code(source)
        self.assertEqual(json.loads(encoded), source)
        self.assertNotIn("@", encoded)
        for bad in ("", "x" * 8001, "x\x00", "@" * 3000):
            with self.assertRaises(ValueError):
                approval_code(bad)

    async def test_loopback_reconnect(self):
        from websockets.asyncio.server import serve

        challenges = []
        received = []

        async def server(socket):
            challenges.append(json.loads(await socket.recv()))
            if len(challenges) == 1:
                await socket.send(json.dumps(event(post())))
                await socket.send(json.dumps({"seq_reply": 1, "status": "FAIL"}))
                return
            await socket.send(json.dumps({"seq_reply": 1, "status": "OK"}))
            await socket.send(json.dumps(event(self.posts[REPLY])))
            await socket.wait_closed()

        async def handle(message):
            received.append(message)
            await self.mm.close()

        async with serve(server, "127.0.0.1", 0) as local:
            port = local.sockets[0].getsockname()[1]
            self.mm._ws = f"ws://127.0.0.1:{port}/api/v4/websocket"
            await asyncio.wait_for(self.mm.serve(handle), 6)
        self.assertEqual(len(challenges), 2)
        self.assertEqual(challenges[1]["data"], {"token": "secret"})
        self.assertEqual(received, [Post(REPLY, CHANNEL, ROOT, "依頼")])

    async def test_approval_overflow_never_posts(self):
        with self.assertRaises(ValueError):
            await self.mm.send(CHANNEL, ROOT, "x" * 11001, approval=True)
        self.assertFalse(self.sent)

    def test_invalid_site(self):
        for site in (
            "http://outside.test",
            "https://user@example.test",
            "https://example.test/api/v4",
            "https://example.test/?token=x",
        ):
            with self.assertRaises(ValueError):
                Mattermost(site, OWNER, "secret")
