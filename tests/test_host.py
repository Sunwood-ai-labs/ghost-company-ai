import asyncio
import os
import tempfile
import unittest
from contextlib import suppress
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from ghostco.host import IMAGE, OUTPUT_LIMIT, PYTEST_IMAGE, Host, _container


class HostTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.work = self.root / "work"
        self.work.mkdir()
        self.home = self.root / "home"
        self.host = self.make_host()

    def make_host(self, unsafe=True):
        host = Host(self.home, unsafe_local=unsafe)
        self.addCleanup(host.close)
        return host

    def request(self, code, **kwargs):
        return self.host.prepare(self.work, code, "synthetic-context", **kwargs)

    async def test_tamper(self):
        for key, value in {
            "run_id": "x",
            "request_id": "x",
            "context": "other",
            "code": "open('bad','a')",
            "readonly": True,
            "digest": "other",
            "workspace": self.root,
        }.items():
            with self.subTest(key=key):
                req = self.request("open('bad','w')")
                result = await self.host.execute(replace(req, **{key: value}), 3)
                self.assertEqual(result.state, "FAILED")
        self.assertFalse((self.work / "bad").exists())

    async def test_receipt_and_replay(self):
        req = self.request("open('written','a').write('1'); print('秘密の出力')")
        results = await asyncio.gather(self.host.execute(req, 3), self.host.execute(req, 3))
        self.assertCountEqual([r.state for r in results], ["DONE", "FAILED"])
        self.assertEqual((self.work / "written").read_text(), "1")
        self.assertIn("秘密の出力", results[0].output)
        self.assertEqual((await self.host.stop(req.run_id)).state, "DONE")
        other = self.make_host()
        receipt = other.lookup(req.run_id)
        self.assertEqual(receipt.state, "DONE")
        self.assertEqual(receipt.output, "")
        self.assertIn("追加 written", receipt.changes)
        self.assertEqual((await other.execute(req, 2)).state, "FAILED")
        for path in self.home.iterdir():
            data = path.read_bytes()
            for private in ("秘密の出力", req.code, req.context):
                self.assertNotIn(private.encode(), data)

    async def test_pending_stop_and_unknown(self):
        req = self.request("raise Exception")
        for _ in range(2):
            self.assertEqual((await self.host.stop(req.run_id)).state, "CANCELLED")
        self.assertEqual((await self.host.execute(req, 1)).state, "FAILED")
        self.assertIsNone(self.host.lookup("absent"))
        self.assertEqual((await self.host.stop("absent")).state, "UNKNOWN")

    async def test_stop_process_tree_after_write(self):
        ready = asyncio.Event()

        async def connected(reader, writer):
            ready.set()
            with suppress(ConnectionResetError):
                await reader.read()
            writer.close()
            with suppress(ConnectionResetError):
                await writer.wait_closed()
            closed.set()

        closed = asyncio.Event()
        async with await asyncio.start_server(connected, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            child = f"import socket,time; s=socket.create_connection(('127.0.0.1',{port})); time.sleep(8)"
            req = self.request(
                "import subprocess,sys,time\nopen('kept','w').close()\n"
                f"subprocess.Popen([sys.executable,'-c',{child!r}])\ntime.sleep(8)"
            )
            task = asyncio.create_task(self.host.execute(req, 6))
            try:
                await asyncio.wait_for(ready.wait(), 3)
                self.assertEqual(self.make_host().lookup(req.run_id).state, "UNKNOWN")
            finally:
                result = await self.host.stop(req.run_id)
            self.assertEqual(result.state, "CANCELLED")
            await asyncio.wait_for(closed.wait(), 2)
            self.assertEqual(await task, result)
            self.assertTrue((self.work / "kept").exists())
            self.assertIn("追加 kept", result.changes)
            self.assertEqual((await self.host.stop(req.run_id)).state, "CANCELLED")

    async def test_bounded_output_environment_timeout(self):
        with patch.dict(os.environ, {"PRIVATE_TEST_KEY": "private-value"}):
            req = self.request(
                "import os; assert 'PRIVATE_TEST_KEY' not in os.environ; print('z'*1000000)"
            )
            result = await self.host.execute(req, 3)
        self.assertEqual(result.state, "DONE")
        self.assertLess(len(result.output), OUTPUT_LIMIT + 40)
        self.assertIn("省略", result.output)
        self.assertEqual(result.changes, "変更0件")
        result = await self.host.execute(self.request("import time; time.sleep(5)"), 0.3)
        self.assertEqual(result.state, "FAILED")

    async def test_changes_and_failure(self):
        for name in ("a", "b", "preexisting"):
            (self.work / name).write_text("base")
        req = self.request(
            "import os; os.remove('a'); open('b','w').write('edit')\n"
            "for i in range(19): open(f'c{i:02}','w').close()"
        )
        result = await self.host.execute(req, 3)
        self.assertIn("削除 a\n変更 b", result.changes)
        self.assertIn("残り1件", result.changes)
        self.assertNotIn("c18", result.changes)
        self.assertNotIn("preexisting", result.changes)
        self.assertNotIn(str(self.work), result.changes)
        with patch("ghostco.host._snapshot", return_value=None):
            result = await self.host.execute(self.request("pass"), 3)
        self.assertIn("未確認", result.changes)

    async def test_default_never_falls_back(self):
        host = self.make_host(False)
        req = host.prepare(self.work, "open('bad','w')", "scope")
        with patch("ghostco.host.shutil.which", return_value=None):
            self.assertEqual((await host.execute(req, 3)).state, "FAILED")
        qa = self.request("open('bad','w')", readonly=True)
        self.assertEqual((await self.host.execute(qa, 3)).state, "FAILED")
        self.assertFalse((self.work / "bad").exists())
        args = _container(qa)
        self.assertIn("--read-only", args)
        self.assertIn("--network=none", args)
        self.assertEqual(args.count("--mount"), 1)
        self.assertTrue(args[args.index("--mount") + 1].endswith(",readonly"))

    @unittest.skipUnless(os.getenv("GHOSTCO_TEST_DOCKER") == "1", "requires local Docker image")
    async def test_live_container(self):
        host = self.make_host(False)
        self.work.chmod(0o777)
        for readonly in (False, True):
            code = """
from pathlib import Path
import os
assert os.getuid() == 65534
assert set(os.listdir('/sys/class/net')) == {'lo'}
assert os.statvfs('/').f_flag & os.ST_RDONLY
assert not Path('/var/run/docker.sock').exists()
assert 'PRIVATE_TEST_KEY' not in os.environ
try:
    Path('probe').write_text('ok')
except PermissionError:
    print('readonly')
except OSError as exc:
    assert exc.errno == 30
    print('readonly')
else:
    print('writable')
"""
            req = host.prepare(self.work, code, "scope", readonly=readonly)
            with patch.dict(os.environ, {"PRIVATE_TEST_KEY": "private-value"}):
                result = await host.execute(req, 10)
            self.assertEqual(result.state, "DONE", result.output)
            self.assertEqual(result.output.strip(), "readonly" if readonly else "writable")
            self.assertEqual((self.work / "probe").read_text(), "ok")

    async def test_disconnect_preserves_unknown(self):
        host = self.make_host(False)
        req = host.prepare(self.work, "pass", "scope")
        with (
            patch("ghostco.host.shutil.which", return_value="docker"),
            patch("ghostco.host._docker", side_effect=["a" * 64, "a" * 64]),
            patch.object(host, "_launch", side_effect=ConnectionError),
        ):
            result = await host.execute(req, 3)
        self.assertEqual(result.state, "UNKNOWN")
        self.assertEqual((await host.stop(req.run_id)).state, "UNKNOWN")
        self.assertEqual(self.make_host().lookup(req.run_id).state, "UNKNOWN")
        self.assertEqual((await host.execute(req, 3)).state, "FAILED")

    async def test_runtime_selection_is_fixed_for_each_request(self):
        with self.assertRaises(ValueError):
            Host(self.home, image="custom:untrusted")
        host = Host(self.home, image=PYTEST_IMAGE)
        self.addCleanup(host.close)
        request = host.prepare(self.work, "pass", "owner")
        command = _container(request)
        self.assertIn(PYTEST_IMAGE, command)
        self.assertIn("--network=none", command)
        self.assertIn("--tmpfs", command)
        self.assertIn("--read-only", command)
        self.assertEqual((await host.execute(replace(request, image=IMAGE), 4)).state, "FAILED")
        self.assertIsNone(host.lookup(request.run_id))

    @unittest.skipUnless(
        os.getenv("GHOSTCO_TEST_PYTEST") == "1", "requires the pytest runtime image"
    )
    async def test_live_read_only_pytest(self):
        host = Host(self.home, image=PYTEST_IMAGE)
        self.addCleanup(host.close)
        self.work.chmod(0o755)
        check = self.work / "test_scratch.py"
        check.write_text(
            "def test_scratch(tmp_path):\n    (tmp_path / 'proof').write_text('ok')\n",
            encoding="utf8",
        )
        check.chmod(0o644)
        code = "import pytest\nraise SystemExit(pytest.main(['-q', '-p', 'no:cacheprovider', 'test_scratch.py']))"
        req = host.prepare(self.work, code, "QA", readonly=True)
        result = await host.execute(req, 30)
        self.assertEqual(result.state, "DONE", result.output)
        self.assertIn("1 passed", result.output)
        self.assertEqual(result.changes, "変更0件")
        self.assertEqual(list(self.work.iterdir()), [check])

    async def test_refresh_requires_an_exact_exited_container_and_never_replays(self):
        host = self.make_host(False)
        cid = "b" * 64
        req = host.prepare(self.work, "pass", "scope")
        with (
            patch("ghostco.host.shutil.which", return_value="docker"),
            patch("ghostco.host._docker", side_effect=[cid, ConnectionError()]),
            patch.object(host, "_launch", side_effect=ConnectionError),
        ):
            self.assertEqual((await host.execute(req, 2)).state, "UNKNOWN")
        restarted = self.make_host(False)
        name = "/ghostco-" + req.run_id
        for status in [
            ConnectionError(),
            "c" * 64 + f" {name} exited 0",
            f"{cid} /other exited 0",
            f"{cid} {name} running 0",
            f"{cid} {name} exited -1",
            f"{cid} {name} exited 256",
            f"{cid} {name} exited 0 extra",
            f"{cid} {name} created 0",
        ]:
            with (
                patch("ghostco.host.shutil.which", return_value="docker"),
                patch("ghostco.host._docker", side_effect=[status]) as engine,
            ):
                self.assertEqual((await restarted.refresh(req.run_id)).state, "UNKNOWN")
                self.assertEqual(engine.await_args.args[1], "inspect")
                self.assertEqual(engine.await_args.args[-1], cid)
                engine.assert_awaited_once()
        with (
            patch("ghostco.host.shutil.which", return_value="docker"),
            patch("ghostco.host._docker", return_value=f"{cid} {name} exited 1") as engine,
        ):
            self.assertEqual((await restarted.refresh(req.run_id)).state, "FAILED")
            self.assertEqual((await restarted.refresh(req.run_id)).state, "FAILED")
            self.assertIsNone(await restarted.refresh("0" * 32))
            engine.assert_awaited_once()
        self.assertEqual((await restarted.execute(req, 3)).state, "FAILED")
        self.assertFalse(any(self.work.iterdir()))
