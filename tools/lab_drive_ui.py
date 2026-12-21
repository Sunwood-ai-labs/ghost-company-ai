"""Exercise the installed Drive UI in a disposable, private Mattermost room."""

import asyncio
import hashlib
import re
from contextlib import asynccontextmanager
from pathlib import Path

from playwright.async_api import async_playwright, expect

from ghostco.plugin import ID
from tools.acceptance import require
from tools.journey_ui import enter_site, walkthrough
from tools.lab_mattermost import Lab, local_site
from tools.lab_office_screen import _prepare_user, _shot, lab_chrome, lab_session

_FOLDER = "春の展示会"
_NAME = "設営の備忘録.txt"
_FIRST = "展示会の設営メモ\n集合時刻は調整中です。"
_LATEST = "展示会の設営メモ\n金曜の朝9時に正面入口で集合します。"


async def _target(mm, room_url, channel):
    require(isinstance(mm, Lab) and local_site(mm.site.removeprefix("http://")) == mm.site)
    require(str(mm.client.base_url).rstrip("/") == mm.site and mm.admin and mm.owner)
    require(re.fullmatch("[a-z0-9]{26}", channel) is not None)
    owner = await mm.api("/users/me")
    require(owner["id"] == mm.owner and owner["username"] == "ceo")
    room = await mm.api(f"/channels/{channel}")
    team = await mm.api("/teams/name/labteam")
    require(room["id"] == channel and room["type"] == "P" and room["team_id"] == team["id"])
    require(re.fullmatch("[a-z0-9_-]+", room["name"]) is not None)
    require(room_url == f"{mm.site}/labteam/channels/{room['name']}")
    members = await mm.api(f"/channels/{channel}/members")
    require({mm.owner, mm.third} <= {row["user_id"] for row in members})
    await _prepare_user(mm, mm.owner, mm.admin)


@asynccontextmanager
async def _session(browser, mm, room_url, phone, output, *, open_drive=True):
    context = await browser.new_context(
        viewport={"width": 390, "height": 844} if phone else {"width": 1440, "height": 900},
        device_scale_factor=3 if phone else 2,
        has_touch=phone,
        locale="ja-JP",
        accept_downloads=True,
        service_workers="block",
    )
    page = None
    try:
        await lab_session(mm, context)
        page = await context.new_page()
        page.set_default_timeout(10000)
        observed = []
        page.on(
            "response",
            lambda r: (
                observed.append((r.request.method, r.status, r.request.resource_type))
                if f"/{ID}/" in r.url or "/plugins/webapp" in r.url
                else None
            ),
        )
        errors = []
        page.on(
            "pageerror",
            lambda e: errors.append(
                e.name if e.name in ("ReferenceError", "SyntaxError", "TypeError") else "other"
            ),
        )
        await page.goto(room_url, wait_until="domcontentloaded", timeout=15000)
        control = page.locator(
            "#navbar .gc-pocket:visible" if phone else "#global-header [data-gc-drive-open]:visible"
        ).first
        await enter_site(page, control)
        require(page.url == room_url)
        await walkthrough(page, touch=phone)
        if not open_drive:
            yield page
            return
        if phone:
            await control.tap()
            await page.locator('#gc-workspace [data-go="drive"]').tap()
        else:
            await control.click()
        await page.locator("[data-drive=folder]:visible").wait_for()
        yield page
    except Exception:
        if page and not page.is_closed():
            info = await page.evaluate("""() => Object.fromEntries([
            '#navbar', '#global-header', '#RightControlsContainer', '#searchFormContainer',
            '#ghostco-wallpaper', '#gc-workspace', '.gc-bar', '.gc-pocket', '.gc-drive',
            '[data-gc-drive-open]', 'dialog[open]', '.gc-drive-warning', '.gc-library', '.gc-drive-saved'
            ].map(q => [q, Array.from(document.querySelectorAll(q)).map(e =>
                [e.clientWidth,e.clientHeight])]))""")
            print(
                "Drive diagnostics",
                phone,
                page.url == room_url,
                (
                    "chooser"
                    if await page.get_by_text(
                        re.compile("view in browser|ブラウザで閲覧する", re.IGNORECASE)
                    ).count()
                    else "login"
                    if "/login" in page.url
                    else "team"
                    if "/labteam/" in page.url
                    else "other"
                ),
                info,
                observed[-10:],
                errors[:6],
                flush=True,
            )
            if (
                output is not None
                and page.url == room_url
                and not await page.locator(
                    "#create_post #post_textbox:not(:placeholder-shown)"
                ).count()
                and not await page.locator(
                    "input[type=password]:visible, input[type=email]:visible"
                ).count()
            ):
                await _shot(
                    page,
                    mm,
                    output
                    / (
                        "office-drive-error-phone.png"
                        if phone
                        else "office-drive-error-desktop.png"
                    ),
                )
        raise
    finally:
        await context.close()


