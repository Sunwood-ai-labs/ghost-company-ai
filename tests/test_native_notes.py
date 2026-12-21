"""Scope, lifetimes and visibility of opt-in notes in the native DM bridge."""

import asyncio
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ghostco import native, native_relay
from ghostco.ledger import Scope


class NoteTests(unittest.TestCase):
    def test_no_implicit_target_or_unsafe_markup(self):
        from ghostco.native_notes import parse

        self.assertEqual(
            parse("!ghost remember 会場 星見ホール 3階"), ("remember", "会場", "星見ホール 3階")
        )
        self.assertEqual(parse("!ghost notes"), ("notes", "", ""))
        self.assertEqual(parse("!ghost forget 予定"), ("forget", "予定", ""))
        self.assertEqual(parse("!ghost recall how-to"), ("recall", "how-to", ""))
        for text in (
            "!ghost remember entry",
            "!ghost remember a b\nmore",
            "!ghost remember private:k text",
            "!ghost forget *",
            "!ghost forget abc extra",
            "!ghost recall ../b",
            "!ghost notes role",
            "!ghost remember name " + "a" * 241,
            "!ghost remember x @channel",
            "!ghost remember x !approve 12345678",
            "!ghost remember x <a>",
            "!ghost remember x https://example.com",
            "!ghost remember x `code`",
            "!ghost remember x \u202eexample",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse(text)

    def test_clone_cli_runs_only_in_operator_home(self):
        from ghostco.native import main

        with tempfile.TemporaryDirectory() as d:
            home = Path(d).resolve()
            with (
                patch.dict(os.environ, GHOSTCO_HOME=str(home)),
                patch("ghostco.native.checked", return_value=home),
                patch("ghostco.native.subprocess.run") as mock,
            ):
                mock.return_value.returncode = 0
                self.assertEqual(main(["clone", "first", "second"]), 0)
                self.assertEqual(mock.call_args.args[0][-2:], ["first", "second"])
                self.assertTrue(mock.call_args.args[0][-3].endswith("native_clone.py"))
                self.assertEqual(mock.call_args.kwargs["cwd"], home / "native" / "operator")
                self.assertEqual(
                    mock.call_args.kwargs["env"]["PATH"], mock.call_args.kwargs["env"]["TEMP"]
                )

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_pinned_session_private_notes(self):
        root = native.checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
        with tempfile.TemporaryDirectory(prefix="ghost-notes-") as d:
            home = Path(d).resolve()
            (home / "native").mkdir(mode=0o700)
            shutil.copytree(root, home / "native" / "runtime")
            asyncio.run(self.lifecycle(home))

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_deep_private_session_keeps_history_and_notes(self):
        root = native.checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
        scope = Scope("site", "owner", "channel", "long")
        with tempfile.TemporaryDirectory(prefix="ghost-deep-") as d:
            base = Path(d).resolve()
            padding = max(1, 188 - len(str(native_relay.location(base, scope, "single"))) - 1)
            home = base / "会 話".ljust(padding, "x")
            (home / "native").mkdir(mode=0o700, parents=True)
            shutil.copytree(root, home / "native" / "runtime")
            folder = native_relay.location(home, scope, "single")
            self.assertGreaterEqual(len(str(folder)), 188)
            asyncio.run(self.deep_session(home, scope))
            self.assertTrue((folder / "packages" / "agents" / "single").is_dir())
            self.assertFalse((home / "native" / "operator").exists())

    async def deep_session(self, home, scope):
        seen = []

        async def reply(messages):
            seen.append(messages)
            return "受け取りました"

        async with asyncio.timeout(60):
            await native_relay.turn(home, scope, "single", "最初の質問", reply)
            await native_relay.note(home, scope, "single", "!ghost remember 会場 楓ホール")
            await native_relay.turn(home, scope, "single", "次の質問", reply)
            self.assertEqual(
                await native_relay.note_value(home, scope, "single", "会場"), "楓ホール"
            )
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0], [{"role": "user", "content": "最初の質問"}])
        self.assertEqual(seen[1][0], seen[0][0])
        self.assertEqual(
            seen[1][1], {"role": "assistant", "content": '{"summary": "受け取りました"}'}
        )
        self.assertEqual(seen[1][2:], [{"role": "user", "content": "次の質問"}])

    async def lifecycle(self, home):
        scope = Scope("site", "owner", "channel", "one")
        other = Scope("site", "owner", "channel", "two")

        async def note(text, where=scope):
            return (await native_relay.note(home, where, "single", text)).ja

        async with asyncio.timeout(66):
            self.assertIn("保存", await note("!ghost remember 会場 星見ホール"))
            self.assertIn("会場", await note("!ghost notes"))
            self.assertNotIn("星見ホール", await note("!ghost notes"))
            self.assertIn("星見ホール", await note("!ghost recall 会場"))
            self.assertNotIn("星見ホール", await note("!ghost recall 会場", other))
            self.assertIn("登録済み", await note("!ghost remember 会場 別の会場"))
            self.assertIn("星見ホール", await note("!ghost recall 会場"))

            async def read(where):
                return await native_relay.note_value(home, where, "single", "会場")

            self.assertEqual(await read(scope), "星見ホール")
            self.assertIsNone(await read(other))

            async def answer(messages):
                self.assertEqual(messages, [{"role": "user", "content": "質問"}])
                return "回答"

            self.assertEqual(await native_relay.turn(home, scope, "single", "質問", answer), "回答")
            self.assertIn("削除しました", await note("!ghost forget 会場"))
            self.assertIsNone(await read(scope))
            self.assertIn("見つかりません", await note("!ghost recall 会場"))
            self.assertIn("見つかりません", await note("!ghost forget 会場"))
            self.assertFalse((home / "native" / "operator").exists())
