"""Exercise the existing company dialog from the mobile Mattermost channel header."""

import re

from playwright.async_api import Error as PlaywrightError

_GEOMETRY = """el => {
    const r = el.getBoundingClientRect();
    let left=0, top=0, right=innerWidth, bottom=innerHeight;
    for (let p=el.parentElement; p; p=p.parentElement) {
        const s=getComputedStyle(p), b=p.getBoundingClientRect();
        if (s.overflowX !== 'visible') {
            left=Math.max(left,b.left+p.clientLeft);
            right=Math.min(right,b.left+p.clientLeft+p.clientWidth);
        }
        if (s.overflowY !== 'visible') {
            top=Math.max(top,b.top+p.clientTop);
            bottom=Math.min(bottom,b.top+p.clientTop+p.clientHeight);
        }
        if (p.matches('dialog')) break;
    }
    return {
        w:r.width, h:r.height,
        clip:Math.max(0,left-r.left,top-r.top,r.right-right,r.bottom-bottom),
        overflow:Math.max(0,el.scrollWidth-el.clientWidth,el.scrollHeight-el.clientHeight),
        hit:Number(el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))),
        focus:Number(el===document.activeElement),
        tabbable:Number(el.tabIndex>=0 && !el.disabled)
    };
}"""


async def exercise(page):
    """Run before the mobile tap in _workspace. Return only non-sensitive diagnostics."""
    metrics = {}
    step = "viewport"

    def require(ok):
        if not ok:
            raise AssertionError

    async def check(key, button, name):
        nonlocal step
        step = key
        row = metrics[key] = {}
        row["count"] = await button.count()
        require(row["count"] == 1)
        row["named"] = await button.and_(page.get_by_role("button", name=name, exact=True)).count()
        row.update(await button.evaluate(_GEOMETRY, timeout=2000))
        require(row["named"] == row["hit"] == row["tabbable"] == 1)
        require(min(row["w"], row["h"]) > 0 and max(row["clip"], row["overflow"]) <= 1)
        require(row["focus"] == 1)

    try:
        metrics["width"] = await page.evaluate("innerWidth")
        require(0 < metrics["width"] <= 500)
        step = "trigger"
        trigger = page.locator("#sbrSearchFormContainer button.gc-pocket:visible")
        await trigger.wait_for(timeout=4000)
        dialog = page.locator("#gc-workspace")
        lang = await dialog.get_attribute("lang", timeout=2000)
        require(lang in ("ja", "en") and not await dialog.is_visible())
        en = lang == "en"
        name = (
            "Company menu. Cases, skills, requests, guide and colors"
            if en
            else "会社メニュー。案件・スキル・依頼・案内・配色"
        )
        await trigger.focus(timeout=2000)
        await check("trigger", trigger, name)
        step = "enter"
        await page.keyboard.press("Enter")
        await dialog.wait_for(state="visible", timeout=3000)
        await page.evaluate("document.fonts.ready.then(() => true)")
        metrics["dialog_named"] = await dialog.and_(
            page.get_by_role("dialog", name=re.compile(r"\S"))
        ).count()
        metrics["overflow"] = await dialog.evaluate("d => d.scrollWidth-d.clientWidth")
        require(metrics["dialog_named"] == 1 and metrics["overflow"] <= 1)
        await check("close", dialog.locator(".gc-dismiss"), "Close" if en else "閉じる")
        keys = ("home", "assign", "cases", "help", "palette")
        labels = (
            ("Company", "Request", "Cases", "Guide", "Colors")
            if en
            else ("会社", "依頼", "案件", "案内", "配色")
        )
        for key, label in zip(keys, labels, strict=True):
            await page.keyboard.press("Tab")
            await check(key, dialog.locator(f'[data-tab="{key}"]'), label)
        step = "escape"
        await page.keyboard.press("Escape")
        await dialog.wait_for(state="hidden", timeout=3000)
        metrics["restored"] = await trigger.evaluate(
            "e => e===document.activeElement", timeout=2000
        )
        require(metrics["restored"])
        return metrics
    except (AssertionError, PlaywrightError) as exc:
        raise AssertionError(
            f"office_accessibility {step} {type(exc).__name__} {metrics}"
        ) from None
