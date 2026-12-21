import json
import unittest
from dataclasses import replace

import httpx

from ghostco.drive import Revision
from ghostco.mattermost import Mattermost, Post

OWNER, BOT, ROOM, DM, ROOT, REPLY, TOPIC, OTHER = (c * 26 for c in "obcdrptx")


def post(channel=ROOM, **changes):
    return dict(
        {
            "channel_id": channel,
            "id": ROOT,
            "root_id": "",
            "user_id": OWNER,
            "message": "hello",
            "type": "",
            "props": {},
            "edit_at": 0,
            "delete_at": 0,
        },
        **changes,
    )


def event(body, kind="G"):
    return {"event": "posted", "data": {"channel_type": kind, "post": json.dumps(body)}}


class OfficeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.rooms = {ROOM: ("G", frozenset([OWNER, BOT, OTHER]))}
        self.mm = await self.make_client(self.rooms)
        self.channels = {
            ROOM: {"id": ROOM, "type": "G", "delete_at": 0},
            DM: {"id": DM, "type": "D", "delete_at": 0},
        }
        self.members = {ROOM: [OWNER, BOT, OTHER], DM: [OWNER, BOT]}
        self.posts = {ROOT: post(), REPLY: post(id=REPLY, root_id=ROOT)}
        self.me = {"id": BOT, "is_bot": True, "username": "ceo"}
        self.sent = []

    async def make_client(self, rooms):
        mm = Mattermost("https://example.test", OWNER, "secret", rooms=rooms)
        self.addAsyncCleanup(mm.close)
        await mm._client.aclose()
        mm._client = httpx.AsyncClient(transport=httpx.MockTransport(self.rest))
        return mm

    def rest(self, request):
        path = request.url.path.removeprefix("/api/v4/")
        if path == "users/me":
            data = self.me
        elif path == "channels/direct":
            self.assertCountEqual(json.loads(request.content), [OWNER, BOT])
            data = self.channels[DM]
        elif path == "posts":
            payload = json.loads(request.content)
            self.sent.append(payload)
            key = "s" * 26 if payload["root_id"] else TOPIC
            data = post(**dict(payload, id=key, user_id=BOT))
            self.posts[key] = data
        elif path.startswith("posts/"):
            data = self.posts[path.split("/")[1]]
        else:
            channel = path.split("/")[1]
            data = self.channels[channel]
            if path.endswith("/members"):
                if channel == ROOM:
                    self.assertEqual(request.url.params["per_page"], "200")
                data = [{"channel_id": channel, "user_id": u} for u in self.members[channel]]
        return httpx.Response(200, json=data)

    async def test_office(self):
        await self.mm._login()
        self.assertEqual(self.mm.bot_name, "ceo")
        for key in (ROOT, REPLY):
            self.assertEqual(
                await self.mm._posted(event(self.posts[key])), Post(key, ROOM, ROOT, "hello", True)
            )
        for kind in ("P", "O", "D"):
            self.assertIsNone(await self.mm._posted(event(post(), kind)))
        with self.assertRaises(RuntimeError):
            await self.mm.send(ROOM, ROOT, "private", approval=True)
        await self.mm.announce(ROOM, ROOT, "受付 @all https://example.test")
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0]["root_id"], ROOT)
        self.assertNotRegex(self.sent[0]["message"], r"[@:/.`]")

    async def test_private_channel_and_identity(self):
        private = "v" * 26
        rooms = {private: ("P", frozenset([OWNER, BOT, OTHER]))}
        mm = await self.make_client(rooms)
        self.channels[private] = {"id": private, "type": "P", "delete_at": 0}
        self.members[private] = [OTHER, OWNER, BOT]
        self.posts[ROOT] = post(private)
        incoming = event(self.posts[ROOT], "P")
        self.assertIsNone(await self.mm._posted(incoming))
        self.assertEqual(await mm._posted(incoming), Post(ROOT, private, ROOT, "hello", True))
        self.me["id"] = OTHER
        self.assertFalse(await mm.validate_room(private, ROOT))
        with self.assertRaises(RuntimeError):
            await mm.announce(private, ROOT, "受付")
        self.assertFalse(self.sent)

    async def test_room_template_is_a_snapshot_with_no_posts_or_auto_enrolment(self):
        self.mm._rooms.clear()
        row = await self.mm.describe_room(ROOM)
        self.assertEqual(
            row, {"channel_id": ROOM, "type": "G", "members": sorted([OWNER, BOT, OTHER])}
        )
        self.assertFalse(self.sent)
        self.assertIsNone(await self.mm._posted(event(post())))
        self.channels[ROOM]["type"] = "P"
        self.assertEqual((await self.mm.describe_room(ROOM))["type"], "P")

    async def test_do_not_export_public_or_incomplete_rooms(self):
        for kind, members in [
            ("D", [OWNER, BOT]),
            ("O", [OWNER, BOT, OTHER]),
            ("G", [OWNER, OTHER]),
            ("G", [BOT, OTHER]),
            ("G", [OWNER, OWNER, BOT]),
            ("G", [OWNER, BOT, OTHER, "bad"]),
            ("P", [OWNER, BOT, *[f"{i:026d}" for i in range(63)]]),
        ]:
            with self.subTest(kind=kind, members=len(members)):
                self.channels[ROOM]["type"] = kind
                self.members[ROOM] = members
                with self.assertRaises(ValueError):
                    await self.mm.describe_room(ROOM)
        with self.assertRaises(ValueError):
            await self.mm.describe_room("../users/me")
        self.assertFalse(self.sent)

    async def test_room_limit(self):
        members = frozenset([OWNER, BOT] + [f"{i:026d}" for i in range(63)])
        with self.assertRaises(ValueError):
            Mattermost("https://example.test", OWNER, "secret", rooms={ROOM: ("G", members)})

    async def test_recheck(self):
        await self.mm._login()
        self.assertTrue(await self.mm.validate_room(ROOM, ROOT))
        for change in (
            {"edit_at": 1},
            {"delete_at": 1},
            {"user_id": BOT},
            {"props": {"from_webhook": True}},
            {"channel_id": DM},
            {"id": REPLY},
        ):
            self.posts[ROOT] = post(**change)
            self.assertFalse(await self.mm.validate_room(ROOM, ROOT))
            self.assertIsNone(await self.mm._posted(event(self.posts[REPLY])))
        self.posts[ROOT] = post()
        self.assertIsNone(await self.mm._posted(event(post(message="changed"))))
        for users in ([OWNER, BOT], [OWNER, BOT, OTHER, OTHER], [OWNER, BOT, ROOT]):
            self.members[ROOM] = users
            with self.assertRaises(RuntimeError):
                await self.mm.announce(ROOM, ROOT, "受付")
        self.assertFalse(self.sent)
        self.members[ROOM] = [OWNER, BOT, OTHER]
        for change in ({"id": DM}, {"type": "O"}, {"delete_at": 1}):
            self.channels[ROOM] = dict({"id": ROOM, "type": "G", "delete_at": 0}, **change)
            self.assertFalse(await self.mm.validate_room(ROOM, ROOT))

    async def test_button_props_keep_private_ids_out_of_room(self):
        await self.mm.open_topic("案件")
        await self.mm.send(DM, TOPIC, "報告", origin=(ROOM, ROOT))
        self.assertEqual(self.sent[-1]["props"], {"ghostco_room": ROOM, "ghostco_root": ROOT})
        await self.mm.announce(ROOM, ROOT, "受付", owner_entry=True)
        self.assertEqual(self.sent[-1]["props"], {"ghostco_owner": OWNER})
        self.assertNotIn(DM, str(self.sent[-1]))
        self.assertNotIn(TOPIC, str(self.sent[-1]))
        with self.assertRaises(ValueError):
            await self.mm.send(DM, TOPIC, "報告", origin=(DM, ROOT))
        with self.assertRaises(ValueError):
            await self.mm.send(DM, TOPIC, "報告", origin=(ROOM, "bad"))

    async def test_discussion_label_is_separate_from_a_literal_answer(self):
        await self.mm.contribute(ROOM, ROOT, "Dev", "試作を提案します。", discussion=True)
        self.assertEqual(self.sent[-1]["props"], {"ghostco_role": "Dev", "ghostco_discussion": "1"})
        await self.mm.contribute(ROOM, ROOT, "Dev", "若葉会議室", discussion=False)
        self.assertEqual(self.sent[-1]["message"], "若葉会議室")
        self.assertEqual(self.sent[-1]["props"], {"ghostco_role": "Dev"})

    async def test_discussion_citation_serializes_selected_revision_without_private_fields(self):
        citation = Revision(
            "1" * 32,
            ROOM,
            "展示会",
            "要件.md",
            OWNER,
            "2" * 64,
            2,
            128,
            123,
        )
        await self.mm.contribute(
            ROOM,
            ROOT,
            "Research",
            "資料の事実を確認します。",
            discussion=True,
            citation=citation,
        )

        self.assertEqual(self.sent[-1]["channel_id"], ROOM)
        self.assertEqual(self.sent[-1]["root_id"], ROOT)
        self.assertEqual(
            self.sent[-1]["props"],
            {
                "ghostco_role": "Research",
                "ghostco_discussion": "1",
                "ghostco_citation": json.dumps(
                    {
                        "id": citation.id,
                        "case": citation.case,
                        "name": citation.name,
                        "version": citation.version,
                        "author": citation.author,
                    },
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
            },
        )
        self.assertNotIn("digest", self.sent[-1]["props"]["ghostco_citation"])
        self.assertNotIn("size", self.sent[-1]["props"]["ghostco_citation"])
        self.assertNotIn("created", self.sent[-1]["props"]["ghostco_citation"])
        self.assertNotIn(DM, str(self.sent[-1]))

    async def test_discussion_citation_rejects_private_foreign_or_malformed_revision(self):
        citation = Revision(
            "1" * 32,
            ROOM,
            "展示会",
            "要件.md",
            OWNER,
            "2" * 64,
            2,
            128,
            123,
        )
        cases = (
            ("not a discussion", citation, False),
            ("private room", replace(citation, channel=DM, name="private.txt"), True),
            ("foreign room", replace(citation, channel="f" * 26), True),
            ("malformed revision", replace(citation, id="broken"), True),
            ("invalid author", replace(citation, author="bad"), True),
            ("invalid name", replace(citation, name="../copy.md"), True),
            ("invalid version", replace(citation, version=True), True),
        )
        for label, item, discussion in cases:
            with self.subTest(label=label):
                before = len(self.sent)
                with self.assertRaises((ValueError, RuntimeError)):
                    await self.mm.contribute(
                        ROOM,
                        ROOT,
                        "Research",
                        "資料の事実を確認します。",
                        discussion=discussion,
                        citation=item,
                    )
                self.assertEqual(len(self.sent), before)

    async def test_workspace_metadata_is_bounded(self):
        from ghostco.names import Names

        await self.mm.announce(
            ROOM, ROOT, "受付", owner_entry=True, state="WAITING", names=Names(QA="ミカ")
        )
        self.assertEqual(
            self.sent[-1]["props"],
            {
                "ghostco_owner": OWNER,
                "ghostco_state": "WAITING",
                "ghostco_people": "リン|シオリ|タクミ|ミカ",
            },
        )
        await self.mm.announce(ROOM, ROOT, "確認中", role="QA")
        self.assertEqual(self.sent[-1]["props"], {"ghostco_role": "QA"})
        for args in (
            {"role": DM},
            {"state": "RUNNING"},
            {"owner_entry": True, "state": TOPIC},
            {"names": Names()},
            {"role": "QA", "owner_entry": True},
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                await self.mm.announce(ROOM, ROOT, "通知", **args)
        self.assertEqual(len(self.sent), 2)

    async def test_topic(self):
        self.assertEqual(await self.mm.open_topic("案件"), (DM, TOPIC))
        reply = self.posts[REPLY] = post(DM, id=REPLY, root_id=TOPIC)
        self.assertEqual(await self.mm._posted(event(reply, "D")), Post(REPLY, DM, TOPIC, "hello"))
        await self.mm.send(DM, TOPIC, "answer", approval=True)
        self.posts[TOPIC] = post(DM, id=TOPIC, user_id=BOT, edit_at=1)
        self.assertIsNone(await self.mm._posted(event(reply, "D")))

    async def test_restore(self):
        await self.mm._login()
        self.posts[TOPIC] = post(DM, id=TOPIC, user_id=BOT)
        reply = self.posts[REPLY] = post(DM, id=REPLY, root_id=TOPIC)
        self.assertIsNone(await self.mm._posted(event(reply, "D")))
        self.mm.trust_topic(DM, TOPIC)
        self.assertIsNotNone(await self.mm._posted(event(reply, "D")))
        self.members[DM].append(OTHER)
        with self.assertRaises(RuntimeError):
            await self.mm.open_topic("private")
        self.assertFalse(self.sent)
