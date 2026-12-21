"""Deterministic demo. No user or model supplied program reaches the local test host."""

import asyncio
import re
import tempfile
from pathlib import Path

from .config import Settings
from .host import Host
from .ledger import Ledger, Scope
from .mattermost import Post
from .model import Proposal
from .router import Router

_CODE = 'from pathlib import Path\nPath("hello.txt").write_text("テスト", encoding="utf-8")'


class Script:
    async def propose(self, instructions, messages, *, after_success=False):
        if len(messages) == 1 and not after_success:
            return Proposal("hello.txt にテストと書きます。", _CODE)
        return Proposal("hello.txt を作成しました。")


class Console:
    def __init__(self):
        self.approval = asyncio.Future()

    async def send(self, channel, root, text, *, approval=False):
        if (channel, root) != ("demo", "root"):
            raise RuntimeError("返信先が変わりました。")
        print(text)
        if approval:
            self.approval.set_result(re.search(r"!approve ([0-9a-f]{8})", text)[1])


async def demo(output: Path | None = None):
    print("デモ　DMとモデルは模擬。固定コードをローカルで実行し、実ファイルを検査します。")
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder) / "home"
        work = output.absolute() if output else Path(folder) / "work"
        work.mkdir(mode=0o700, exist_ok=False)
        settings = Settings(home, work, "demo", "owner", "")
        host = Host(home / "host", unsafe_local=True)
        ledger = Ledger(settings.ledger)
        console = Console()
        router = Router(settings, ledger, host, Script(), console)
        try:
            async with asyncio.timeout(15):
                post = Post("root", "demo", "root", "hello.txt にテストと書いて")
                await router.handle(post)
                task = router.active.task
                await asyncio.wait((task, console.approval), return_when=asyncio.FIRST_COMPLETED)
                if task.done():
                    await task
                    raise RuntimeError("デモの承認依頼が届く前に処理が終了しました。")
                token = console.approval.result()
                if list(work.iterdir()):
                    raise RuntimeError("承認前にファイルが存在します。")
                print("確認　承認前のファイルは0件。デモ用の承認を送ります。")
                await router.handle(Post("vote", "demo", "root", "!approve " + token))
                await task
                await router.handle(post)
                await router.handle(Post("status", "demo", "root", "!status"))
                job = ledger.latest(Scope("demo", "owner", "demo", "root"))
                if (
                    router.active
                    or job.state != "DONE"
                    or len(list(work.iterdir())) != 1
                    or (work / "hello.txt").read_bytes() != "テスト".encode()
                ):
                    raise RuntimeError("デモの実行結果が一致しません。")
                print("確認　承認後のファイルは1件。内容一致。再配送での追加実行は0件。")
        finally:
            await router.close()
            host.close()
