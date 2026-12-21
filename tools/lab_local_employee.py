"""Opt-in disposable owner DM through the real OpenCode and local Ollama."""

import asyncio
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from ghostco import briefs, cli, harnesses
from ghostco.config import Settings
from ghostco.ledger import Ledger, Scope
from ghostco.model import ModelConfig
from ghostco.names import DEFAULT_NAMES
from tools.acceptance import require
from tools.drive_evidence import record

_ORIGIN = r"http://127\.0\.0\.1:[1-9][0-9]{0,4}"
_KEY = "GHOSTCO_OPENCODE_OLLAMA"


@contextmanager
def _setting(key, value):
    previous = os.environ.get(key)
    os.environ[key] = value
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = previous


async def _ask(mm, text, seconds):
    post = await mm.post(text)
    require(post["channel_id"] == mm.dm and post["user_id"] == mm.owner)
    require(post["message"] == text and not post["root_id"] and post["id"])
    root = post["id"]
    async with asyncio.timeout(seconds):
        for _ in range(seconds * 2):
            replies = [p for p in await mm.posts() if p["root_id"] == root]
            if replies:
                require(len(replies) == 1)
                reply = replies[0]
                require(reply["channel_id"] == mm.dm and reply["user_id"] == mm.bot)
                require(not (reply["type"] or reply["delete_at"] or reply["edit_at"]))
                return root, reply
            await asyncio.sleep(0.5)
    raise TimeoutError


