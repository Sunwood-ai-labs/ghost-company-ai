"""Five real owner turns, four DM threads, no approvals or host actions."""

import asyncio
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import traceback
from contextlib import asynccontextmanager, closing
from pathlib import Path

import httpx
from aiohttp import web

from ghostco.mattermost import format_message
from tools.acceptance import require
from tools.lab_inference import DIALOGUE_MODEL as MODEL
from tools.lab_inference import completions, ollama, run_cli
from tools.lab_mattermost import lab
from tools.lab_observe import observe_directory
from tools.lab_speakers import provision
from tools.lab_touch import phone

ASK = "青葉商店の利用開始日は4月17日です。お客様への案内を日付入りの一文で考えて。"
MORE = "念のため、利用開始日はいつだっけ？ 日付だけ教えて。"
OTHER = "朝会は若葉会議室です。会場名だけ短く教えて。"
LIST = "明日の持ち物は名札と筆記用具です。「持ち物」を太字の見出しにして、その下に品名だけを一つずつ箇条書きで伝えて。"
HANDOVER = "明日の来客に備えて、会議室の予約と受付への連絡を引き継ぎます。私がやることを二つ教えてください。"
QUESTIONS = (ASK, MORE, OTHER, LIST, HANDOVER)
FORBIDDEN = re.compile(
    r"`|~~~|DONE|!approve|!reject|[A-Za-z0-9_-]{16,}|J-[a-z0-9]{6,}|^(?: {4}|\t)",
    re.IGNORECASE | re.MULTILINE,
)
DATE = re.compile(r"[4４]\s*月\s*[1１][7７]\s*日")


def dated_sentence(body: str) -> bool:
    """One customer-facing line using the given date, without adding a year."""
    return bool(
        "青葉商店" in body
        and re.fullmatch(r"[^。！？!?\n]+[。！？!?]?", body)
        and re.findall(r"\d+", body) in (["4", "17"], ["４", "１７"])
        and "年" not in body
        and DATE.search(body)
    )


def packing_list(body: str) -> bool:
    lines = [line.rstrip() for line in body.splitlines() if line.strip()]
    return (
        len(lines) == 3
        and lines[0] == "**持ち物**"
        and all(re.fullmatch(r"[-*+] (?:名札|筆記用具)", line) for line in lines[1:])
        and {line[2:] for line in lines[1:]} == {"名札", "筆記用具"}
    )


def handover_list(body: str) -> bool:
    """No format hints in the request. Keep both tasks separate and still pending."""
    lines = [line.rstrip() for line in body.splitlines() if line.strip()]
    if len(lines) != 3 or not re.fullmatch(r"\*\*[^*\n]{1,36}\*\*", lines[0]):
        return False
    if re.search(r"若葉|青葉|持ち物|名札|筆記用具|完了|済み?|しました|しない|不要|[!<>@`]", body):
        return False
    if not all(re.fullmatch(r"[-+*] .+", item) for item in lines[1:]):
        return False
    return sorted(
        ("会議室" in item and "予約" in item, "受付" in item and "連絡" in item)
        for item in lines[1:]
    ) == [(False, True), (True, False)]


def submitted_list(proposal) -> str:
    """Independently derive the expected post from the real, non-executing fields."""
    require(set(proposal) == {"heading", "items"})
    title, values = proposal["heading"], proposal["items"]
    require(isinstance(title, str) and title.strip())
    require(isinstance(values, list) and len(values) == 2)
    require(all(isinstance(v, str) and v.strip() for v in values))
    title = title.strip().strip("*")
    items = [re.sub(r"^(?:[-+*]\s+|[・•]\s*)", "", item.strip()) for item in values]
    require(all("\n" not in v and "\r" not in v for v in [title, *items]))
    return f"**{title}**\n- {items[0]}\n- {items[1]}"


def list_shape(body: str) -> str:
    """Return structural counters only. Do not put chat text in a public job log."""
    lines = [line.rstrip() for line in body.splitlines() if line.strip()]
    return (
        f"lines={len(lines)} bold={int(bool(re.fullmatch(r'[*][*][^*]+[*][*]', lines[0] if lines else '')))} "
        f"markers={sum(line.startswith(('-', '+', '*', '・', '•')) for line in lines[1:])} "
        f"bullets={sum(line.startswith(('- ', '+ ', '* ')) for line in lines[1:])} "
        f"heading={int(bool(lines and lines[0].startswith('#')))}"
    )


