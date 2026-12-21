"""Research-side API. Only fixed profile IDs cross the broker boundary."""

import asyncio
import os
from collections.abc import Awaitable, Callable
from pathlib import Path

from ..briefs import Brief
from . import broker, visits
from .engine import URLS, BrowserError, Engine, Observation, Selection, require


class Browser:
    def __init__(self, home: Path):
        self._local = Engine(home)
        self._uid = os.environ.get("GHOSTCO_BROWSER_UID", "")

    def _request(self, op: str, selection: Selection) -> str:
        require(self._uid.isdecimal())
        return broker.request(int(self._uid), op, selection)

    def select(self, profile_id: str) -> Selection:
        if profile_id.startswith("public "):
            return visits.register(self._local, profile_id[7:])
        require(profile_id in URLS)
        if profile_id == "public":
            revision = self._local.policy(profile_id).revision
        else:
            revision = self._request("select", Selection(profile_id, ""))
        return Selection(profile_id, revision)

    async def _run(self, selection: Selection, op: str) -> str | Observation:
        if selection.profile_id != "public":
            return await asyncio.to_thread(self._request, op, selection)
        if op == "validate":
            self._local.validate(selection, True)
            return ""
        return await self._local.inspect(selection, op == "read")

    async def check(self, selection: Selection) -> str | Brief:
        if isinstance(selection, visits.Registered):
            return await visits.visit(self._local, selection, 0, read=False)
        await self._run(selection, "check")
        return "登録ページを確認しました。"

    async def ask(
        self,
        selection: Selection,
        question: str,
        answer: Callable[[str, str], Awaitable[str]],
        *,
        include_source: bool = True,
    ) -> str:
        if isinstance(selection, visits.Registered):
            index, question = visits.parse(question, selection.source)
            body = await visits.visit(self._local, selection, index, read=True)
            visits.validate(self._local, selection, True)
        else:
            body = await self._run(selection, "read")
            await self._run(selection, "validate")
        result = await answer(question, body.body if isinstance(body, Observation) else body)
        if isinstance(selection, visits.Registered):
            visits.validate(self._local, selection, True)
        else:
            await self._run(selection, "validate")
        # The page heading and location belong in the owner's report only.
        if include_source and isinstance(body, Observation):
            return body.report(result, question)
        return result


def panel(
    home: Path, port: int = 8765, research_uid: int | None = None, *, plain: bool = False
) -> None:
    from .management import run

    run(home, port, research_uid, plain=plain)


__all__ = ["Browser", "BrowserError", "Selection", "panel"]
