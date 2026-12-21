"""Check channel artwork in the disposable owner session after department registration."""

import asyncio

from tools import lab_departments_ui as rooms
from tools.acceptance import require
from tools.lab_mattermost import Lab, local_site
from tools.lab_office_screen import _shot

_SAVE = "#gc-workspace button[data-op=save-cover]"
_HEADER = "#channel-header .channel-header__title"


async def _fits(page):
    require(
        await page.evaluate("""() => {
        const nodes = document.querySelectorAll(
            'html, body, #channel-header, #channelIntro, #gc-workspace[open], .gc-cover-preview'
        );
        return [...nodes].every(n => !n.clientWidth || n.scrollWidth <= n.clientWidth + 1);
    }""")
    )


async def _preview(page, preset):
    await page.locator("#global-header .gc-home").click()
    dialog = page.locator("#gc-workspace[open]")
    await dialog.locator("[data-go=covers]").click()
    await dialog.locator(f"button[data-cover='{preset}']").click()
    await page.locator(_SAVE + ":enabled").wait_for()
    image = dialog.locator(".gc-cover-preview img")
    await image.wait_for()
    source = await image.evaluate("""async img => {
        await img.decode();
        return img.naturalWidth >= 300 && img.naturalWidth === 3 * img.naturalHeight
            && img.currentSrc;
    }""")
    require(bool(source))
    await _fits(page)
    return source


async def _save(page, preset):
    await page.locator(_SAVE).click()
    await page.locator(f"html[data-gc-cover='{preset}'] " + _SAVE + ":disabled").wait_for()
    await rooms._close(page)


async def _check(mm, page, room, preset, source, shot=None):
    await rooms._arrived(mm, page, room)
    await page.locator(f"html[data-gc-cover='{preset}'] " + _HEADER).wait_for()
    intro = page.locator("#channelIntro")
    if await intro.count():
        await intro.scroll_into_view_if_needed()
    await page.wait_for_function(
        """([selector, src, aspect]) => {
        const header = document.querySelector(selector);
        const intro = document.querySelector('#channelIntro');
        return (intro ? [header, intro] : [header]).every(node => {
            if (!node || !node.checkVisibility()) return false;
            const style = getComputedStyle(node, '::before');
            const rect = node.getBoundingClientRect();
            const w = parseFloat(style.width), h = parseFloat(style.height);
            return style.content !== 'none' && style.display !== 'none' &&
                style.visibility === 'visible' && Number(style.opacity) > 0 &&
                w > 0 && h > 0 &&
                Math.abs(w / h - (node === intro ? 3 : aspect)) < 0.05 &&
                rect.top >= 0 && rect.top + h <= innerHeight &&
                style.backgroundImage === 'url("' + src + '")';
        });
    }""",
        arg=[_HEADER, source, {"sales": 1.58, "dev": 2.22, "default": 3}[preset]],
        timeout=8000,
    )
    await _fits(page)
    if shot is not None:
        await page.evaluate("() => document.fonts.ready.then(() => true)")
        await _shot(page, mm, shot)


async def _switch(mm, page, current, target):
    dialog = await rooms._menu(page, current, target, (current, target))
    await rooms._switch(mm, page, dialog, target)


async def exercise(mm, page, sales, dev, output):
    """Use only the Lab UI for edits. Never expose driver errors or fixture values."""
    stage = "preflight"
    try:
        async with asyncio.timeout(120):
            require(isinstance(mm, Lab) and local_site(mm.site.removeprefix("http://")) == mm.site)
            require(str(mm.client.base_url).rstrip("/") == mm.site)
            require(page.url == rooms._room(mm, sales) and sales["id"] != dev["id"])
            require(
                await page.evaluate("""async () => {
                const r = await fetch('/api/v4/users/me');
                return r.ok && (await r.json()).id;
            }""")
                == mm.owner
            )
            await rooms._arrived(mm, page, sales)

            stage = "first selection"
            first = await _preview(page, "sales")
            if output is not None:
                await _shot(page, mm, output / "office-channel-header-choices.png")
            await _save(page, "sales")
            await _check(mm, page, sales, "sales", first)

            stage = "discard preview"
            second = await _preview(page, "dev")
            require(first != second)
            await rooms._close(page)
            await _check(mm, page, sales, "sales", first)
            await page.reload(wait_until="domcontentloaded")
            await _check(mm, page, sales, "sales", first)

            stage = "second selection"
            await _switch(mm, page, sales, dev)
            await page.locator("html[data-gc-cover=default] " + _HEADER).wait_for()
            require(await _preview(page, "dev") == second)
            await _save(page, "dev")
            await page.reload(wait_until="domcontentloaded")
            await _check(
                mm,
                page,
                dev,
                "dev",
                second,
                output / "office-channel-header-dev.png" if output is not None else None,
            )

            stage = "independent persistence"
            await _switch(mm, page, dev, sales)
            await _check(
                mm,
                page,
                sales,
                "sales",
                first,
                output / "office-channel-header-sales.png" if output is not None else None,
            )
            stage = "restore first"
            default = await _preview(page, "default")
            require(default not in (first, second))
            await _save(page, "default")
            await _check(mm, page, sales, "default", default)

            stage = "restore second"
            await _switch(mm, page, sales, dev)
            await _check(mm, page, dev, "dev", second)
            require(await _preview(page, "default") == default)
            await _save(page, "default")
            await page.reload(wait_until="domcontentloaded")
            await _check(mm, page, dev, "default", default)
            stage = "return"
            await _switch(mm, page, dev, sales)
            await _check(mm, page, sales, "default", default)
    except Exception:  # noqa: BLE001 - redact driver and fixture details
        raise RuntimeError(f"channel cover UI check failed at {stage}") from None


async def phone(mm, page, output):
    """Open a new choice by touch and leave it unsaved in the developer channel."""
    async with asyncio.timeout(36):
        await page.locator("html[data-gc-cover=default]").wait_for()
        await page.locator("#navbar .gc-pocket:visible").first.tap()
        dialog = page.locator("#gc-workspace[open]")
        await dialog.locator("[data-go=covers]").tap()
        await dialog.locator("button[data-cover=dev]").tap()
        await page.locator(_SAVE + ":enabled").wait_for()
        require(await dialog.locator("[data-cover][aria-pressed=true]").count() == 1)
        require(
            await dialog.locator(".gc-cover-preview img").evaluate("""async node => {
            await node.decode();
            const thumb = document.querySelector('button[data-cover=dev] img');
            return innerWidth === 390 && node.currentSrc === thumb.currentSrc &&
                node.naturalWidth === 1200 && node.naturalHeight === 400;
        }""")
        )
        await _fits(page)
        if output is not None:
            await _shot(page, mm, output / "office-channel-header-phone.png")
        await rooms._close(page)
        await page.locator("html[data-gc-cover=default]").wait_for()
        print("PASS touch preview without changing the shared header", flush=True)
