"""Exercise the real planner and Drive styles against Mattermost's layout constraints."""

import os
from pathlib import Path

import pytest

ASSETS = Path(__file__).resolve().parents[1] / "src/ghostco/browser"
pytestmark = pytest.mark.skipif(
    os.getenv("GHOSTCO_TEST_CHROMIUM") != "1", reason="requires Chromium"
)


@pytest.fixture(scope="module")
def layout():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel=os.getenv("GHOSTCO_BROWSER_CHANNEL") or None, timeout=9000
        )
        try:
            page = browser.new_page(service_workers="block", locale="en-US")
            page.set_default_timeout(3000)
            page.route(
                "**/*",
                lambda route: route.fulfill(
                    content_type="text/html",
                    body="""<!doctype html>
            <style>pre {word-break:break-all} label {margin-bottom:5px}</style>
            <dialog id="gc-workspace" lang="en">
            <header class="gc-dialog-head"><h2>Room</h2><button>Close</button></header>
            <nav class="gc-tabs"><button>Company</button><button>Schedule</button></nav>
            <div class="gc-body"></div><p class="gc-feedback"></p></dialog>""",
                ),
            )
            page.goto("https://company.test/team/channels/lab")
            for name in ("workspace", "calendar", "drive"):
                page.add_style_tag(path=ASSETS / f"{name}.css")
            for name in ("agenda", "periods", "plan-fields", "calendar"):
                page.add_script_tag(path=ASSETS / f"{name}.js")
            page.evaluate("document.getElementById('gc-workspace').showModal()")
            yield page
        finally:
            browser.close()


@pytest.mark.parametrize("width,height", [(1366, 768), (390, 844), (320, 650), (640, 400)])
def test_plan_fields_clear_actions_and_show_overnight_end(layout, width, height):
    page = layout
    page.set_viewport_size({"width": width, "height": height})
    page.evaluate("""()=>{
        const work=document.getElementById('gc-workspace'),content=work.querySelector('.gc-body');
        content.replaceChildren();
        const put=(p,tag,text="",cls="")=>{
          const e=document.createElement(tag);e.className=cls;e.textContent=text;p.append(e);return e;
        };
        const make=(p,text,fn,cls)=>{
          const e=put(p,'button',text,cls); e.type="button"; e.onclick=fn;return e;
        };
        window.ghostPreferencesClient=()=>({});
        window.ghostPlans=()=>({load:async()=>[], save:async r=>({...r,revision:1})});
        openPlanner({work,content,put,make,current:()=>true,fail:()=>{},lang:"en",
          entities:()=>({users:{currentUserId:"one"},teams:{currentTeamId:"a",teams:{a:{name:"team"}}}}),
          team:["Rin","Shiori","Takumi","Mio"],canDraft:()=>false,inThread:()=>false}, "schedule");
    }""")
    page.locator("[data-action=new]").click()
    form = page.locator(".gc-plan-form")
    form.locator("[name=title]").fill("Evening maintenance")
    form.locator("[name=startDate]").fill("2027-01-12")
    form.locator("[name=startTime]").fill("23:30")
    assert form.locator("[name=endDate]").input_value() == "2027-01-13"
    assert form.locator("[name=endTime]").input_value() == "00:30"

    def unobstructed(field):
        return field.evaluate("""e=>{
          const r=e.getBoundingClientRect();
          return [r.top+2,r.bottom-2].every(y=>document.elementFromPoint(r.x+r.width/2,y)===e);
        }""")

    save = form.locator("[data-action=save]")
    if height >= 650:
        assert unobstructed(save)
    for name in ("endDate", "endTime", "repeat", "note"):
        field = form.locator(f"[name={name}]")
        # Date and time pickers have locale-specific internal tab stops.
        if name == "note":
            page.keyboard.press("Tab")
        else:
            field.focus()
        assert field.evaluate("e=>e===document.activeElement")
        assert unobstructed(field), name
    assert page.locator("dialog").evaluate("d=>d.scrollWidth<=d.clientWidth+1")
    save.click()
    page.locator("[data-action=details]").click()
    assert "2027-01-12 23:30 – 2027-01-13 00:30 JST" in page.locator(".gc-planner").inner_text()


def test_drive_wraps_words_before_breaking_long_identifiers(layout):
    layout.set_viewport_size({"width": 820, "height": 1180})
    result = layout.evaluate("""()=>{
        const content=document.querySelector('.gc-body');
        content.innerHTML='<section class="gc-library"><div class="gc-drive-sheet"><pre></pre></div></section>';
        const pre=content.querySelector('pre'),text='Willow Hall needs '+ 'x'.repeat(128);
        pre.textContent=text;
        const range=document.createRange();
        range.setStart(pre.firstChild,0);range.setEnd(pre.firstChild,14);
        pre.style.width=Math.ceil(range.getBoundingClientRect().width)+'px';
        range.setStart(pre.firstChild,12);range.setEnd(pre.firstChild,17);
        return [range.getClientRects().length, pre.scrollWidth<=pre.clientWidth+1,pre.textContent===text];
    }""")
    assert result == [1, True, True]
