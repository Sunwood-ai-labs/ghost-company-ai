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
        ):
            with self.subTest(text=text):
                body.inner_text = AsyncMock(return_value=text)
                with self.assertRaisesRegex(_Failure, "office_email_preview"):
                    await _shot(page, mm, "screen.png")
        page.screenshot.assert_not_awaited()
        body.inner_text = AsyncMock(return_value="You are offline. Check your connection.")
        await _shot(page, mm, "screen.png")
        page.screenshot.assert_awaited_once()
