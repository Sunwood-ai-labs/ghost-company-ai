"""Exercise the same router and CLI used by the Mattermost receiver."""

import asyncio
import json
import os
import subprocess
import sys
from unittest.mock import patch

from ghostco import harnesses
from ghostco.config import Settings
from ghostco.host import Host
from ghostco.ledger import Ledger, Scope
from ghostco.mattermost import Post
from ghostco.router import Router

OPEN = "opencode/zero"
GLM = "zai/glm-5.4"
SPEC = {
    "version": 1,
    "instances": {"free": OPEN, "pro": GLM},
    "default": "free",
    "roles": {"dev": "pro"},
}


class DM:
    def __init__(self):
        self.sent = []

    async def send(self, channel, root, text, **kwargs):
        self.sent.append((root, text))


def invoke(home, *args):
    return subprocess.run(
        [sys.executable, "-m", "ghostco", "harness", *args],
        env={**os.environ, "GHOSTCO_HOME": str(home)},
        check=False,
        capture_output=True,
        text=True,
        encoding="utf8",
        timeout=8,
    )


def test_cli(tmp_path):
    config = tmp_path / "connections.json"
    config.write_text(json.dumps(SPEC))
    home = tmp_path / "home"
    p = invoke(home, "install", str(config))
    assert p.returncode == 0, p.stderr
    assert "dev" in p.stdout and GLM in p.stdout
    assert invoke(home, "install", str(config)).returncode != 0
    p = invoke(home, "set", "research", "pro")
    assert p.returncode == 0
    assert invoke(home, "set", "dev", "https://evil.invalid").returncode != 0
    assert harnesses.Registry.load(home).label("research") == GLM
    assert "qa" in invoke(home, "show").stdout


def response(model, answer="ok"):
    return {
        "model": model,
        "usage": {"prompt_tokens": 11, "completion_tokens": 2},
        "choices": [{"message": {"content": json.dumps({"summary": answer})}}],
    }


def test_dm_map_and_parallel_calls(tmp_path):
    async def run():
        home = tmp_path / "home"
        workspace = tmp_path / "work"
        workspace.mkdir()
        settings = Settings(home, workspace, "site", "owner", "")
        harnesses.install(home, SPEC)
        registry = harnesses.Registry.load(home)
        ledger = Ledger(settings.ledger)
        host = Host(home / "host", unsafe_local=True)
        dm = DM()
        router = Router(settings, ledger, host, None, dm, harnesses=registry)
        calls = []
        seen = asyncio.Event()

        async def call(model, messages):
            calls.append((model, str(messages)))
            if len(calls) >= 3:
                seen.set()
            await asyncio.wait_for(seen.wait(), 2)
            return response(model)

        async def api(provider, name, messages):
            assert provider == "zai"
            return await call(name, messages)

        async def send(pid, text, root=None):
            await router.handle(Post(pid, "dm", root or pid, text))
            if router.active:
                await asyncio.wait_for(router.active.task, 5)

        try:
            with patch("ghostco.glm_api.complete", api), patch("ghostco.opencode.complete", call):
                await send("one", "!models")
                assert "タクミ" in dm.sent[-1][1] and GLM in dm.sent[-1][1]
                await send("two", "!models set dev not-connected")
                assert registry.label("dev") == GLM and calls == []
                await send("three", "!consult test")
                assert sorted(m for m, _ in calls) == ["glm-5.4", OPEN, OPEN]
                assert len([c for c in calls if "test" in c[1]]) == 3
                job = ledger.latest(Scope("site", "owner", "dm", "three"))
                assert job.state == "DONE"
                assert {r["role"]: r["model"] for r in ledger.call_history(job.job_id)[1]} == {
                    "research": OPEN,
                    "dev": GLM,
                    "qa": OPEN,
                }
                await send("four", "!usage", "three")
                assert OPEN in dm.sent[-1][1] and GLM in dm.sent[-1][1]
                await send("five", "private A")
                await send("six", "!models set single pro")
                assert registry.label("single") == GLM
                await send("six", "!models set single free")
                assert registry.label("single") == GLM
                await send("seven", "continue", "five")
                assert calls[-1][0] == OPEN
                await send("eight", "new thread")
                assert calls[-1][0] == "glm-5.4"
                assert "private A" not in calls[-1][1]
        finally:
            await router.close()
            host.close()

    asyncio.run(run())
