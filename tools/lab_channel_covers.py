"""Check channel artwork in the disposable owner session after department registration."""

import asyncio
from importlib.resources import files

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
    await dialog.locator(f"button[data-cover='{preset}']").press("Enter")
    require(await dialog.locator("input[type=file]").is_hidden())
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
        """([selector, src]) => {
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
                Math.abs(w / h - 3) < 0.05 && style.backgroundSize === 'contain' &&
                (node === intro || style.alignSelf === 'center') &&
                rect.top >= 0 && rect.top + h <= innerHeight &&
                style.backgroundImage === 'url("' + src + '")';
        });
    }""",
        arg=[_HEADER, source],
        timeout=8000,
    )
    await _fits(page)
    if shot is not None:
        await page.evaluate("() => document.fonts.ready.then(() => true)")
        await _shot(page, mm, shot)


async def _switch(mm, page, current, target):
    dialog = await rooms._menu(page, current, target, (current, target))
    await rooms._switch(mm, page, dialog, target)


async def _member_access(mm, sales, dev):
    """The sales employee can read the shared choice, never the private development one."""
    for room, status in ((sales, 200), (dev, 403)):
        response = await mm.client.get(
            "/plugins/ai.sunwood.ghost-company/covers/" + room["id"],
            headers={
                "Authorization": "Bearer " + mm.other,
                "X-Requested-With": "XMLHttpRequest",
                "X-Ghost-Cover": "1",
            },
            follow_redirects=False,
            auth=None,
        )
        require(response.status_code == status)
        if status == 200:
            cover = response.json()
            require(cover["channel_id"] == room["id"] and cover["preset"] == "sales")
            require(cover["image"] == "" and cover["revision"] == 1)
        else:
            require("preset" not in response.text and "channel_id" not in response.text)


async def _custom(mm, page, sales):
    """Pass an actual local PNG through the picker, save and decode it again on reload."""
    await page.locator("#global-header .gc-home").click()
    dialog = page.locator("#gc-workspace[open]")
    await dialog.locator("[data-go=covers]").click()
    button = dialog.locator("[data-op=choose-cover]")
    async with page.expect_file_chooser() as chooser:
        await button.press("Enter")
    png = files("ghostco.browser").joinpath("ghost-channel.png").read_bytes()
    await (await chooser.value).set_files(
        {"name": "office.png", "mimeType": "image/png", "buffer": png}
    )
    await page.locator(_SAVE + ":enabled").wait_for()
    require(await dialog.locator("input[type=file]").is_hidden())
    require(await page.locator("html").get_attribute("data-gc-cover") == "sales")
    await _save(page, "custom")
    await page.reload(wait_until="domcontentloaded")
    await rooms._arrived(mm, page, sales)
    await page.locator("html[data-gc-cover=custom] " + _HEADER).wait_for()
    require(
        await page.locator(_HEADER).first.evaluate("""async header => {
            const value = getComputedStyle(header,'::before').backgroundImage;
            if (!value.startsWith('url("data:image/png;base64,')) return false;
            const image = new Image();
            image.src = value.slice(5,-2);
            await image.decode();
            return image.naturalWidth >= 300 && image.naturalWidth === image.naturalHeight * 3;
        }""")
    )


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

            stage = "sales member and nonmember"
            await _member_access(mm, sales, dev)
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
            stage = "local PNG upload"
            await _custom(mm, page, sales)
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
    """Preview and save by touch. Check the narrow header and restore the default."""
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
        await page.locator(_SAVE).tap()
        await page.locator("html[data-gc-cover=dev] " + _SAVE + ":disabled").wait_for()
        await rooms._close(page)
        await page.reload(wait_until="domcontentloaded")
        brand = page.locator("html[data-gc-cover=dev] #navbar .navbar-brand:visible").first
        await brand.wait_for()
        require(
            await brand.evaluate("""node => {
                const art = getComputedStyle(node, '::before');
                const title = node.querySelector('#channelHeaderTitle');
                return art.backgroundImage.startsWith('url("data:image/webp;base64,') &&
                    art.backgroundSize === 'contain' && parseFloat(art.height) >= 20 &&
                    Math.abs(parseFloat(art.width) / parseFloat(art.height) - 3) < 0.05 &&
                    title && title.innerText.includes('開発部') &&
                    node.scrollWidth <= node.clientWidth + 1 &&
                    title.scrollWidth <= title.clientWidth + 1 &&
                    title.scrollHeight <= title.clientHeight + 1;
            }""")
        )
        if output is not None:
            await _shot(page, mm, output / "office-channel-header-phone-room.png")
        await page.locator("#navbar .gc-pocket:visible").first.tap()
        await dialog.locator("[data-go=covers]").tap()
        await dialog.locator("button[data-cover=default]").tap()
        await page.locator(_SAVE).tap()
        await page.locator("html[data-gc-cover=default] " + _SAVE + ":disabled").wait_for()
        await rooms._close(page)
        print("PASS touch preview, save, mobile title and restore", flush=True)
