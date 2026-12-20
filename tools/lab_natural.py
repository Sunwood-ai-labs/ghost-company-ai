"""An ordinary Japanese request with no owner-supplied source in a disposable DM."""

import ast
import asyncio
import re
import shutil
import sys
import tempfile
import traceback
from pathlib import Path

from ghostco.host import IMAGE
from tools.acceptance import require
from tools.drive_evidence import approval_files, checked_vote, record
from tools.lab_inference import MODEL, completions, ollama, phase, run_cli, verify_receipt
from tools.lab_mattermost import docker, lab
from tools.lab_observe import observe_directory
from tools.lab_touch import phone

REQUEST = "hello.txt に「テスト」とだけ書いてください。UTF-8、末尾の改行なし。ファイルを1件作ったら作業を終え、結果を報告してください。"


def _programs(filename, value):
    """An allowlist of concrete test programs. No evaluation of model output here."""
    for encoding in ("", ", encoding='utf-8'", ", encoding='utf8'", ", encoding='UTF-8'"):
        for mode in ("w", "x"):
            for variable in ("f", "file", "out"):
                yield f"with open({filename!r}, '{mode}'{encoding}) as {variable}:\n    {variable}.write({value!r})"
            yield f"open({filename!r}, '{mode}'{encoding}).write({value!r})"
        yield f"from pathlib import Path\nPath({filename!r}).write_text({value!r}{encoding})"
        yield f"import pathlib\npathlib.Path({filename!r}).write_text({value!r}{encoding})"


def _allowed(filename, value):
    return frozenset(ast.dump(ast.parse(source)) for source in _programs(filename, value))


ALLOWED = _allowed("hello.txt", "テスト")
CREW_ALLOWED = _allowed("timeout.txt", "30")


async def vote_for(mm, post, *, crew: bool = False) -> str:
    proposed, _ = await approval_files(mm, post)
    ticket = await checked_vote(mm, post, proposed)
    require(len(proposed) <= 240 and "#" not in proposed and "\x00" not in proposed)
    # Reject encoding directives, extra effects, changed literals and unexpected syntax.
    require(ast.dump(ast.parse(proposed)) in (CREW_ALLOWED if crew else ALLOWED))
    return ticket


async def exercise(mm, work, report):
    async with phone(mm) as ui:
        await ui.open()
        await _send(mm, work, report, ui)


async def _send(mm, work, report, ui):
    observed = {p["id"] for p in await mm.posts()}
    with observe_directory(work) as confirm_empty:
        root = await ui.send(REQUEST)
        approved = progressed = False
        async with asyncio.timeout(220):
            for _ in range(420):
                for post in reversed(await mm.posts()):
                    if post["user_id"] != mm.bot or post["id"] in observed:
                        continue
                    require(
                        post["channel_id"] == mm.dm
                        and post["root_id"] == root
                        and not post["type"]
                        and not post["edit_at"]
                        and not post["delete_at"]
                    )
                    observed.add(post["id"])
                    message = post["message"]
                    require("```" not in message and not message.startswith("受付　"))
                    kind = post["props"].get("ghostco_kind")
                    if kind == "approval":
                        require(message.startswith("承認待ち　Dev "))
                        require(not approved and not list(work.iterdir()))
                        ticket = await vote_for(mm, post)
                        confirm_empty()
                        report["exact_code"] = approved = True
                        phase("allowlisted model program and zero preapproval file events")
                        await ui.thread(root)
                        confirm_empty()
                        await ui.vote(root, post, ticket)
                    elif kind == "progress":
                        require(approved and not progressed and post["props"].get("ghostco_drive"))
                        body = await record(mm, post)
                        require(body != message and body.startswith("Dev　プログラムの結果 DONE"))
                        progressed = True
                    else:
                        require(kind == "result" and post["props"].get("ghostco_drive"))
                        body = await record(mm, post)
                        state = re.match(r"^(FAILED|CANCELLED|UNKNOWN|EXPIRED|DONE)　J-", body)
                        require(state)
                        report["terminal"] = state[1]
                        require(
                            message
                            == (
                                "作業が完了しました。"
                                if state[1] == "DONE"
                                else "作業を終了しました。"
                            )
                        )
                        require(approved and progressed and state[1] == "DONE")
                        await ui.visible(post, message)
                        target = work / "hello.txt"
                        require(
                            list(work.iterdir()) == [target]
                            and target.is_file()
                            and not target.is_symlink()
                            and target.stat().st_nlink == 1
                            and target.read_bytes() == "テスト".encode()
                        )
                        return
                await asyncio.sleep(0.5)
    raise TimeoutError


async def main():
    cli = shutil.which("ghostco")
    require(sys.platform == "linux" and cli)
    docker("pull", IMAGE, timeout=180)
    with tempfile.TemporaryDirectory(prefix="natural-") as tmp, ollama() as (cid, endpoint):
        folder = Path(tmp).resolve()
        async with lab() as mm:
            await run_cli(mm, folder, cli, endpoint, exercise_dm=exercise)
            verify_receipt(folder / "state")
            require(completions(cid) == 2)
    print(
        f"PASS {MODEL} touch=390x844 natural_language=true owner_code=false model_calls=2 "
        "preapproval_events=0 host_done=1 files=1 content_matches=true cleanup=true"
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as error:  # noqa: BLE001 - redact chat and service diagnostics
        lines = [
            (Path(frame.filename).name, frame.lineno)
            for frame in traceback.extract_tb(error.__traceback__)
            if Path(frame.filename).name in {"lab_natural.py", "lab_touch.py"}
        ]
        raise SystemExit(f"FAIL natural {type(error).__name__} at {lines}") from None
