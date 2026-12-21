"""Navigation and redacted evidence shared by the disposable journeys."""

import re

from playwright.async_api import TimeoutError

from tools.lab_office_screen import _shot


async def enter_site(page, target):
    """Honor the desktop app chooser before attempting to use the Web App."""
    chooser = page.get_by_text(
        re.compile(
            r"^(ブラウザで閲覧する|view in browser|use browser|open in browser)$", re.IGNORECASE
        )
    ).first
    await chooser.or_(target.first).first.wait_for(timeout=16000)
    if await chooser.is_visible():
        await chooser.click()
        await chooser.wait_for(state="hidden")
    await target.first.wait_for(timeout=15000)


async def walkthrough(page, *, touch=False):
    # Mattermost renders the welcome dismissal as a text link, not always a button.
    dismiss = re.compile(
        r"^(了解|了解しました|わかりました|スキップ|あとで|いいえ、自分で調べます|got it|skip tour|skip|maybe later|no, I[’']ll explore on my own|no thanks, I[’']ll figure it out myself)[.。!]?$",
        re.IGNORECASE,
    )
    for index in range(4):
        tip = page.get_by_text(dismiss).first
        try:
            await tip.wait_for(state="visible", timeout=1200 if not index else 420)
        except TimeoutError:
            return
        # A thread permalink can show both tips at once. The front tour's backdrop
        # intercepts clicks on the welcome link, even though it is still visible.
        front = page.locator(".tour-tip__box:visible").get_by_text(dismiss).first
        if await front.is_visible():
            tip = front
        await (tip.tap(timeout=3000) if touch else tip.click(timeout=3000))
        await tip.wait_for(state="hidden", timeout=3500)


async def observed(page, mm, folder, name):
    if page.is_closed() or not page.url.startswith(mm.site + "/labteam/"):
        return
    totals = await page.evaluate("""() => ['#global-header .gc-home','#navbar .gc-pocket',
        '#create_post #post_textbox','#reply_textbox','.gc-rich','.gc-workspace[open]',
        '[role=dialog]','.modal','.popover'].map(selector=>{
        let node=document.querySelector(selector);
        if(!node)return 0;
        let r=node.getBoundingClientRect();
        if(!r.width||!r.height)return 1;
        return node.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))?3:2;
    })""")
    print("OBS", name, "visible", totals, flush=True)
    # Do not export any open approval messages, votes, account settings or drafts.
    if await page.locator("input[type=password]").count() or re.search(
        r"!(approve|reject)\s+[a-f0-9]{8}", await page.locator("body").inner_text(timeout=2000)
    ):
        return
    await _shot(page, mm, folder / (name + ".png"))
