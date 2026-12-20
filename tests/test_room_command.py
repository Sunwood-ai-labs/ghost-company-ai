"""The local room helper only produces a candidate, never a grant."""

import asyncio
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from ghostco import cli
from ghostco.config import Settings
from ghostco.ledger import Ledger
from ghostco.office import Office


class RoomCommand(unittest.TestCase):
    def test_candidate_review_and_exclusive_write(self):
        owner, channel, bot = (c * 26 for c in "ocb")
        row = {"type": "P", "channel_id": channel, "members": [owner, bot]}
        with tempfile.TemporaryDirectory() as base:
            folder = Path(base)
            work = folder / "work"
            work.mkdir()
            settings = Settings(folder / "home", work, "lab", owner, "fixture-only")
            destination = folder / "rooms.json"
            with (
                patch.object(cli, "Mattermost") as create,
                contextlib.redirect_stdout(io.StringIO()) as output,
            ):
                transport = create.return_value
                transport.describe_room = AsyncMock(return_value=row)
                transport.close = AsyncMock()
                asyncio.run(cli.room_template(settings, channel, None))
                self.assertEqual(json.loads(output.getvalue()), {"rooms": [row]})
                asyncio.run(cli.room_template(settings, channel, destination))
                self.assertNotIn("fixture-only", output.getvalue())
                self.assertNotIn("fixture-only", destination.read_text())
                office = Office.load(destination, Ledger(settings.ledger), "lab", owner)
                self.assertEqual(office.rooms[channel], ("P", frozenset([owner, bot])))
                for path in (work / "rooms.json", destination):
                    with self.assertRaises(ValueError):
                        asyncio.run(cli.room_template(settings, channel, path))
                self.assertEqual(transport.close.await_count, 2)
                self.assertFalse(list(work.iterdir()))
                transport.serve.assert_not_called()
                transport.send.assert_not_called()

    def test_failed_lookup_never_writes_a_grant(self):
        with tempfile.TemporaryDirectory() as base, patch.object(cli, "Mattermost") as create:
            folder = Path(base)
            cfg = Settings(folder / "home", folder / "work", "lab", "o" * 26, "fixture-only")
            dest = folder / "rooms.json"
            transport = create.return_value
            transport.describe_room = AsyncMock(side_effect=RuntimeError("offline"))
            transport.close = AsyncMock()
            with self.assertRaises(RuntimeError):
                asyncio.run(cli.room_template(cfg, "c" * 26, dest))
            self.assertFalse(dest.exists())
            transport.close.assert_awaited_once()
