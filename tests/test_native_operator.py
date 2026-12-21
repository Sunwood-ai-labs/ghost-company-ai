"""Use the operator's actual CLI with a disposable copy of the verified runtime."""

import asyncio
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from ghostco import native


@unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
class OperatorTests(unittest.IsolatedAsyncioTestCase):
    async def test_operator(self):
        source = native.checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
        with tempfile.TemporaryDirectory() as scratch:
            tmp = Path(scratch).resolve()
            env = native.environment(tmp / "desktop")
            home = tmp / "company"
            home.mkdir(mode=0o700)
            (home / "native").mkdir(mode=0o700)
            shutil.copytree(source, home / "native/runtime")
            env.update(
                GHOSTCO_HOME=str(home),
                PYTHONPATH=str(Path(native.__file__).resolve().parents[1]),
                PATH=env["TEMP"],
            )
            operator = home / "native/operator"
            fixture = str(Path(__file__).resolve().with_name("test_native_clone.py"))

            async def launch(*args):
                return await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-B",
                    "-m",
                    "ghostco",
                    "native",
                    *args,
                    env=env,
                    cwd=tmp,
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )

            async def run(*args, success=True):
                child = await launch(*args)
                try:
                    out, err = await asyncio.wait_for(child.communicate(), 20)
                finally:
                    if child.returncode is None:
                        child.kill()
                        await asyncio.wait_for(child.wait(), 5)
                self.assertNotIn(b"synthetic-token", out + err)
                self.assertNotIn(b"Traceback", err)
                self.assertEqual(child.returncode, 0 if success else 1, args[0])
                return out.decode("utf-8").strip()

            self.assertEqual(await run("check"), native.INFO)
            self.assertEqual(await run("console", "status"), "stopped")
            self.assertFalse(operator.exists())
            await run("script", fixture, "seed")
            await run("clone", "src", "dst")
            await run("clone", "src", "dst", success=False)
            await run("script", fixture, "check")
            for namespace in ("ghost", "agent"):
                listing = await run("run", namespace, "list")
                self.assertIn("src", listing)
                self.assertIn("dst", listing)
            address = operator / "harness/host/host.json"
            self.assertFalse(address.exists())
            host = await launch("console", "serve", "--idle-seconds", "30")
            try:
                row = json.loads(await asyncio.wait_for(host.stdout.readline(), 15))
                self.assertRegex(row["host"], r"^http://127\.0\.0\.1:[0-9]+$")
                self.assertNotIn("token", row)
                status = json.loads(await run("console", "status"))
                self.assertEqual(status["pid"], row["pid"])
                self.assertEqual(status["idle_limit"], 30)
                self.assertNotIn("token", status)
                await run("console", "serve", "--idle-seconds", "10", success=False)
                await run("clone", "src", "busy", success=False)
                self.assertFalse((operator / "packages/agents/busy").exists())
            finally:
                if address.is_file():
                    await run("console", "stop")
                self.assertEqual(await asyncio.wait_for(host.wait(), 39), 0)
            self.assertEqual(await run("console", "status"), "stopped")
            self.assertFalse(address.exists())
            self.assertEqual(await run("check"), native.INFO)
            self.assertFalse((home / "data").exists())
