import asyncio
import base64
import hashlib
import json

import httpx
import pytest

from ghostco import records
from ghostco.drive import Drive, DriveError

CHANNEL = "a" * 26
BOT = "b" * 26
OTHER = "c" * 26
FOLDER = "G-EEEE-EEEE"
CODE = "# 非公開\r\nprint('hello')\r\n"
TERMS = "  作業は一度だけ。\n"


class Store:
    def __init__(self):
        self.rows = []
        self.data = {}
        self.posts = 0
        self.conflict = 0

    def handle(self, req):
        key = req.url.path.rsplit("/", 1)[1]
        if req.method == "GET":
            if key == CHANNEL:
                return httpx.Response(200, json=self.rows)
            return httpx.Response(200, content=self.data[key])
        assert key == CHANNEL
        self.posts += 1
        obj = json.loads(req.content)
        version = sum(
            row["case"] == obj["case"] and row["name"] == obj["name"] for row in self.rows
        )
        if self.posts == self.conflict or obj["expected"] != version:
            return httpx.Response(409, text=TERMS)
        raw = base64.b64decode(obj["content"], validate=True)
        rid = f"{self.posts:032x}"
        row = {
            "id": rid,
            "channel": CHANNEL,
            "case": obj["case"],
            "name": obj["name"],
            "author": BOT,
            "version": version + 1,
            "digest": hashlib.sha256(raw).hexdigest(),
            "size": len(raw),
            "created": self.posts,
        }
        self.data[rid] = raw
        self.rows.insert(0, row)
        return httpx.Response(201, json=row)


def exercise(operation):
    async def run():
        store = Store()
        async with httpx.AsyncClient(transport=httpx.MockTransport(store.handle)) as client:
            drive = Drive(client, "https://mm.example", "secret", BOT)
            await operation(store, drive, client)

    asyncio.run(run())


def save(drive, terms=TERMS):
    return records.save_approval(drive, CHANNEL, FOLDER, "担当", CODE, terms)


def test_exact_bytes_and_replacement():
    async def run(store, drive, client):
        proof = await save(drive)
        assert isinstance(proof.revisions, tuple)
        code, terms = proof.revisions
        assert code.name.endswith(".py") and terms.name.endswith("条件.txt")
        assert store.data == {code.id: CODE.encode(), terms.id: TERMS.encode()}
        assert all(s not in repr(proof) for s in (code.id, code.digest, BOT, FOLDER, "非公開"))
        await proof.verify(drive, CHANNEL)
        second = await save(drive)
        assert [r.version for r in second.revisions] == [2, 2]
        await second.verify(drive, CHANNEL)
        with pytest.raises(DriveError):
            await proof.verify(drive, CHANNEL)

    exercise(run)


@pytest.mark.parametrize(
    "change",
    [
        "bytes",
        "id",
        "author",
        "created",
        "missing",
        "duplicate",
        "channel",
        "site",
        "bot",
        "version",
    ],
)
def test_changed_proof(change):
    async def run(store, drive, client):
        proof = await save(drive)
        row = store.rows[0]
        channel = CHANNEL
        if change == "bytes":
            store.data[row["id"]] = b"x" * row["size"]
        elif change == "missing":
            store.rows.pop()
        elif change == "duplicate":
            store.rows.append(dict(row, id="d" * 32))
        elif change == "channel":
            channel = OTHER
        elif change == "site":
            drive = Drive(client, "https://other.example", "secret", BOT)
        elif change == "bot":
            drive = Drive(client, "https://mm.example", "other", OTHER)
        else:
            row[change] = {"id": "f" * 32, "author": OTHER, "created": 9, "version": 2}[change]
        with pytest.raises(DriveError) as error:
            await proof.verify(drive, channel)
        assert all(s not in str(error.value) for s in (BOT, FOLDER, row["id"], "非公開"))

    exercise(run)


def test_document_ownership_and_other_folder():
    async def run(store, drive, client):
        name = "資料.txt"
        for version in (1, 2):
            item = await records.save_document(drive, CHANNEL, FOLDER, name, TERMS)
            assert item.version == version and store.data[item.id] == TERMS.encode()
        store.rows[0]["author"] = OTHER
        with pytest.raises(DriveError):
            await records.save_document(drive, CHANNEL, FOLDER, name, TERMS)
        assert store.posts == 2
        assert (await records.save_document(drive, CHANNEL, "別件", name, TERMS)).version == 1

    exercise(run)


def test_foreign_terms_block_both_writes():
    async def run(store, drive, client):
        await save(drive)
        store.rows[0]["author"] = OTHER
        with pytest.raises(DriveError):
            await save(drive)
        assert store.posts == 2

    exercise(run)


def test_conflict_does_not_retry_or_issue_proof():
    async def run(store, drive, client):
        store.conflict = 2
        with pytest.raises(DriveError) as error:
            await save(drive)
        assert TERMS not in str(error.value)
        assert store.posts == 2 and len(store.rows) == 1

    exercise(run)


@pytest.mark.parametrize("terms", ["", "\ud800", "!approve deadbeef", "承認番号：deadbeef"])
def test_invalid_terms_no_write(terms):
    async def run(store, drive, client):
        with pytest.raises(DriveError):
            await save(drive, terms)
        assert store.posts == 0

    exercise(run)
