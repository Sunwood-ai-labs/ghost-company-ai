"""Read an operator-approved static site in a fresh, optionally visible desktop tab."""

import asyncio
import ipaddress
import re
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from ..briefs import Brief, page_links
from . import sources
from .engine import BrowserError, Engine, Observation, Selection, require


@dataclass(frozen=True)
class Registered(Selection):
    source: sources.Source


def register(engine: Engine, alias: str) -> Registered:
    try:
        source = sources.load(engine.root.parent, alias)
    except ValueError:
        raise BrowserError("登録した公開ページを確認してください。") from None
    return Registered("public", engine.policy("public").revision, source)


def validate(engine: Engine, selected: Registered, read: bool) -> None:
    require(selected.profile_id == "public")
    policy = engine.validate(selected, read)
    if read and policy.catalog != selected.source.revision:
        raise BrowserError("登録先が変わりました。管理画面で公開ページの共有を確認してください。")
    require(register(engine, selected.source.alias) == selected)


def parse(question: str, source: sources.Source) -> tuple[int, str]:
    if not question.startswith("["):
        return 0, question
    match = re.fullmatch(r"\[([1-9][0-9]?)\]\s+(\S.*)", question, re.DOTALL)
    if not match or int(match[1]) > len(source.links):
        raise BrowserError("!check で確認した番号と質問を指定してください。")
    return int(match[1]), match[2]


async def public_address(host: str) -> str:
    try:
        rows = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        addresses = [ipaddress.ip_address(row[4][0]) for row in rows]
        require(
            addresses
            and all(
                ip.is_global
                and not ip.is_multicast
                and not ip.is_reserved
                and not getattr(ip, "ipv4_mapped", None)
                for ip in addresses
            )
        )
        return str(next((ip for ip in addresses if ip.version == 4), addresses[0]))
    except (OSError, ValueError):
        raise BrowserError("公開ページの接続先を確認できません。") from None


async def download(url: str, address: str) -> bytes:
    # Pin the validated address. TLS still authenticates the operator's hostname.
    # Never let a redirect, a new DNS answer, a proxy, or the browser select the next host.
    parts = urlsplit(url)
    host = parts.hostname
    target = f"[{address}]" if ":" in address else address
    async with (
        httpx.AsyncClient(trust_env=False, timeout=12, follow_redirects=False) as client,
        client.stream(
            "GET",
            f"https://{target}{parts.path}",
            headers={"Host": host, "Accept": "text/html", "Accept-Encoding": "identity"},
            extensions={"sni_hostname": host},
        ) as response,
    ):
        require(response.status_code == 200)
        require(
            response.headers.get("content-type", "").split(";")[0].strip().lower() == "text/html"
        )
        require(response.headers.get("content-encoding", "identity").lower() == "identity")
        data = bytearray()
        async for chunk in response.aiter_raw(65536):
            require(len(data) + len(chunk) <= 2 * 1024 * 1024)
            data.extend(chunk)
        require(data)
        return bytes(data)


async def _links(page, source):
    # The DOM supplies a clickable element, never a new network destination.
    anchors = page.locator("a[href]")
    matches = await anchors.evaluate_all(
        """(elements, links) => {
        const found = {};
        elements.forEach((a,i) => {
            const key = links.indexOf(a.href)+1;
            if (!key || found[key] !== undefined || a.hasAttribute('download') ||
                (a.target && a.target.toLowerCase() !== '_self') || a.hasAttribute('ping') ||
                !a.getClientRects().length || getComputedStyle(a).visibility !== 'visible') return;
            found[key] = i;
        });
        return found;
    }""",
        list(source.links),
    )
    return {int(key): anchors.nth(index) for key, index in matches.items()}


async def visit(
    engine: Engine, selected: Registered, index: int, *, read: bool
) -> Brief | Observation:
    validate(engine, selected, read)
    source = selected.source
    require(0 <= index <= len(source.links))
    async with asyncio.timeout(50):
        address = await public_address(urlsplit(source.start).hostname)
        validate(engine, selected, read)
        async with engine.context("public", registered=True) as ctx:
            page = ctx.pages[0]
            page.set_default_timeout(16000)
            expected = source.start
            shown = ""
            failed = False

            async def route_document(route):
                nonlocal expected, shown, failed
                request = route.request
                if request.resource_type != "document":
                    await route.abort()
                    return
                if (
                    not expected
                    or request.method != "GET"
                    or request.url != expected
                    or request.frame != page.main_frame
                    or request.redirected_from
                ):
                    failed = True
                    await route.abort()
                    return
                url, expected = expected, ""
                try:
                    validate(engine, selected, read)
                    data = await download(url, address)
                    validate(engine, selected, read)
                    shown = url
                    await route.fulfill(
                        status=200,
                        content_type="text/html; charset=utf-8",
                        body=data,
                        headers={
                            "Content-Security-Policy": "default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
                            "Referrer-Policy": "no-referrer",
                        },
                    )
                except (OSError, httpx.HTTPError, ValueError):
                    failed = True
                    await route.abort()

            async def verify(url):
                require(not failed and shown == url and not expected and len(ctx.pages) == 1)
                require(
                    page.url == url
                    and not await page.locator('meta[http-equiv="refresh" i]').count()
                )
                validate(engine, selected, read)

            await ctx.route("**/*", route_document)
            await page.goto(source.start, wait_until="domcontentloaded")
            await verify(source.start)
            links = await _links(page, source)
            destination = source.start
            if index:
                require(index in links and await links[index].is_visible())
                destination = source.links[index - 1]
                expected = destination
                await links[index].click()
                await verify(destination)
            if read:
                result = await Observation.capture(page, destination.removeprefix("https://"))
            else:
                result = page_links(
                    source.alias, {i: urlsplit(source.links[i - 1]).path for i in links}
                )
            await verify(destination)
        validate(engine, selected, read)
        return result