async def _open(page, phone=False):
    row = page.locator("button[data-drive=document]:visible").filter(has_text=_NAME)
    if phone:
        await row.tap()
    else:
        await row.click()


async def _upload(page, mm, channel, version, text):
    await page.locator("[data-drive=folder]:visible").fill(_FOLDER)
    await page.locator("[data-drive=file]").set_input_files(
        {"name": _NAME, "mimeType": "text/plain", "buffer": text.encode()}
    )
    endpoint = f"{mm.site}/plugins/{ID}/drive/{channel}"
    async with page.expect_response(
        lambda r: r.url == endpoint and r.request.method == "POST"
    ) as pending:
        await page.locator("[data-drive=save]:visible").click()
    response = await pending.value
    require(response.ok)
    revision = await response.json()
    require(
        revision["channel"] == channel
        and revision["author"] == mm.owner
        and revision["case"] == _FOLDER
        and revision["name"] == _NAME
        and revision["version"] == version
        and revision["digest"] == hashlib.sha256(text.encode()).hexdigest()
    )
    await _open(page)
    return revision["created"]


async def _preview(page, version, text):
    preview = page.locator("[data-drive=preview]:visible")
    await expect(preview).to_have_text(text, timeout=10000)
    require(await preview.text_content() == text)
    if version > 1:
        await expect(page.locator("[data-drive=version]:visible")).to_have_value(str(version))
    await page.evaluate("document.fonts.ready.then(() => true)")
    await preview.scroll_into_view_if_needed()
    return preview


_LAYOUT = """el => {
    const rect = el.getBoundingClientRect();
    let overflow = Math.max(0, document.documentElement.scrollWidth - innerWidth);
    let left = 0, right = innerWidth, top = 0, bottom = innerHeight;
    for (let n = el, i = 0; n && i < 50; n = n.parentElement, ++i) {
        const b = n.getBoundingClientRect(), style = getComputedStyle(n);
        overflow = Math.max(overflow, n.scrollWidth - n.clientWidth);
        if (style.overflowX !== 'visible') {
            left = Math.max(left, b.left);
            right = Math.min(right, b.right);
        }
        if (style.overflowY !== 'visible') {
            top = Math.max(top, b.top);
            bottom = Math.min(bottom, b.bottom);
        }
    }
    for (const control of document.querySelectorAll('[data-drive]')) {
        const b = control.getBoundingClientRect();
        if (b.width && b.height) overflow = Math.max(overflow, -b.left, b.right-innerWidth);
    }
    const range = new Range();
    range.selectNodeContents(el);
    const lines = [...range.getClientRects()].filter(b => b.width && b.height);
    const visible = lines.length > 0 && lines.every(b =>
        b.left >= left-1 && b.right <= right+1 && b.top >= top-1 && b.bottom <= bottom+1 &&
        el.contains(document.elementFromPoint(b.x+b.width/2, b.y+b.height/2)));
    return {width: innerWidth, height: innerHeight, font: parseFloat(getComputedStyle(el).fontSize),
        preview: Math.round(rect.width), overflow, visible};
}"""


