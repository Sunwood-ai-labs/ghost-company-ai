"""Exercise the registered-page HTTP boundary entirely in memory."""

import unittest
from unittest.mock import patch

import httpx

from ghostco.browser import visits


class Body(httpx.AsyncByteStream):
    def __init__(self, chunks):
        self.chunks = chunks

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk


class RegisteredFetchTests(unittest.IsolatedAsyncioTestCase):
    async def fetch(self, address="192.0.2.10", *, status=200, headers=None, chunks=(b"page",)):
        self.requests = []
        client = httpx.AsyncClient

        def respond(request):
            self.requests.append(request)
            self.assertEqual(len(self.requests), 1)
            return httpx.Response(
                status,
                headers={"content-type": "text/html; charset=utf-8", **(headers or {})},
                stream=Body(chunks),
            )

        def offline(**options):
            self.assertIs(options.get("trust_env"), False)
            self.assertIsNone(options.get("proxy"))
            self.assertFalse(options.get("mounts"))
            return client(transport=httpx.MockTransport(respond), **options)

        with patch.object(visits.httpx, "AsyncClient", offline):
            return await visits.download("https://docs.example.org/guide/start", address)

    async def test_pinned_get_preserves_host_and_sni(self):
        for address, target in [
            ("192.0.2.10", "192.0.2.10"),
            ("2001:db8::10", "[2001:db8::10]"),
        ]:
            with self.subTest(address=address):
                self.assertEqual(await self.fetch(address), b"page")
                (request,) = self.requests
                self.assertEqual(request.method, "GET")
                self.assertEqual(str(request.url), f"https://{target}/guide/start")
                self.assertEqual(request.headers["host"], "docs.example.org")
                self.assertEqual(request.extensions["sni_hostname"], "docs.example.org")
                self.assertEqual(request.headers["accept-encoding"], "identity")
                for header in ("authorization", "proxy-authorization", "cookie"):
                    self.assertNotIn(header, request.headers)

    async def test_redirect_rejected_without_second_request(self):
        with self.assertRaises(visits.BrowserError):
            await self.fetch(status=302, headers={"location": "https://other.example.org/"})
        self.assertEqual(len(self.requests), 1)

    async def test_streamed_size_limit(self):
        chunk = b"x" * 65536
        maximum = (chunk,) * 32
        self.assertEqual(await self.fetch(chunks=maximum), chunk * 32)
        with self.assertRaises(visits.BrowserError):
            await self.fetch(chunks=maximum + (b"!",))

    async def test_empty_body_rejected(self):
        with self.assertRaises(visits.BrowserError):
            await self.fetch(chunks=())

    async def test_unexpected_type_or_encoding_rejected(self):
        for headers in ({"content-type": "application/json"}, {"content-encoding": "gzip"}):
            with self.subTest(headers=headers), self.assertRaises(visits.BrowserError):
                await self.fetch(headers=headers)
