"""Offline Chromium regression tests for the sidebar plugin on a synthetic DOM."""

import os
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "src/ghostco/browser"
FIXTURE = """
<!doctype html><html data-gc-palette="mint"><head>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<style>.SidebarLink {display:flex} i {display:block}</style>
</head><body><div id="SidebarContainer"></div></body></html>
"""
STORE = """
const listeners = new Set();
const entities = {
    teams: {currentTeamId: 'one'},
    channels: {channels: {
        a: {name:'office', display_name:'雑談', type:'O', team_id:'one'},
        b: {name:'engineering', type:'O', team_id:'one'},
        c: {name:'vault', type:'P', team_id:'one'}
    }}
};
function notify() { listeners.forEach(fn => fn()); }
const cleanup = ghostSidebar({
    getState: () => ({entities}),
    subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); }
});
"""


@unittest.skipUnless(
    os.getenv("GHOSTCO_TEST_CHROMIUM") == "1",
    "set GHOSTCO_TEST_CHROMIUM=1 to run offline Chromium tests",
)
class SidebarStateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright

        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch(
            channel=os.getenv("GHOSTCO_BROWSER_CHANNEL") or None, timeout=8000
        )
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        context = self.browser.new_context(offline=True, service_workers="block")
        self.addCleanup(context.close)
        context.route("**/*", lambda route: route.abort())
        self.page = context.new_page()
        self.page.set_default_timeout(2000)
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.on("request", lambda request: self.errors.append(request.url))
        self.page.set_content(FIXTURE)
        self.page.add_style_tag(content=(SOURCE / "sidebar.css").read_text(encoding="utf-8"))
        self.page.add_script_tag(
            content=(SOURCE / "sidebar.js").read_text(encoding="utf-8") + STORE
        )
        self.settle()

    def test_long_private_name_leaves_room_for_channel_menu(self):
        self.page.add_style_tag(
            content="""
            .SidebarChannel {width:224px; display:flex; overflow:hidden}
            .SidebarChannel > span {flex-grow:1; width:100%}
            .SidebarLink {display:flex; width:100%; align-items:center}
            .SidebarChannelLinkLabel_wrapper {flex-grow:1; min-width:190px; display:flex}
            .SidebarChannelLinkLabel {overflow:hidden; text-overflow:ellipsis; white-space:nowrap}
            .SidebarMenu button {width:28px}
        """
        )
        self.change("""
            document.querySelector('#SidebarContainer').innerHTML = `
                <div class="SidebarChannel"><span>
                    <a class="SidebarLink" id="sidebarItem_vault" href="/one/channels/vault">
                        <i class="icon icon-lock-outline">Lock</i>
                        <div class="SidebarChannelLinkLabel_wrapper">
                            <span class="SidebarChannelLinkLabel">開発室・展示会の搬入手順と次回の顧客説明会に向けた準備</span>
                        </div>
                        <div class="SidebarMenu"><button type="button">⋮</button></div>
                    </a>
                </span></div>`;
        """)
        row = self.page.locator(".SidebarChannel").bounding_box()
        trigger = self.page.locator(".SidebarMenu button")
        box = trigger.bounding_box()
        self.assertLessEqual(box["x"] + box["width"], row["x"] + row["width"] + 1)
        trigger.click(trial=True)
        self.assertTrue(
            self.page.locator(".SidebarChannelLinkLabel").evaluate(
                "label => label.scrollWidth > label.clientWidth && label.clientWidth >= 50"
            )
        )

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def settle(self):
        # MutationObserver queues reconciliation on the next animation frame.
        self.page.evaluate(
            "() => new Promise(done => requestAnimationFrame("
            "() => requestAnimationFrame(() => done())))"
        )

    def change(self, code):
        self.page.evaluate("() => {" + code + "}")
        self.settle()

    def insert(self, name="office", icon="globe"):
        self.change(f"""
            document.querySelector('#SidebarContainer').innerHTML =
              '<div class="SidebarChannel"><a class="SidebarLink" id="sidebarItem_{name}" ' +
              'href="/one/channels/{name}"><i class="icon icon-{icon}">native</i>' +
              '<span>{name}</span><span class="badge">3</span></a></div>';
            window.link = document.querySelector('a');
            window.row = link.parentElement;
            window.original = link.firstElementChild;
            window.badge = link.lastElementChild;
            window.initial = row.outerHTML;
        """)

    def check_row(self, kind=None, *, private=False):
        icons = self.page.locator(".gc-channel-icon")
        self.assertEqual(icons.count(), int(kind is not None))
        if kind:
            self.assertEqual(icons.get_attribute("data-kind"), kind)
            self.assertTrue(icons.is_visible())
            self.assertEqual(icons.get_attribute("aria-hidden"), "true")
        self.assertTrue(
            self.page.evaluate(
                "link.firstElementChild === original && link.lastElementChild === badge"
            )
        )
        self.assertEqual(self.page.locator("i").is_visible(), private or kind is None)
        self.assertTrue(self.page.locator(".badge").is_visible())
        self.assertEqual(self.page.locator(".badge").inner_text(), "3")

    def test_read_unread_read_and_mute(self):
        self.insert()
        self.check_row("chat")
        for element, token in [("row", "unread"), ("link", "unread-title"), ("link", "muted")]:
            with self.subTest(token=token):
                self.change(f"{element}.classList.add('{token}')")
                self.check_row()
                self.change(f"{element}.classList.remove('{token}')")
                self.check_row("chat")

    def test_private_lock_and_badge_survive(self):
        self.insert("vault", "lock-outline")
        self.check_row("room", private=True)
        self.change("row.classList.add('unread')")
        self.check_row(private=True)
        self.change("row.classList.remove('unread')")
        self.check_row("room", private=True)
        self.assertTrue(self.page.locator("i.icon-lock-outline").is_visible())

    def test_dividers_follow_custom_groups_in_the_current_team_only(self):
        grouped = self.page.locator("#SidebarContainer[data-gc-groups]")
        self.assertEqual(grouped.count(), 0)
        self.change("""
            entities.channelCategories={orderByTeam:{one:['native','mine'],two:['other']},
                byId:{native:{type:'channels',team_id:'one'},other:{type:'custom',team_id:'two'}}};
            notify()
        """)
        self.assertEqual(grouped.count(), 0)
        self.change("""
            const cats=entities.channelCategories;
            cats.byId={...cats.byId,mine:{type:'custom',team_id:'one'}}; notify()
        """)
        self.assertEqual(grouped.count(), 1)
        self.change("entities.teams.currentTeamId='fresh';notify()")
        self.assertEqual(grouped.count(), 0)
        self.change("entities.teams.currentTeamId='two';notify()")
        self.assertEqual(grouped.count(), 1)
        self.change("window.old=document.querySelector('#SidebarContainer');old.remove()")
        self.assertFalse(self.page.evaluate("old.hasAttribute('data-gc-groups')"))
        self.change("document.body.innerHTML='<div id=SidebarContainer></div>'")
        self.assertEqual(grouped.count(), 1)
        self.change(
            "entities.channelCategories.orderByTeam={...entities.channelCategories.orderByTeam,two:[]};notify()"
        )
        self.assertEqual(grouped.count(), 0)
        self.change("entities.teams.currentTeamId='one';notify()")
        self.assertEqual(grouped.count(), 1)
        self.change("cleanup()")
        self.assertEqual(grouped.count(), 0)

    def test_late_mount_and_recycled_link(self):
        self.change("document.querySelector('#SidebarContainer').remove()")
        self.change("document.body.innerHTML = '<div id=SidebarContainer></div>'")
        self.insert()
        self.check_row("chat")
        self.change("link.id = 'sidebarItem_engineering'")
        self.check_row()
        self.change("link.href = '/one/channels/engineering'")
        self.check_row("dev")
        self.change("link.id = 'sidebarItem_unknown'; link.href = '/one/channels/unknown'")
        self.check_row()

    def test_team_switch_and_delayed_channel_snapshot(self):
        self.insert()
        self.check_row("chat")
        self.change("entities.teams.currentTeamId = 'two'; notify()")
        self.check_row()
        self.change("link.href = '/two/channels/office'")
        self.check_row()
        self.change("""
            entities.channels.channels = {...entities.channels.channels,
                d: {name:'office', display_name:'開発室', type:'O', team_id:'two'}};
            notify();
        """)
        self.check_row("dev")
        self.change("entities.teams.currentTeamId = ''; notify()")
        self.check_row()

    def test_cleanup_restores_dom_and_stops_updates(self):
        self.insert()
        self.check_row("chat")
        self.change(
            "entities.channels.channels = {...entities.channels.channels}; notify(); cleanup(); cleanup()"
        )
        self.assertEqual(self.page.evaluate("listeners.size"), 0)
        self.assertTrue(self.page.evaluate("row.outerHTML === initial"))
        self.check_row()
        self.change("link.classList.add('muted'); link.classList.remove('muted'); notify()")
        self.check_row()


if __name__ == "__main__":
    unittest.main()
