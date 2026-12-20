"""Keep the dedicated Mattermost instance ready for use without outgoing mail."""

from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from tools import lab_mattermost


class WorkspaceBannerTests(IsolatedAsyncioTestCase):
    def test_server_explicitly_disables_preview_and_email(self):
        def run(action, *args, **kwargs):
            if action == "inspect":
                return "healthy"
            if action == "port":
                return "127.0.0.1:18065"
            return "lab"

        with (
            patch.object(lab_mattermost, "docker", side_effect=run) as docker,
            lab_mattermost.containers(),
        ):
            pass
        (start,) = [c.args for c in docker.call_args_list if c.args[-1].startswith("mattermost/")]
        for key in ("ENABLEPREVIEWMODEBANNER", "SENDEMAILNOTIFICATIONS"):
            prefix = "MM_EMAILSETTINGS_" + key + "="
            self.assertEqual([v for v in start if v.startswith(prefix)], [prefix + "false"])

    async def test_site_url_reuses_only_the_disposable_docker_port(self):
        address = "http://127.0.0.1:18065"
        mm = lab_mattermost.Lab(address, Mock(base_url=address), admin="synthetic")
        mm.api = AsyncMock(
            side_effect=[{}, {"ServiceSettings": {"SiteURL": address}, "EmailSettings": {}}]
        )
        await mm.configure_site()
        mm.api.assert_any_await(
            "/config/patch", {"ServiceSettings": {"SiteURL": address}}, method="PUT"
        )
        self.assertEqual(mm.api.await_count, 2)
        mm.api = AsyncMock()
        for url in ("https://example.invalid", "http://127.0.0.1:12000", "http://localhost:8065"):
            mm.site = url
            with self.assertRaises(RuntimeError):
                await mm.configure_site()
        mm.api.assert_not_awaited()
        mm.site = address
        mm.api.side_effect = [{}, {"ServiceSettings": {"SiteURL": ""}}]
        with self.assertRaisesRegex(RuntimeError, "SiteURL"):
            await mm.configure_site()

    async def test_header_detects_a_different_prompt_in_the_same_position(self):
        try:
            from tools.lab_office_screen import _Failure, _header_clear
        except ModuleNotFoundError as exc:
            if exc.name == "playwright":
                self.skipTest("Install the browser extra for capture tests")
            raise
        for view in ("desktop", "mobile"):
            path = SimpleNamespace(stem="office-" + view)
            page = Mock(evaluate=AsyncMock(return_value="denied"))
            page.locator.return_value.evaluate = AsyncMock(side_effect=[3, 43])
            await _header_clear(page, path)
            with self.assertRaisesRegex(_Failure, "office_displaced_header"):
                await _header_clear(page, path)

    async def test_capture_rejects_setup_notice_in_either_language(self):
        try:
            from tools.lab_office_screen import _Failure, _shot
        except ModuleNotFoundError as exc:
            if exc.name == "playwright":
                self.skipTest("Install the browser extra for capture tests")
            raise
        mm = SimpleNamespace(site="http://127.0.0.1:18065", admin="", token="", other="")
        page = Mock(url=mm.site + "/labteam/channels/design", screenshot=AsyncMock())
        body = page.locator.return_value
        for text in (
            "プレビューモード: 電子メール通知は設定されていません。",
            "Preview Mode: Email notifications have not been configured",
            "システムコンソールでサイトURLを設定してください。",
            "Please set the Site URL in the System Console.",
        ):
            with self.subTest(text=text):
                body.inner_text = AsyncMock(return_value=text)
                with self.assertRaisesRegex(_Failure, "office_setup_notice"):
                    await _shot(page, mm, "screen.png")
        page.screenshot.assert_not_awaited()
        body.inner_text = AsyncMock(return_value="You are offline. Check your connection.")
        await _shot(page, mm, "screen.png")
        page.screenshot.assert_awaited_once()
