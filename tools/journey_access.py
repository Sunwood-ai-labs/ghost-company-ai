"""Keyboard journeys on the authenticated, disposable Japanese Mattermost lab."""

import asyncio
import re
from time import monotonic

from tools.lab_accessibility import _GEOMETRY
from tools.lab_office_screen import _shot


def require(condition):
    if not condition:
        raise AssertionError


class Journey:
    def __init__(self, mm, page, output):
        self.mm, self.page, self.output = mm, page, output
        self.dialog = page.locator("#gc-workspace")
        self.keys = []
        self.started = None
        self.stage = "setup"

    def step(self, stage):
        self.stage = stage
        print("AX checking", stage, flush=True)

    def stats(self):
        elapsed = monotonic() - self.started if self.started else 0
        return f"seconds={elapsed:.2f} keys={len(self.keys)} sequence={','.join(self.keys)}"

    async def press(self, key):
        if self.started is None:
            self.started = monotonic()
        self.keys.append(key)
        async with asyncio.timeout(2):
            await self.page.keyboard.press(key)

    async def seek(self, target, reverse=False, limit=72):
        for _ in range(limit):
            await self.press("Shift+Tab" if reverse else "Tab")
            if await target.evaluate("e => e.matches(':focus')", timeout=1500):
                return
        raise AssertionError

    async def focused(self, target):
        row = await target.evaluate(_GEOMETRY, timeout=2000)
        ring = await target.evaluate(
            """e => {
            const s=getComputedStyle(e);
            return e.matches(':focus-visible') && s.outlineStyle !== 'none'
                && parseFloat(s.outlineWidth)>0;
        }""",
            timeout=2000,
        )
        print(
            f"AX focus {self.stage} clip={row['clip']:.1f} ring={int(ring)} hit={row['hit']}",
            flush=True,
        )
        require(row["focus"] and row["hit"] and row["clip"] <= 1 and ring)

    async def shot(self, name):
        async with asyncio.timeout(9):
            await _shot(self.page, self.mm, self.output / f"{name}.png")

    async def enter(self, thread=False, english=False):
        self.step("company-entry")
        choices = [(".gc-bar .gc-home", "bar"), ("#navbar .gc-pocket", "navbar")]
        if thread:
            choices.insert(0, ("#sbrSearchFormContainer .gc-pocket", "thread"))
        await self.page.locator(", ".join(s + ":visible" for s, _ in choices)).first.wait_for(
            timeout=6000
        )
        for selector, label in choices:
            button = self.page.locator(selector + ":visible")
            if await button.count() and await button.evaluate(
                """e => {
                const r=e.getBoundingClientRect();
                return e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
            }""",
                timeout=1500,
            ):
                break
        else:
            raise AssertionError
        self.step("entry-" + label)
        await self.seek(button, reverse=thread)
        await self.focused(button)
        await self.press("Enter")
        self.step("named-dialog")
        await self.dialog.and_(self.page.get_by_role("dialog", name=re.compile(r"\S"))).wait_for(
            timeout=2500
        )
        await self.focused(
            self.dialog.get_by_role("button", name="Close" if english else "閉じる", exact=True)
        )
        return button

    async def thread(self):
        self.step("thread-fixture")
        mm = self.mm
        async with asyncio.timeout(5):
            root = await mm.post("納品の相談", channel=mm.group, token=mm.other)
            reply = await mm.post("金曜まで", root=root["id"], channel=mm.group)
        require(reply["root_id"] == root["id"] and reply["channel_id"] == mm.group)
        self.step("thread-permalink")
        await self.page.goto(
            f"{mm.site}/labteam/pl/{reply['id']}", wait_until="domcontentloaded", timeout=10000
        )
        rhs = self.page.locator("#threadViewerScrollContainer")
        same = rhs.locator(f'[id$="{reply["id"]}"]').filter(has_text="金曜まで").first
        await same.wait_for(timeout=8500)
        await rhs.get_by_text("納品の相談", exact=False).first.wait_for(timeout=2500)
        async with asyncio.timeout(3):
            await self.page.evaluate("document.fonts.ready.then(()=>true)")
        start = await rhs.evaluate("e=>Math.round(e.scrollTop)")
        print("AX thread start-scroll", start, flush=True)
        hint = self.page.get_by_text("了解", exact=True).first
        try:
            from playwright.async_api import TimeoutError as PlaywrightTimeout

            await hint.wait_for(timeout=1500)
        except PlaywrightTimeout:
            pass
        else:
            self.step("thread-welcome")
            await self.press("Escape")
            if await hint.is_visible():
                dismiss = self.page.get_by_role("button", name="了解", exact=True).first
                if not await dismiss.evaluate("e=>e.matches(':focus')"):
                    await self.seek(dismiss)
                await self.press("Enter")
            await hint.wait_for(state="hidden", timeout=2500)
        trigger = await self.enter(thread=True)
        tabs = ("会社", "依頼", "案件", "案内", "配色")
        for name, key in zip(tabs, ("home", "assign", "cases", "help", "palette"), strict=True):
            self.step("tab-" + key)
            await self.press("Tab")
            await self.focused(
                self.dialog.get_by_role("button", name=name, exact=True).and_(
                    self.dialog.locator(f'[data-tab="{key}"]')
                )
            )
        await self.shot("ax-01")
        for name in reversed(("閉じる", *tabs[:-1])):
            self.step("reverse-tabs")
            await self.press("Shift+Tab")
            await self.focused(
                self.dialog.locator(".gc-dismiss, .gc-tab").and_(
                    self.dialog.get_by_role("button", name=name, exact=True)
                )
            )
        for key in ("Escape", "Enter"):
            if key == "Enter":
                await self.press("Enter")
                await self.focused(self.dialog.locator(".gc-dismiss"))
            self.step("return-" + key)
            await self.press(key)
            await self.dialog.wait_for(state="hidden", timeout=2000)
            await self.focused(trigger)
            require(
                await same.is_visible()
                and await same.evaluate(
                    """e=>{
                const r=e.getBoundingClientRect();
                return e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
            }""",
                    timeout=1500,
                )
            )
            print(
                "AX restored",
                key,
                "extra-keys=0 scroll-delta",
                await rhs.evaluate("e=>Math.round(e.scrollTop)") - start,
                flush=True,
            )
        self.step("next-tab")
        await self.press("Tab")
        require(
            await self.page.evaluate("""() => document.activeElement !== document.body &&
            !document.activeElement.matches('.gc-home,.gc-pocket') &&
            document.activeElement.matches(':focus-visible')""")
        )
        require(
            await same.is_visible()
            and await same.evaluate(
                """e=>{
                const r=e.getBoundingClientRect();
                return e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
            }""",
                timeout=1500,
            )
        )

    async def palette(self, lang, choice):
        self.step("palette-" + lang + "-" + choice)
        dialog = self.dialog
        require(await dialog.get_attribute("lang", timeout=2000) == lang)
        require(await dialog.locator('[data-tab="palette"][aria-pressed=true]').count() == 1)
        selected = dialog.locator("[data-swatch][aria-pressed=true]")
        require(
            await selected.count() == 1
            and await selected.get_attribute("data-swatch", timeout=1500) == choice
        )
        label = {
            "ja": {"pastel": "パステル", "violet": "すみれ"},
            "en": {"pastel": "Pastel", "violet": "Violet"},
        }[lang][choice]
        require(await selected.get_by_text(label, exact=True).is_visible())
        require(await selected.locator(".gc-chosen").is_visible())
        metrics = await dialog.locator(".gc-body").evaluate(
            """e=> {
            const b=e.getBoundingClientRect();
            return [e.scrollWidth-e.clientWidth, [...e.querySelectorAll('button')].filter(x=>{
                const r=x.getBoundingClientRect();
                return r.top<b.top || r.bottom>b.bottom || r.left<b.left || r.right>b.right;
            }).length,document.documentElement.scrollWidth-innerWidth];
        }""",
            timeout=1500,
        )
        print("AX body-overflow hidden-controls page-overflow", *metrics, flush=True)
        require(metrics[0] <= 1 and metrics[2] <= 1)

    async def colors(self):
        for index, (lang, choice) in enumerate(
            (("ja", "pastel"), ("en", "violet"), ("ja", "pastel"))
        ):
            await self.enter(english=lang == "en")
            tab = self.dialog.locator("[data-tab=palette]")
            await self.seek(tab, limit=7)
            await self.focused(tab)
            await self.press("Enter")
            await self.palette(lang, choice)
            if index == 2:
                await self.press("Escape")
                await self.dialog.wait_for(state="hidden", timeout=2000)
                return
            self.step("switch-language")
            switch = self.dialog.locator(".gc-language")
            await self.seek(switch, reverse=True, limit=8)
            await self.focused(switch)
            await self.press("Enter")
            await self.focused(switch)
            new_lang, new_choice = ("en", "violet") if lang == "ja" else ("ja", "pastel")
            await self.palette(new_lang, choice)
            option = self.dialog.locator(f"[data-swatch={new_choice}]")
            await self.seek(option, limit=10)
            await self.focused(option)
            await self.press("Space")
            await self.palette(new_lang, new_choice)
            self.step("saved-" + new_lang)
            status = (
                "Colors saved in this browser."
                if new_lang == "en"
                else "このブラウザに配色を保存しました。"
            )
            require(await self.dialog.locator(".gc-feedback").inner_text(timeout=1500) == status)
            await self.shot("ax-02-" + new_lang)
            await self.press("Escape")
            await self.dialog.wait_for(state="hidden", timeout=2000)
            self.step("reload-" + new_lang)
            await self.page.reload(wait_until="domcontentloaded", timeout=10000)
            await (
                self.page.locator(".gc-rich")
                .filter(has_text="リリースの確認")
                .wait_for(timeout=8000)
            )

    async def diagrams(self):
        self.step("render-both")
        block = self.page.locator(".gc-rich").filter(has_text="リリースの確認")
        invalid = self.page.locator(".gc-rich").filter(has_text="構文確認")
        flow = block.locator("figure[data-language=mermaid]")
        sysml = block.locator("figure[data-language=sysml]")
        graph = flow.frame_locator("iframe").locator("svg").first
        child = sysml.frame_locator("iframe")
        svg = child.locator("svg").first
        await graph.wait_for(timeout=11500)
        await svg.wait_for(timeout=11500)
        self.step("flowchart-semantics")
        shape = await graph.evaluate(
            """s=> {
                const nodes = [...s.querySelectorAll("g.node")];
                const label = id => nodes.find(n => n.dataset.id === id)?.textContent.trim();
                // Bundled Mermaid 13 draws arrowheads as separate paths inside each edge.
                const arrows = [...s.querySelectorAll("g.edge")].filter(edge => {
                    const line = edge.querySelector("path:not(.marker)");
                    const heads = edge.querySelectorAll("path.marker");
                    if (!line || !line.getTotalLength() || heads.length !== 1) return false;
                    const box = heads[0].getBBox();
                    const x = box.x + box.width / 2, y = box.y + box.height / 2;
                    const distance = p => Math.hypot(p.x - x, p.y - y);
                    const end = distance(line.getPointAtLength(line.getTotalLength()));
                    return box.width > 0 && box.height > 0 &&
                        end <= Math.hypot(box.width, box.height) &&
                        end < distance(line.getPointAtLength(0));
                }).map(edge => edge.dataset.ast);
                return [label("B") === "タクミの修正", label("C") === "ミオの検査", arrows.length,
                    label("A") === "シオリの調査" && arrows.includes("e:A>B") &&
                    arrows.includes("e:B>C"), nodes.length];
            }""",
            timeout=2000,
        )
        print("AX rendered flow", shape, flush=True)
        require(shape[:2] == [True, True] and shape[2] == 2 and shape[3] and shape[4] == 3)
        self.step("sysml-labels")
        require(
            await svg.evaluate(
                "s=>['sensor','control'].every(x=>s.textContent.includes(x))", timeout=2000
            )
        )
        self.step("expand-post")
        more = block.locator(
            "xpath=ancestor::*[contains(@class,'post-message--collapsed')][1]"
        ).locator("#showMoreButton")
        if await more.is_visible():
            await self.seek(more, reverse=True)
            await self.press("Enter")
            await more.wait_for(state="hidden", timeout=2000)
        self.step("source-button")
        source = sysml.get_by_role("button", name="原文を表示", exact=True)
        await self.seek(source, reverse=True)
        await self.focused(source)
        zoom = child.get_by_role("button", name="拡大", exact=True)
        available = await zoom.is_visible()
        if available:
            self.step("frame-enter")
            await self.press("Tab")
            await self.focused(zoom)
            require(
                await sysml.locator("iframe").evaluate(
                    """e=>{
                const r=e.getBoundingClientRect();
                return document.elementFromPoint(r.x+r.width/2,r.y+20)===e;
            }""",
                    timeout=1500,
                )
            )
            require(
                await sysml.locator("iframe").evaluate(
                    "e=>e===document.activeElement", timeout=1500
                )
            )
            width = await svg.evaluate("e=>e.getBoundingClientRect().width", timeout=1500)
            self.step("frame-zoom")
            await self.press("Enter")
            fit = child.get_by_role("button", name="全体表示", exact=True)
            require(await fit.get_attribute("aria-pressed", timeout=1500) == "true")
            require(await svg.evaluate("e=>e.getBoundingClientRect().width", timeout=1500) > width)
            print("AX zoom expanded", flush=True)
            self.step("frame-fit")
            await self.press("Enter")
            require(await zoom.get_attribute("aria-pressed", timeout=1500) == "false")
            require(
                abs(await svg.evaluate("e=>e.getBoundingClientRect().width", timeout=1500) - width)
                <= 1
            )
            self.step("frame-exit")
            await self.press("Shift+Tab")
            await self.focused(source)
            print("AX frame enter-keys=1 exit-keys=1", flush=True)
        else:
            print("AX zoom unavailable", flush=True)
        self.step("source-open")
        await self.press("Enter")
        back = sysml.get_by_role("button", name="図を表示", exact=True)
        await self.focused(back)
        code = sysml.locator("pre")
        require("connect sensor to control;" in await code.inner_text(timeout=2000))
        require(await code.is_visible() and not await sysml.locator("iframe").is_visible())
        print(
            "AX answers=2 source-seconds=%.2f" % (monotonic() - self.started),
            "source-overflow",
            await code.evaluate("e=>e.scrollWidth-e.clientWidth", timeout=1500),
            flush=True,
        )
        await self.shot("ax-03-source")
        self.step("source-return")
        await self.press("Enter")
        await self.focused(source)
        await svg.wait_for(timeout=2500)
        require(not await code.count())
        self.step("next-invalid-post")
        bad = invalid.locator("figure[data-language=mermaid]")
        status = bad.get_by_role("status")
        await status.wait_for(timeout=2500)
        require((await status.inner_text(timeout=1500)).startswith("この図を表示できません"))
        require((await bad.locator("pre").inner_text(timeout=1500)).strip() == "notADiagram")
        require(not await bad.locator("button, iframe").count())
        for _ in range(14):
            await self.press("Tab")
            if await bad.evaluate(
                """e=>[e.querySelector('p'),e.querySelector('pre')].every(n=>{
                const r=n.getBoundingClientRect();
                return n.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
            })""",
                timeout=1500,
            ):
                break
        else:
            raise AssertionError
        require(await self.page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"))
        await self.shot("ax-03-invalid")
        self.step("frame-zoom-available")
        if not available:
            # Fit is already 1:1 only when this viewport is wider than the diagram.
            require(
                await svg.evaluate("s=>s.getBoundingClientRect().width>=s.viewBox.baseVal.width-1")
            )
            print("AX diagram already at native width", flush=True)


async def exercise(mm, page, room_url, output):
    """Run the original two-post fixture first, then settings, then add a thread."""
    failed = []
    case = "setup"
    run = Journey(mm, page, output)
    try:
        async with asyncio.timeout(90):
            require(re.fullmatch(r"http://127\.0\.0\.1:[1-9]\d{0,4}", mm.site))
            require(
                str(mm.client.base_url).rstrip("/") == mm.site
                and re.fullmatch("[a-z0-9]{26}", mm.group)
            )
            require(page.url == room_url and room_url.startswith(mm.site + "/labteam/"))
            dims = await page.evaluate("""()=>[innerWidth,innerHeight,devicePixelRatio,
                matchMedia('(forced-colors: active)').matches,
                matchMedia('(prefers-contrast: more)').matches]""")
            print("AX width height dpr forced-colors contrast-more", *dims, flush=True)
            require(dims[3] and dims[0] > 0 and dims[1] > 0)
            async with asyncio.timeout(5):
                posts = [p for p in await mm.posts(mm.group) if not p["type"]]
            require(
                len(posts) == 2
                and posts[1]["user_id"] == mm.third
                and "リリースの確認" in posts[1]["message"]
                and "構文確認" in posts[0]["message"]
            )
            for case, method, budget in (
                ("AX-03", Journey.diagrams, 30),
                ("AX-02", Journey.colors, 32),
                ("AX-01", Journey.thread, 25),
            ):
                run = Journey(mm, page, output)
                try:
                    async with asyncio.timeout(budget):
                        await method(run)
                except Exception as exc:  # noqa: BLE001 - never expose browser or API payloads
                    failed.append(case)
                    print("FAIL", case, run.stage, type(exc).__name__, run.stats(), flush=True)
                else:
                    print("PASS", case, run.stats(), flush=True)
    except Exception as exc:  # noqa: BLE001 - never expose browser or API payloads
        raise AssertionError(f"AX {case} {run.stage} {type(exc).__name__}") from None
    if failed:
        raise AssertionError("AX failed " + " ".join(failed))
