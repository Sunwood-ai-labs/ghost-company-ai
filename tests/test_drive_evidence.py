"""Offline contract tests. Only HTTP is replaced. No legacy prompt reconstruction."""

import asyncio
import hashlib
import json
from pathlib import Path
from unittest import IsolatedAsyncioTestCase

import httpx

from ghostco import drive
from ghostco.drive import DriveError
from ghostco.mattermost import format_message
from ghostco.names import DEFAULT_NAMES
from tools.drive_evidence import approval_files, document, review_choice
from tools.lab_mattermost import Lab


class EvidenceTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        client = httpx.AsyncClient(transport=httpx.MockTransport(self.handle))
        self.addAsyncCleanup(client.aclose)
        self.mm = Lab(
            site="https://lab.invalid",
            client=client,
            owner="o" * 26,
            admin="owner-session",
            bot="b" * 26,
            token="bot-session",
            dm="d" * 26,
            foreign="f" * 26,
        )
        self.calls = []
        self.rows = []
        self.data = {}
        self.refs = []
        self.post = {
            "channel_id": self.mm.dm,
            "user_id": self.mm.bot,
            "message": format_message(DEFAULT_NAMES.approval("Dev")),
            "props": {},
        }
        self.add("Dev.py", Path(drive.__file__).read_bytes())
        self.add("Dev-実行条件.txt", Path(__file__).read_bytes())

    def add(self, name, data):
        key = f"{len(self.rows) + 1:032x}"
        self.data[key] = data
        ref = {"id": key, "name": name, "version": 1}
        self.refs.append(ref)
        self.rows.insert(
            0,
            dict(
                **ref,
                channel=self.mm.dm,
                case="案件",
                author=self.mm.bot,
                digest=hashlib.sha256(data).hexdigest(),
                size=len(data),
                created=123,
            ),
        )
        self.post["props"]["ghostco_drive"] = json.dumps(self.refs)

    def handle(self, req):
        self.assertEqual(req.method, "GET")
        self.assertEqual(req.headers["authorization"], "Bearer owner-session")
        path = "/plugins/ai.sunwood.ghost-company/drive/" + self.mm.dm
        self.calls.append(req.url.path)
        if req.url.path == path:
            return httpx.Response(200, json=self.rows)
        key = req.url.path.removeprefix(path + "/")
        return httpx.Response(200, content=self.data[key])

    async def test_order_and_verbatim_text(self):
        async with asyncio.timeout(2):
            result = await approval_files(self.mm, self.post)
        self.assertEqual(tuple(text.encode() for text in result), tuple(self.data.values()))
        self.assertEqual(len(self.calls), 3)

    async def test_one_to_four_and_index(self):
        self.add("三.bin", b"\xff")
        self.add("四.bin", b"\x00")
        for n in range(1, 5):
            self.post["props"]["ghostco_drive"] = json.dumps(self.refs[:n])
            row, content = await document(self.mm, self.post, n - 1)
            self.assertEqual(row.id, self.refs[n - 1]["id"])
            self.assertEqual(content, self.data[row.id])
        for index in (-1, True, 4):
            with self.assertRaises(DriveError):
                await document(self.mm, self.post, index)

    async def test_dm_and_attachment_guards(self):
        for change in (
            {"user_id": self.mm.owner},
            {"channel_id": self.mm.foreign},
            {"edit_at": 1},
            {"delete_at": 1},
            {"file_ids": ["file"]},
            {"metadata": {"files": [{}]}},
            *(
                {"props": {**self.post["props"], key: value}}
                for key, value in (
                    ("attachments", [{}]),
                    ("ghostco_reader", self.mm.foreign),
                    ("from_webhook", True),
                )
            ),
        ):
            with self.assertRaises(DriveError):
                await document(self.mm, self.post | change)
        self.assertFalse(self.calls)

    async def test_invalid_refs(self):
        first, second = self.refs
        for refs in (
            [],
            self.refs * 3,
            [first, first],
            [second, first],
            [first],
            [first | {"version": True}, second],
            [first | {"version": 2}, second],
            [first | {"name": second["name"]}, second],
            [first | {"id": "e" * 32}, second],
        ):
            self.post["props"]["ghostco_drive"] = json.dumps(refs)
            with self.assertRaises(DriveError):
                await approval_files(self.mm, self.post)
        for raw in (self.refs, "null", "[", '[{"id":"a","id":"b"}]'):
            self.post["props"]["ghostco_drive"] = raw
            with self.assertRaises(DriveError):
                await document(self.mm, self.post)

    async def test_mismatched_pair_and_hash(self):
        terms = self.rows[0]
        for change in (
            {"channel": self.mm.foreign},
            {"author": self.mm.owner},
            {"case": "別案件"},
            {"version": 2},
            {"size": 1},
            {"digest": "0" * 64},
        ):
            self.rows[0] = terms | change
            with self.assertRaises(DriveError):
                await approval_files(self.mm, self.post)
        self.rows[0] = terms
        key = terms["id"]
        self.data[key] = bytes(len(self.data[key]))
        with self.assertRaises(DriveError):
            await approval_files(self.mm, self.post)

    async def test_source_disclosure(self):
        key = self.refs[0]["id"]
        raw = self.data[key].splitlines()[0]
        self.data[key] = raw
        self.rows[1].update(size=len(raw), digest=hashlib.sha256(raw).hexdigest())
        for message in (raw.decode(), json.dumps(raw.decode())):
            with self.assertRaises(DriveError):
                await approval_files(self.mm, self.post | {"message": message})

    async def test_wrong_role_and_invalid_text(self):
        self.refs[1]["name"] = self.rows[0]["name"] = "QA-実行条件.txt"
        self.post["props"]["ghostco_drive"] = json.dumps(self.refs)
        with self.assertRaises(DriveError):
            await approval_files(self.mm, self.post)
        self.refs[1]["name"] = self.rows[0]["name"] = "Dev-実行条件.txt"
        self.post["props"]["ghostco_drive"] = json.dumps(self.refs)
        data = b"\xff"
        self.data[self.rows[0]["id"]] = data
        self.rows[0].update(size=len(data), digest=hashlib.sha256(data).hexdigest())
        with self.assertRaises(DriveError):
            await approval_files(self.mm, self.post)

    def prepare_vote(self, role="Dev", terms="隔離環境で実行"):
        self.rows.clear()
        self.refs.clear()
        self.data.clear()
        source = 'print("確認用の処理")\r\n'
        self.add(f"{role}.py", source.encode())
        self.add(f"{role}-実行条件.txt", terms.encode())
        self.post["props"]["ghostco_kind"] = "approval"
        self.post["message"] = f"承認待ち　{role} 内容確認\n!approve 1234abcd\n!reject 1234abcd"
        return source

    async def test_checked_vote_exact_source_and_ticket(self):
        from tools.drive_evidence import checked_vote

        for role in ("Dev", "QA"):
            source = self.prepare_vote(role)
            self.assertEqual(await checked_vote(self.mm, self.post, source), "1234abcd")
            with self.assertRaises(DriveError):
                await checked_vote(self.mm, self.post, source.replace("\r\n", "\n"))

    async def test_checked_vote_rejects_wrong_evidence(self):
        from tools.drive_evidence import checked_vote

        source = self.prepare_vote()
        props = self.post["props"]
        first, second = self.refs
        for change in (
            {"user_id": self.mm.foreign},
            {"channel_id": self.mm.foreign},
            {"props": props | {"ghostco_owner": self.mm.foreign}},
            {"props": props | {"ghostco_kind": "result"}},
            {"props": props | {"ghostco_drive": json.dumps([second, first])}},
            {"props": props | {"ghostco_drive": json.dumps([first, second | {"version": 2}])}},
        ):
            with self.subTest(change=change), self.assertRaises(DriveError):
                await checked_vote(self.mm, self.post | change, source)

    async def test_checked_vote_rejects_bad_commands_and_disclosure(self):
        from tools.drive_evidence import checked_vote

        source = self.prepare_vote()
        message = self.post["message"]
        for text in (
            message.replace("!reject 1234abcd", "!reject abcdef12"),
            message.replace("1234abcd", "1234ABCd"),
            message.replace("Dev ", "Other "),
            message + "\n続き",
            message.replace("内容確認", "!approve 1234abcd"),
            message.replace("内容確認", "語句\n!reject 1234abcd"),
            message.replace("内容確認", "```"),
            message.replace("内容確認", source.strip()),
            message.replace("内容確認", json.dumps(source)),
            message.replace("内容確認", "隔離環境で実行"),
        ):
            with self.subTest(text=text), self.assertRaises(DriveError):
                await checked_vote(self.mm, self.post | {"message": text}, source)
        source = self.prepare_vote(terms="確認番号 1234abcd")
        with self.assertRaises(DriveError):
            await checked_vote(self.mm, self.post, source)

    async def test_record_short_answer_and_required_files(self):
        from tools.drive_evidence import record

        for props in ({}, {"ghostco_kind": "answer"}):
            post = self.post | {"message": "了解", "props": props}
            self.assertEqual(await record(self.mm, post), "了解")
        for kind in ("approval", "result", "unknown"):
            with self.assertRaises(DriveError):
                await record(self.mm, self.post | {"props": {"ghostco_kind": kind}})
        self.assertFalse(self.calls)

    async def test_record_does_not_trust_unverified_shortcuts(self):
        from tools.drive_evidence import record

        props = {"ghostco_kind": "answer", "ghostco_reader": self.mm.owner}
        post = self.post | {"message": "了解", "props": props}
        for change in (
            {"user_id": self.mm.foreign},
            {"channel_id": self.mm.foreign},
            {"props": props | {"ghostco_reader": self.mm.foreign}},
            {"message": "長" * 601},
            {"message": "!approve 1234abcd"},
            {"file_ids": ["file"]},
        ):
            with self.subTest(change=change), self.assertRaises(DriveError):
                await record(self.mm, post | change)

    async def test_vote_rejects_different_authorized_role(self):
        from tools.drive_evidence import checked_vote

        source = self.prepare_vote()
        self.post["message"] = self.post["message"].replace("Dev ", "QA ")
        with self.assertRaises(DriveError):
            await checked_vote(self.mm, self.post, source)

    async def test_record_reads_first_posted_revision(self):
        from tools.drive_evidence import record

        source = self.prepare_vote()
        self.post["message"] = "結果を確認"
        props = self.post["props"]
        for kind in ("result", "progress", "status", "review", "decision", "usage", "details"):
            props["ghostco_kind"] = kind
            self.assertEqual(await record(self.mm, self.post), source)
        props["ghostco_drive"] = json.dumps(self.refs[::-1])
        self.assertEqual(await record(self.mm, self.post), "隔離環境で実行")

    async def test_record_rejects_wrong_post_and_exposed_details(self):
        from tools.drive_evidence import record

        source = self.prepare_vote()
        self.post["message"] = "結果を確認"
        props = self.post["props"]
        props["ghostco_kind"] = "result"
        for change in (
            {"user_id": self.mm.foreign},
            {"channel_id": self.mm.foreign},
            {"props": props | {"ghostco_reader": self.mm.foreign}},
            {"props": props | {"ghostco_kind": "approval"}},
            {"props": props | {"ghostco_kind": "answer"}},
            {"message": source},
            {"message": "結果\n```python"},
            {"message": "結果\n│ ログ"},
            {"message": "J-" + "a" * 32},
            {"message": "署名 " + "b" * 64},
        ):
            with self.subTest(change=change), self.assertRaises(DriveError):
                await record(self.mm, self.post | change)
        self.rows[1]["version"] = 2
        with self.assertRaises(DriveError):
            await record(self.mm, self.post)


class ReviewReplyTests(IsolatedAsyncioTestCase):
    def test_only_the_unquoted_footer_can_supply_a_choice(self):
        patch = "P" + "3" * 63
        token = "R-01AC-233D"
        group = f"提出版 {patch}\n採用　!adopt {token}\n見送り　!decline {token}\n再修正　!revise {token}"
        fake = "│ " + group.replace("\n", "\n│ ").replace(token, "R-A123-1234")
        self.assertEqual(review_choice(fake + "\n" + group, patch), token)
        for text in [
            fake,
            group + "\n" + group,
            group.replace(token, "R-0000-0000", 1),
            group.replace(patch, "P" + "e" * 63),
            group.replace(token, patch),
        ]:
            with self.subTest(text=text), self.assertRaises(DriveError):
                review_choice(text, patch)