def check_history(payload, answers):
    n = len(answers)
    require(n < len(QUESTIONS) and payload["model"] == MODEL)
    messages = payload["messages"]
    turns = [m for m in messages if m["role"] != "system"]
    require(turns[-1] == {"role": "user", "content": QUESTIONS[n]})
    if n >= 3:
        schema = payload["response_format"]["json_schema"]["schema"]
        require(schema["required"] == ["heading", "items"])
        require(set(schema["properties"]) == {"heading", "items"})
        require(not schema["additionalProperties"])
    if n == 1:
        require(len(turns) == 3 and turns[0] == {"role": "user", "content": ASK})
        require(turns[1]["role"] == "assistant")
        previous = turns[1]["content"]
        require(previous == answers[0] or json.loads(previous)["summary"] == answers[0])
    else:
        require(len(turns) == 1)
    if n >= 2:
        body = json.dumps(payload, ensure_ascii=False)
        require(not DATE.search(body))
        require(all(s not in body for s in (ASK, MORE, "青葉商店", *answers)))


@asynccontextmanager
async def observe(base):
    require(re.fullmatch(r"http://127\.0\.0\.1:\d{1,5}/v1", base))
    answers = []
    async with httpx.AsyncClient(timeout=89, trust_env=False) as client:

        async def relay(request):
            try:
                payload = await request.json()
                check_history(payload, answers)
                response = await client.post(base + "/chat/completions", json=payload)
                response.raise_for_status()
                result = response.json()
                require(result["model"] == MODEL)
                message = result["choices"][0]["message"]
                require(message["role"] == "assistant" and not message.get("tool_calls"))
                proposal = json.loads(message["content"])
                require(proposal.get("code") is None)
                if len(answers) >= 3:
                    answer = submitted_list(proposal)
                else:
                    answer = proposal["summary"].strip()
                require(answer and not FORBIDDEN.search(answer))
                answers.append(answer)
                return web.Response(body=response.content, content_type="application/json")
            except Exception as exc:  # noqa: BLE001 - redact HTTP errors
                lines = [
                    f.lineno
                    for f in traceback.extract_tb(exc.__traceback__)
                    if f.filename == __file__
                ]
                print(
                    f"FAIL relay turn={len(answers) + 1} class={type(exc).__name__} lines={lines}",
                    flush=True,
                )
                return web.Response(status=502)

        app = web.Application()
        app.router.add_post("/v1/chat/completions", relay)
        runner = web.AppRunner(app, access_log=None, shutdown_timeout=3)
        await runner.setup()
        try:
            await web.TCPSite(runner, "127.0.0.1", 0).start()
            yield f"http://127.0.0.1:{runner.addresses[0][1]}/v1", answers
        finally:
            await runner.cleanup()


async def capture(mm, root, pair, name):
    async with phone(mm) as ui:
        await ui.open()
        await ui.thread(root)
        if name in {"dialogue-list", "dialogue-handover"}:
            post = pair[-1]
            article = ui.page.locator(
                f'#threadViewerScrollContainer [id$="{post["id"]}"].post-message__text ~ .gc-rich:visible'
            )
            await article.wait_for()
            expected = [line.rstrip() for line in post["message"].splitlines() if line.strip()]
            require(await article.locator("strong").all_inner_texts() == [expected[0][2:-2]])
            items = await article.locator("ul > li").all_inner_texts()
            require(len(items) == 2 and items == [line[2:] for line in expected[1:]])
            require(await article.get_attribute("lang") == "ja")
            require(not await article.locator("a,button,pre,iframe").count())
            require(
                await article.evaluate("""e => {
                const box=e.getBoundingClientRect();
                return box.top>=0 && box.bottom<=innerHeight && box.left>=0 && box.right<=innerWidth+1 &&
                    e.scrollWidth<=e.clientWidth+1 && !e.innerText.includes('**');
            }""")
            )
            await ui.capture(name)
            return
        await ui.visible(pair[-1], pair[-1]["message"])
        require("返信" in await ui.page.locator("body").inner_text())
        for post in pair:
            node = (
                ui.page.locator(f'#threadViewerScrollContainer [id$="{post["id"]}"]')
                .filter(has_text=post["message"])
                .last
            )
            await node.wait_for()
            require(
                await node.evaluate("""el => new Promise(resolve => {
                const observer = new IntersectionObserver(([entry]) => {
                    observer.disconnect();
                    resolve(entry.intersectionRatio >= 0.99);
                });
                observer.observe(el);
            })""")
            )
        await ui.capture(name)