async def _capture(page, mm, room_url, output, label, preview):
    require(page.url == room_url)
    body = await page.locator("body").inner_text()
    require(not any(secret and secret in body for secret in mm.csrf.values()))
    require(
        not await page.locator("input[type=password]:visible, input[type=email]:visible").count()
    )
    metrics = await preview.evaluate(_LAYOUT)
    print(f"Drive {label} {metrics}", flush=True)
    require(metrics["visible"] and metrics["overflow"] <= 1)
    require(
        (metrics["width"], metrics["height"])
        == (page.viewport_size["width"], page.viewport_size["height"])
    )
    await _shot(page, mm, output / f"office-drive-{label}.png")


async def _search(page, mm, room_url, output, created):
    await page.locator("[data-drive=back]:visible").click()
    workspace = page.locator("#gc-workspace")
    language = workspace.locator(".gc-dialog-head .gc-language")
    search = workspace.locator("[data-drive=search]")
    results = workspace.locator(".gc-drive-results")
    rows = results.locator("button[data-drive=document]")
    row = rows.filter(has_text=_NAME)
    await expect(search).to_have_accessible_name("案件・ファイル名で検索")
    await expect(language).to_have_text("English")
    await expect(rows.filter(has_text="検査.csv")).to_be_visible()
    await language.click()
    try:
        await expect(workspace).to_have_attribute("lang", "en")
        await expect(language).to_have_text("日本語")
        await expect(search).to_have_accessible_name("Search folders or filenames")
        await expect(rows.filter(has_text="検査.csv")).to_be_visible()
        await search.fill(_FOLDER)
        await expect(rows).to_have_count(1)
        await expect(results.locator("h4")).to_have_text(_FOLDER)
        await expect(row).to_be_visible()
        await search.fill("no-such-file-50317")
        await expect(rows).to_have_count(0)
        await expect(results).to_have_text("No files match this search.")
        await expect(results).to_be_visible()
        await search.fill(_NAME)
        await expect(rows).to_have_count(1)
        await expect(row.locator("strong")).to_have_text(_NAME)
        await expect(row.locator("span")).to_have_text("Version 2")
        stamp = await page.evaluate(
            """ms => new Intl.DateTimeFormat("en", {
                dateStyle:"medium", timeStyle:"short"
            }).format(new Date(ms))""",
            created,
        )
        await expect(row.locator("small")).to_have_text(
            f"You · {stamp} · {len(_LATEST.encode())} B"
        )
        await page.evaluate("document.fonts.ready.then(() => true)")
        await row.scroll_into_view_if_needed()
        await _capture(page, mm, room_url, output, "desktop-en", row)
    finally:
        if await workspace.get_attribute("lang") == "en":
            await language.click()
    await expect(workspace).to_have_attribute("lang", "ja")
    await expect(language).to_have_text("English")
    await expect(search).to_have_accessible_name("案件・ファイル名で検索")
    await expect(row.locator("span")).to_have_text("第2版")
    await expect(row.locator("small")).to_contain_text("自分")
    print(
        "PASS Drive folder, empty and filename searches, English metadata and Japanese return",
        flush=True,
    )


async def _discuss(page, mm, room_url, channel, output):
    async def post_ids():
        return set((await mm.api(f"/channels/{channel}/posts?per_page=100"))["order"])

    async def choose_first():
        await _open(page)
        await _preview(page, 2, _LATEST)
        await page.locator("[data-drive=version]:visible").select_option(value="1")
        await _preview(page, 1, _FIRST)
        await page.locator("[data-drive=discuss]:visible").click()

    attempts = []

    async def prevent_post(route):
        if route.request.method == "POST":
            attempts.append(True)
            await route.abort()
        else:
            await route.continue_()

    await page.route(re.compile(r"/api/v4/posts/?(?:\?.*)?$"), prevent_post)
    before = await post_ids()
    dialog = page.locator("#gc-workspace")
    box = page.locator("#create_post #post_textbox:visible")
    await expect(box).to_have_value("")
    await choose_first()
    await expect(dialog).to_be_hidden()
    prefix = f"@みんな 相談 〔{_FOLDER}／{_NAME}／v1〕 "
    await expect(box).to_have_value(prefix)
    await expect(box).to_be_focused()
    question = "事前に確認したい点は何ですか？"
    await page.keyboard.insert_text(question)
    draft = await box.input_value()
    require(page.url == room_url and draft == prefix + question)
    require(not any(secret and secret in draft for secret in mm.csrf.values()))
    require(not attempts and before == await post_ids())
    await _shot(page, mm, output / "office-drive-desktop-draft-v1.png")

    other = "来週の打ち合わせの準備"
    await box.fill(other)
    await page.locator("#global-header [data-gc-drive-open]:visible").first.click()
    await choose_first()
    await expect(dialog.locator(".gc-feedback")).to_contain_text("入力済み")
    require(await box.input_value() == other)
    await dialog.locator(".gc-dismiss").click()
    await expect(dialog).to_be_hidden()
    require(page.url == room_url and await box.input_value() == other)
    await box.fill("")
    require(before == await post_ids() and not attempts)
    print("PASS Drive v1 reference, editable question, draft preserved, no post", flush=True)


