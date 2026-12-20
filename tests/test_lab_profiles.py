"""Offline regression checks for the disposable Mattermost profile setup."""

from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, call, patch

from tools import lab_speakers

SITE = "http://127.0.0.1:18065"
PNG = b"\x89PNG\r\n\x1a\n"
SPEAKERS = {"Research": "r", "Dev": "d", "QA": "q"}
PROFILES = {
    "c": ("coordinator", "rin", True),
    "r": ("research", "shiori", True),
    "d": ("dev", "takumi", True),
    "q": ("qa", "mio", True),
    "o": ("ceo", "ceo", False),
    "t": ("observer", "observer", False),
}


class LabProfilesTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.users = {}
        self.images = {}
        portraits = {}
        for uid, (role, name, bot) in PROFILES.items():
            self.users[f"/users/{uid}"] = {"id": uid, "username": name, "is_bot": bot}
            image = PNG + role.encode()
            portraits[role] = image
            self.images[f"/api/v4/users/{uid}/image"] = image
        self.users["/users/me"] = self.users["/users/o"].copy()
        observer = portraits.pop("observer")
        self.render = self.enterContext(
            patch.object(lab_speakers, "render", return_value=portraits)
        )
        self.badges = self.enterContext(
            patch.object(lab_speakers, "observer_badge", return_value=observer)
        )
        self.client = SimpleNamespace(
            base_url=SITE + "/",
            post=AsyncMock(return_value=SimpleNamespace(is_success=True)),
            get=AsyncMock(side_effect=self.read_image),
        )
        self.mm = SimpleNamespace(
            site=SITE,
            client=self.client,
            admin="fixture",
            bot="c",
            owner="o",
            third="t",
            api=AsyncMock(side_effect=self.users.__getitem__),
        )

    def read_image(self, path, **kwargs):
        return SimpleNamespace(is_success=True, content=self.images[path])

    async def rejected(self):
        with self.assertRaises(ValueError):
            await lab_speakers.set_lab_avatars(self.mm, SPEAKERS)

    async def test_reject_external_or_redirected_client(self):
        other = "https://example.invalid"
        for site, base in ((other, other), (SITE, other), (SITE, SITE + "/proxy")):
            with self.subTest(site=site, base=base):
                self.mm.site, self.client.base_url = site, base
                await self.rejected()
                self.mm.api.assert_not_awaited()
                self.client.post.assert_not_awaited()

    async def test_wrong_admin(self):
        self.users["/users/me"]["username"] = "observer"
        await self.rejected()
        self.render.assert_not_awaited()
        self.client.post.assert_not_awaited()

    async def test_wrong_bot_name(self):
        self.users["/users/c"]["username"] = "other"
        await self.rejected()
        self.client.post.assert_not_awaited()

    async def test_human_in_bot_slot(self):
        self.users["/users/c"]["is_bot"] = False
        await self.rejected()
        self.client.post.assert_not_awaited()

    async def test_bot_in_human_slot(self):
        self.users["/users/t"]["is_bot"] = True
        await self.rejected()
        self.client.post.assert_not_awaited()

    async def test_mismatched_admin_id(self):
        self.users["/users/me"]["id"] = "t"
        await self.rejected()
        self.client.post.assert_not_awaited()

    async def test_duplicate_participant(self):
        self.mm.third = self.mm.owner
        await self.rejected()
        self.client.post.assert_not_awaited()

    async def test_six_uploads_and_readbacks(self):
        await lab_speakers.set_lab_avatars(self.mm, SPEAKERS)
        self.render.assert_awaited_once_with()
        self.badges.assert_awaited_once_with()
        headers = {"Authorization": "Bearer fixture"}
        self.assertCountEqual(
            self.client.post.await_args_list,
            [
                call(path, headers=headers, files={"image": ("avatar.png", image, "image/png")})
                for path, image in self.images.items()
            ],
        )
        self.assertCountEqual(
            self.client.get.await_args_list,
            [call(path, headers=headers) for path in self.images],
        )

    async def test_upload_failure(self):
        self.client.post.return_value.is_success = False
        await self.rejected()
        self.client.get.assert_not_awaited()

    async def test_read_failure(self):
        self.client.get.side_effect = None
        self.client.get.return_value = SimpleNamespace(is_success=False, content=PNG + b"error")
        await self.rejected()

    async def test_non_png_readback(self):
        self.images["/api/v4/users/d/image"] = b"not a png"
        await self.rejected()

    async def test_duplicate_readback(self):
        self.images["/api/v4/users/d/image"] = self.images["/api/v4/users/r/image"]
        await self.rejected()

    async def test_swapped_distinct_readbacks(self):
        """Six distinct PNGs can still belong to the wrong profiles."""
        dev, research = "/api/v4/users/d/image", "/api/v4/users/r/image"
        self.images[dev], self.images[research] = self.images[research], self.images[dev]
        await self.rejected()