async def dialogue(mm, answers):
    seen = {p["id"] for p in await mm.posts()}
    root = ""
    pairs = []
    lists = []
    for n, text in enumerate(QUESTIONS):
        parent = root if n == 1 else ""
        owner = await mm.post(text, root=parent)
        require(owner["user_id"] == mm.owner and owner["root_id"] == parent)
        require(owner["channel_id"] == mm.dm and owner["message"] == text)
        if n == 0:
            root = owner["id"]
        if n >= 2:
            require(owner["id"] != root)
        async with asyncio.timeout(105):
            for _ in range(205):
                fresh = [
                    p for p in await mm.posts() if p["user_id"] == mm.bot and p["id"] not in seen
                ]
                if fresh:
                    print(
                        f"DM turn={n + 1} posts={len(fresh)} completions={len(answers)}", flush=True
                    )
                    require(len(fresh) == 1 and len(answers) == n + 1)
                    reply = fresh[0]
                    require(
                        reply["root_id"] == (parent or owner["id"]) and reply["channel_id"] == mm.dm
                    )
                    require(not (reply["type"] or reply["delete_at"] or reply["edit_at"]))
                    body = reply["message"]
                    require(len(body) <= 120 and not FORBIDDEN.search(body))
                    quoted = body.strip(" 。.．")
                    print(
                        f"Observed DM {n + 1} raw={len(answers[n])} shown={len(body)} quoted={quoted in answers[n]} date={bool(DATE.search(body))}",
                        flush=True,
                    )
                    if n == 0:
                        require(body == format_message(answers[n]) and DATE.search(body))
                        require(dated_sentence(body))
                    elif n == 1:
                        require(DATE.fullmatch(quoted) and quoted in answers[n])
                    elif n in {3, 4}:
                        check = packing_list if n == 3 else handover_list
                        require(body == answers[n])
                        ok = check(body)
                        lists.append(ok)
                        print(f"List {n + 1} {list_shape(body)} valid={ok}", flush=True)
                        require(
                            reply["props"]["ghostco_kind"] == "answer" and not reply.get("file_ids")
                        )
                    else:
                        require(
                            quoted == "若葉会議室"
                            and quoted in answers[n]
                            and "青葉" not in body
                            and not DATE.search(body)
                        )
                    pairs.append((owner, reply))
                    print(
                        f"Observed delivery turn={n + 1} chars={len(body)} date={bool(DATE.search(body))}",
                        flush=True,
                    )
                    seen.add(reply["id"])
                    break
                await asyncio.sleep(0.5)
            else:
                raise TimeoutError
    require(lists == [True, True])
    if os.getenv("GHOSTCO_SCREEN_DIR"):
        await capture(mm, root, pairs[1], "dialogue-followup")
        await capture(mm, pairs[2][0]["id"], pairs[2], "dialogue-separate")
        await capture(mm, pairs[3][0]["id"], pairs[3], "dialogue-list")
        await capture(mm, pairs[4][0]["id"], pairs[4], "dialogue-handover")
    require(all(p["id"] in seen for p in await mm.posts() if p["user_id"] == mm.bot))


def verify_state(state):
    ledger = state / "data/ledger.sqlite3"
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as db:
        require(db.execute("SELECT count(*) FROM approvals").fetchone() == (0,))
        require(
            db.execute("SELECT state,calls,run_id FROM jobs").fetchall()
            == [("DONE", 1, "")] * len(QUESTIONS)
        )
        require(
            db.execute("SELECT model,outcome FROM model_calls").fetchall()
            == [(MODEL, "success")] * len(QUESTIONS)
        )
    for path in state.rglob("host.sqlite3"):
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            require(db.execute("SELECT count(*) FROM receipts").fetchone() == (0,))


async def run():
    cli = shutil.which("ghostco")
    require(sys.platform == "linux" and cli)
    with tempfile.TemporaryDirectory(prefix="dialogue-") as tmp, ollama(MODEL) as (cid, base):
        folder = Path(tmp).resolve()
        async with lab() as mm, observe(base) as (endpoint, answers):
            await provision(mm)

            async def exercise(instance, work, report):
                with observe_directory(work) as confirm_empty:
                    await dialogue(instance, answers)
                    confirm_empty()
                    require(not list(work.iterdir()))

            await run_cli(mm, folder, cli, endpoint, exercise_dm=exercise, model=MODEL)
            verify_state(folder / "state")
            require(len(answers) == completions(cid) == len(QUESTIONS))
        # Fresh server, accounts, work folder and ledger. Only the model cache is shared.
        from tools import lab_readiness

        await lab_readiness.check(cid, base)
    print(
        f"PASS dialogue model={MODEL} calls={len(QUESTIONS)} markdown=true unprompted_list=true history=true isolated=true approvals=0 executions=0 code_blocks=0"
    )


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except Exception as error:  # noqa: BLE001 - redact CLI errors
        lines = [
            f.lineno for f in traceback.extract_tb(error.__traceback__) if f.filename == __file__
        ]
        raise SystemExit(f"FAIL dialogue {type(error).__name__} at {lines}") from None