async def _run(browser, mm, room_url, channel, output):
    async with _session(browser, mm, room_url, False, output) as page:
        for version, text in ((1, _FIRST), (2, _LATEST)):
            if version == 2:
                await page.locator("[data-drive=back]:visible").click()
            created = await _upload(page, mm, channel, version, text)
            preview = await _preview(page, version, text)
            await _capture(page, mm, room_url, output, f"desktop-v{version}", preview)
        await _search(page, mm, room_url, output, created)
        await _discuss(page, mm, room_url, channel, output)

    async with _session(browser, mm, room_url, True, output) as page:
        await _open(page, phone=True)
        await _preview(page, 2, _LATEST)
        versions = page.locator("[data-drive=version]:visible")
        await versions.select_option(value="1")
        preview = await _preview(page, 1, _FIRST)
        require(await versions.input_value() == "1")
        await _capture(page, mm, room_url, output, "mobile-v1", preview)
        await versions.select_option(value="2")
        await _preview(page, 2, _LATEST)
        async with page.expect_download() as pending:
            await page.locator("[data-drive=download]:visible").tap()
        download = await pending.value
        path = await download.path()
        require(
            path.stat().st_size == len(_LATEST.encode()) and path.read_bytes() == _LATEST.encode()
        )
        print(
            f"PASS Drive mobile v1 preview and v2 download bytes={path.stat().st_size}", flush=True
        )


async def exercise(mm, room_url: str, channel: str, output: Path) -> None:
    """Keep the empty drive test room separate from the conversation fixtures."""
    try:
        async with asyncio.timeout(225):
            await _target(mm, room_url, channel)
            output.mkdir(parents=True, exist_ok=True)
            async with async_playwright() as pw:
                browser = await lab_chrome(pw)
                try:
                    async with asyncio.timeout(90):
                        await _run(browser, mm, room_url, channel, output)
                    from tools import lab_commands, lab_sidebar

                    team = await mm.api("/teams/name/labteam")
                    office = await mm.api(f"/teams/{team['id']}/channels/name/lab-office")
                    require(office["type"] == "P" and office["id"] != channel)
                    office_url = mm.site + "/labteam/channels/lab-office"
                    await lab_sidebar.prepare(mm, team["id"])
                    for phone in (True, False):
                        async with _session(
                            browser, mm, office_url, phone, output, open_drive=False
                        ) as page:
                            await lab_sidebar.exercise(mm, page, office["id"], output, phone=phone)
                            if not phone:
                                await lab_commands.exercise(mm, page, office["id"], output)

                finally:
                    await browser.close()
    except Exception as exc:  # noqa: BLE001 - keep credentials and response bodies out of CI
        import traceback

        lines = [
            f"{Path(f.filename).name}@{f.lineno}"
            for f in traceback.extract_tb(exc.__traceback__)
            if Path(f.filename).name in {"lab_drive_ui.py", "lab_sidebar.py", "lab_commands.py"}
        ]
        if re.fullmatch(r"desktop_commands_\w+ steps=\[[0-9, ]+\]", str(exc)):
            print(str(exc), flush=True)
        print(f"FAIL drive UI {type(exc).__name__} steps={lines}", flush=True)
        raise RuntimeError(f"drive_ui_{type(exc).__name__}") from None
