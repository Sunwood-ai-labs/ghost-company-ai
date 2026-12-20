"""Synthetic Claude CLI receipts and mocked pipes only."""

import asyncio
import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from ghostco import claude_glm as driver

MODEL = "glm-5.4"
KEY = "synthetic-token-123"
MESSAGES = [{"role": "user", "content": "合成入力"}]
STATS = {"inputTokens": 7, "outputTokens": 4, "cacheReadInputTokens": 2}


def receipt(**changes):
    data = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "stop_reason": "end_turn",
        "result": "合成結果",
        "num_turns": 1,
        "modelUsage": {MODEL: STATS},
    }
    return json.dumps({**data, **changes}).encode()


def process(raw):
    proc = Mock(returncode=0, wait=AsyncMock(return_value=0))
    proc.stdin.drain = AsyncMock()
    proc.stdout = asyncio.StreamReader()
    proc.stdout.feed_data(raw)
    proc.stdout.feed_eof()
    return proc


class TestClaudeGLM(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "ZAI_CODING_API_KEY": KEY,
                    "ANTHROPIC_API_KEY": "other",
                    "CLAUDE_CODE_OAUTH_TOKEN": "other",
                    "OPENAI_API_KEY": "other",
                    "NODE_OPTIONS": "other",
                    "ANTHROPIC_BASE_URL": "other",
                },
            )
        )
        self.launch = self.enterContext(patch.object(asyncio, "create_subprocess_exec"))
        self.enterContext(patch.object(driver, "_binary", return_value="synthetic.exe"))

    def test_native_empty_subagent_counters(self):
        counters = {
            "spawned": 0,
            "requested": {"foreground": 0, "background": 0, "unset": 0},
            "by_type": {},
            "refused": {"depth_limit": 0, "concurrency_limit": 0, "budget": 0},
            "killed": {"parent": 0, "user": 0, "system": 0},
        }
        data = receipt(subagent_stats=counters, terminal_reason="completed", safety_stops=0)
        self.assertEqual(driver._parse(data, MODEL, KEY)["model"], MODEL)
        for invalid in (1, True, None, "0", [], {"nested": 1}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                driver._parse(
                    receipt(subagent_stats={"requested": {"foreground": invalid}}), MODEL, KEY
                )

    def test_native_incomplete_routes_are_rejected(self):
        for fields in (
            {"terminal_reason": "cancelled"},
            {"safety_stops": 1},
            {"queued_turn_count": 1},
            {"api_error_status": 429},
            {"modelUsage": {MODEL: {**STATS, "canonicalModel": "another"}}},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                driver._parse(receipt(**fields), MODEL, KEY)

    async def test_isolation(self):
        proc = process(receipt())
        self.launch.return_value = proc
        answer = await driver.complete(MODEL, MESSAGES)
        self.assertEqual(
            answer,
            {
                "model": MODEL,
                "usage": {"prompt_tokens": 9, "completion_tokens": 4},
                "choices": [{"finish_reason": "stop", "message": {"content": "合成結果"}}],
            },
        )
        args, kw = self.launch.call_args
        env = kw["env"]
        self.assertEqual(env["ANTHROPIC_AUTH_TOKEN"], KEY)
        self.assertEqual(env["ANTHROPIC_API_KEY"], KEY)
        self.assertEqual(env["ANTHROPIC_BASE_URL"], "https://api.z.ai/api/anthropic")
        self.assertNotIn("other", env.values())
        self.assertNotIn("ZAI_CODING_API_KEY", env)
        self.assertFalse(kw.get("shell"))
        self.assertEqual(kw["stderr"], subprocess.DEVNULL)
        self.assertFalse(Path(env["HOME"]).exists())
        self.assertFalse(kw["cwd"].exists())
        self.assertEqual(args[args.index("--tools") + 1], "")
        for flag in (
            "--bare",
            "--safe-mode",
            "--restricted",
            "--strict-mcp-config",
            "--no-session-persistence",
            "--disable-slash-commands",
        ):
            self.assertIn(flag, args)
        self.assertNotIn(KEY, str(args))
        self.assertNotIn("合成入力", str(args))
        self.assertEqual(json.loads(proc.stdin.write.call_args.args[0]), MESSAGES)
        self.launch.assert_awaited_once()

    async def test_invalid_input(self):
        for model, messages in [
            ("opus", MESSAGES),
            ("glm-5.4 --arg", MESSAGES),
            (MODEL, []),
            (MODEL, [{"role": "user", "content": KEY}]),
        ]:
            with self.assertRaises(ValueError):
                await driver.complete(model, messages)
        del os.environ["ZAI_CODING_API_KEY"]
        with self.assertRaises(ValueError):
            await driver.complete(MODEL, MESSAGES)
        self.launch.assert_not_called()

    async def test_reject_invalid_receipts(self):
        for raw in (
            b"invalid",
            b"x" * (driver._LIMIT + 1),
            receipt(result=KEY),
            receipt(modelUsage={}),
            receipt(modelUsage={"GLM-5.4": STATS}),
            receipt(modelUsage={MODEL: STATS, "opus": STATS}),
            receipt(modelUsage={MODEL: dict(STATS, inputTokens=True)}),
            receipt(modelUsage={MODEL: dict(STATS, webSearchRequests=1)}),
            receipt(usage={"server_tool_use": {"web_fetch_requests": 1}}),
            receipt(tool_calls=[{}]),
            receipt(extra={"toolUse": [{"type": "tool_use"}]}),
            receipt(extra=float("nan")),
            receipt(permission_denials=[{}]),
            receipt(stop_reason="tool_use"),
            receipt(num_turns=2),
            receipt(result=" "),
            receipt(is_error=True),
            receipt().replace(b'"result":', b'"result":"x","result":'),
        ):
            self.launch.return_value = process(raw)
            with self.assertRaisesRegex(ValueError, "^Claude GLM request failed$") as err:
                await driver.complete(MODEL, MESSAGES)
            self.assertIsNone(err.exception.__context__)

    async def test_timeout_and_cancel(self):
        for cancel in (False, True):
            proc = process(b"")
            proc.returncode = None
            started = asyncio.Event()

            async def block(started=started):
                started.set()
                await asyncio.Future()

            proc.stdin.drain.side_effect = block
            self.launch.return_value = proc
            with patch.object(driver, "_TIMEOUT", 1 if cancel else 0.05):
                task = asyncio.create_task(driver.complete(MODEL, MESSAGES))
                await asyncio.wait_for(started.wait(), 1)
                if cancel:
                    task.cancel()
                with self.assertRaises(asyncio.CancelledError if cancel else ValueError):
                    await task
            proc.kill.assert_called_once()
            proc.wait.assert_awaited_once()

    async def test_nonzero_no_retry(self):
        proc = process(receipt())
        proc.wait.return_value = 1
        self.launch.return_value = proc
        with self.assertRaises(ValueError):
            await driver.complete(MODEL, MESSAGES)
        self.launch.assert_awaited_once()
