"""Navigation and redacted evidence shared by the disposable journeys."""

import re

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
    for _ in range(4):
        tip = page.get_by_role(
            "button",
            name=re.compile(
                r"^(了解|了解しました|わかりました|スキップ|あとで|いいえ、自分で調べます|got it|skip tour|skip|maybe later|no, I[’']ll explore on my own)$",
                re.IGNORECASE,
            ),
        ).first
        if not await tip.is_visible():
            return
        await (tip.tap(timeout=2200) if touch else tip.click(timeout=2200))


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