def _verify(settings, answer, target):
    scope = Scope(settings.site, settings.owner, answer["channel_id"], answer["root_id"])
    job = Ledger(settings.ledger).latest(scope)
    require(job and job.state == "DONE")
    with closing(sqlite3.connect(settings.ledger.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        require(
            db.execute("SELECT job_id,state,calls,run_id FROM jobs").fetchall()
            == [(job.job_id, "DONE", 1, "")]
        )
        require(
            db.execute("SELECT job_id,role,model,outcome FROM model_calls").fetchall()
            == [(job.job_id, "single", target, "success")]
        )
        require(db.execute("SELECT count(*) FROM approvals").fetchone() == (0,))
    host = settings.home / "host/host.sqlite3"
    with closing(sqlite3.connect(host.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        require(db.execute("SELECT count(*) FROM receipts").fetchone() == (0,))
    require(not any(settings.workspace.iterdir()))


async def _check_brief(mm, post, expected):
    props = post["props"]
    require(props["ghostco_reader"] == mm.owner and props["ghostco_brief"] == expected.layout)
    lang = props["ghostco_lang"]
    require(lang in ("ja", "en"))
    require((post["message"], props["ghostco_alt"]) == expected.localize(lang))
    require(bool(props.get("ghostco_drive")) == bool(expected.document))
    require(await record(mm, post) == (expected.document or post["message"]))


async def _check_thread(page, root, reply, saved_ja):
    """Check both messages in one layout pass, without scrolling between assertions."""
    from playwright.async_api import expect

    panel = page.locator("#threadViewerScrollContainer:visible")
    await expect(panel).to_have_count(1, timeout=5000)
    cases = [(reply["id"], reply["message"], None)]
    if saved_ja:
        command = "!models set single local"
        cases = [(root, command, command), (reply["id"], saved_ja, "!models")]
    for pid, _, token in cases:
        require(re.fullmatch("[a-z0-9]{26}", pid))
        selector = f'[id$="{pid}"].post-message__text'
        if token == "!models":
            selector += " ~ .gc-rich.gc-brief.gc-saved"
        body = panel.locator(selector + ":visible")
        await expect(body).to_be_visible(timeout=5000)
        if token:
            await expect(body.locator("strong.gc-chat-command")).to_be_visible(timeout=5000)
    await page.evaluate("document.fonts.ready.then(() => true)")
    require(
        await panel.evaluate(
            r"""(panel, cases) => {
                const controls = 'button,a,[role="button"],[role="link"],[onclick]';
                const clear = color => color === 'transparent' || /^rgba\(.*?,\s*0\)$/.test(color);
                function fits(rect, body, el) {
                    const box = body.getBoundingClientRect();
                    if (rect.width <= 0 || rect.height <= 0 || rect.left < 0 ||
                        rect.right > innerWidth || rect.top < 0 || rect.bottom > innerHeight ||
                        rect.left < box.left - 1 || rect.right > box.right + 1) return false;
                    for (let p = el; p; p = p.parentElement) {
                        const css = getComputedStyle(p);
                        const bounds = p.getBoundingClientRect();
                        if (css.visibility !== 'visible' || Number(css.opacity) === 0 ||
                            (p === el && css.userSelect === 'none') ||
                            (css.overflowX !== 'visible' &&
                             (rect.left < bounds.left - 1 || rect.right > bounds.right + 1)) ||
                            (css.overflowY !== 'visible' &&
                             (rect.top < bounds.top - 1 || rect.bottom > bounds.bottom + 1)))
                            return false;
                    }
                    return el.contains(document.elementFromPoint(
                        rect.left + rect.width / 2, rect.top + rect.height / 2));
                }
                if (innerWidth !== 390 || document.documentElement.scrollWidth > innerWidth + 1 ||
                    panel.scrollWidth > panel.clientWidth + 1) return false;
                return cases.every(([pid, original, token]) => {
                    const base = '[id$="' + pid + '"].post-message__text';
                    const richReply = token === '!models';
                    const nodes = panel.querySelectorAll(base + (richReply ? ' ~ .gc-rich.gc-brief.gc-saved' : ''));
                    if (nodes.length !== 1 || richReply && panel.querySelector(base).checkVisibility()) return false;
                    const body = nodes[0];
                    if (body.scrollWidth > body.clientWidth + 1) return false;
                    if (token === '!models') {
                        const rich = body;
                        const plain = original.replace(/^- /gm, '').replace(/\*\*|`/g, '');
                        const compact = text => text.replace(/\s/g, '');
                        const headings = [...rich.querySelectorAll('strong:not(.gc-chat-command)')];
                        const ids = [...rich.querySelectorAll('code')];
                        const matches = (nodes, regex) => {
                            const values = [...original.matchAll(regex)].map(m => m[1]);
                            return nodes.length === values.length &&
                                nodes.every((el, i) => el.textContent === values[i]);
                        };
                        if (compact(body.innerText) !== compact(plain) ||
                            compact(body.textContent) !== compact(plain) ||
                            !matches(headings, /\*\*([^*]+)\*\*/g) ||
                            !matches(ids, /`([^`!]+)`/g) || ids.length !== 2 ||
                            rich.scrollWidth > rich.clientWidth + 1) return false;
                        const selection = getSelection();
                        const select = el => {
                            const range = document.createRange();
                            range.selectNodeContents(el);
                            selection.removeAllRanges();
                            selection.addRange(range);
                            return selection.toString();
                        };
                        try {
                            if (compact(select(rich)) !== compact(plain) ||
                                !ids.every(el => select(el) === el.textContent)) return false;
                        } finally {
                            selection.removeAllRanges();
                        }
                    } else {
                        const copy = body.cloneNode(true);
                        copy.querySelectorAll('br').forEach(br => br.replaceWith('\n'));
                        const visible = text => text.replace(/[ \t]+/g, ' ').replace(/\n+$/, '');
                        if (copy.textContent !== original ||
                            visible(body.innerText) !== visible(original)) return false;
                    }
                    const marks = body.querySelectorAll('.gc-chat-command');
                    if (marks.length !== Number(token !== null)) return false;
                    const mark = marks[0];
                    if (token) {
                        if (!mark.matches('strong.gc-chat-command') ||
                            mark.textContent !== token || mark.innerText !== token ||
                            mark.closest(controls) || mark.querySelector(controls)) return false;
                        const css = getComputedStyle(mark);
                        if (!css.display.startsWith('inline') || !(Number(css.fontWeight) >= 600) ||
                            clear(css.backgroundColor) || !mark.getClientRects().length ||
                            !Array.from(mark.getClientRects()).every(r => fits(r, body, mark)))
                            return false;
                    }
                    const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
                    const range = document.createRange();
                    let wrapped = false;
                    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
                        if (!node.data.trim()) continue;
                        const el = node.parentElement;
                        const css = getComputedStyle(el);
                        if (clear(css.color) || clear(css.webkitTextFillColor) ||
                            parseFloat(css.fontSize) < 12) return false;
                        range.selectNodeContents(node);
                        const rects = Array.from(range.getClientRects()).filter(r => r.width > 0);
                        if (new Set(rects.map(r => r.top)).size > 1) wrapped = true;
                        if (!rects.length || !rects.every(r => fits(r, body, el))) return false;
                    }
                    return token !== '!models' || wrapped;
                });
            }""",
            cases,
        )
    )


async def _capture(mm, root, reply, word, name, saved_ja=None):
    if not os.getenv("GHOSTCO_SCREEN_DIR"):
        return
    from tools.lab_touch import phone

    async with phone(mm) as ui:
        await ui.open()
        await ui.thread(root)
        if saved_ja:
            saved = ui.page.locator("#threadViewerScrollContainer .gc-saved:visible")
            await saved.wait_for()
            await saved.scroll_into_view_if_needed()
            require(word in await saved.inner_text())
        else:
            require(word in await ui.visible(reply, word))
        await _check_thread(ui.page, root, reply, saved_ja)
        await ui.capture(name)


async def _scenario(mm, settings, model, target):
    first, listing = await _ask(mm, "!models", 10)
    registry = harnesses.Registry.load(settings.home)
    directory = registry.reply("!models", DEFAULT_NAMES)
    require(directory.layout == "directory" and registry.label("single") == model)
    await _check_brief(mm, listing, directory)
    if directory.document:
        require(f"(single)  direct  {model}" in directory.document)
        require(f"local  {target}" in directory.document.splitlines())
    else:
        for body in (directory.ja, directory.en):
            require("(single)　`direct`" in body and f"`direct`　`{model}`" in body)
            require(f"`local`　`{target}`" in body)
    second, saved = await _ask(mm, "!models set single local", 10)
    with closing(sqlite3.connect(settings.ledger.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        require(db.execute("SELECT count(*) FROM model_calls").fetchone() == (0,))
    expected = briefs.saved("リン", "single", "local", target, ("", ""))
    await _check_brief(mm, saved, expected)
    require(harnesses.Registry.load(settings.home).label("single") == target)
    require(expected.ja.startswith("**リンのモデル設定を保存しました**"))
    require("新規の単独依頼から適用" in expected.ja and "**接続は未確認です**" in expected.ja)
    require("新しい質問" in expected.ja and expected.ja.count("`!models`") == 1)
    await _capture(mm, second, saved, target, "employee-models", expected.ja)
    # Ask which label to choose on the lobby display. No tool or code is needed.
    third, answer = await _ask(
        mm,
        "明日の会場は灯台会議室です。受付端末では LANTERN と表示されます。端末で選ぶ名前を英大文字の1語だけで教えて。",
        105,
    )
    require(len({first, second, third}) == 3)
    if answer["message"] != "LANTERN":
        scope = Scope(settings.site, settings.owner, mm.dm, third)
        job = Ledger(settings.ledger).latest(scope)
        note = await record(mm, answer)
        signals = {
            "provider": "応答を確認できません",
            "timeout": "応答時間",
            "format": "形式",
            "program": "プログラム",
            "configuration": "設定",
            "transport": "接続先",
            "network": "接続できません",
            "access": "認証",
            "limit": "利用制限",
        }
        hints = [key for key, value in signals.items() if value in note]
        print(f"Failure categories={hints}", flush=True)
        print(
            f"Unexpected reply state={job and job.state} calls={job and job.calls} "
            f"length={len(answer['message'])} documents={bool(answer['props'].get('ghostco_drive'))}",
            flush=True,
        )
    require(answer["message"] == "LANTERN" and await record(mm, answer) == "LANTERN")
    await _capture(mm, third, answer, "LANTERN", "employee-answer")
    return answer


async def exercise(mm, folder: Path, base: str, model: str):
    from tools.lab_speakers import provision, ready

    require(model == "qwen2.5:3b" and re.fullmatch(_ORIGIN + "/v1", base))
    require(re.fullmatch(_ORIGIN, mm.site) and str(mm.client.base_url).rstrip("/") == mm.site)
    require(mm.dm != mm.foreign and len({mm.owner, mm.bot, mm.third}) == 3)
    target = "opencode-local/" + model
    async with asyncio.timeout(165):
        if os.getenv("GHOSTCO_SCREEN_DIR"):
            await provision(mm)
        folder.mkdir(mode=0o700)
        try:
            with (
                TemporaryDirectory(dir=folder) as scratch,
                _setting("HOME", scratch),
                _setting(_KEY, base.removesuffix("/v1")),
            ):
                home = Path(scratch).resolve() / "state"
                workspace = home.parent / "work"
                home.mkdir(mode=0o700)
                workspace.mkdir(mode=0o700)
                ModelConfig(base, model).save(home)
                harnesses.install(
                    home,
                    {
                        "version": 1,
                        "instances": {"direct": "setup", "local": target},
                        "default": "direct",
                        "roles": {},
                    },
                )
                settings = Settings(home, workspace, mm.site, mm.owner, mm.token)
                task = asyncio.create_task(cli.serve(settings, None))
                try:
                    async with asyncio.timeout(150):
                        await ready(mm, task)
                        answer = await _scenario(mm, settings, model, target)
                        require(not task.done())
                finally:
                    task.cancel()
                    await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 10)
                    if not task.cancelled():
                        task.result()
                _verify(settings, answer, target)
        finally:
            folder.rmdir()
    print(f"PASS owner_dm=true model={target} exact_answer=true calls=1 tools=0", flush=True)
