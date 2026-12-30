"""Connections go to the address that was checked, not to a second lookup.

The name server is the attacker's here: it answers the check with a public
address and the connection with an internal one. So these drive a real client
down to the socket, with only the resolver replaced.
"""

from __future__ import annotations

import asyncio
import socket
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import httpcore
import httpx
import httpx2
import pytest

from app.core.net import http_client
from app.core.net.pinned_transport import (
    IPAddress,
    PinnedTransport,
    policy_address_check,
)
from app.core.net.pinned_transport2 import PinnedTransport2
from app.core.net.url_guard import GuardPolicy, UnsafeUrlError, assert_safe_url

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]

STRICT = GuardPolicy(allow_private=False, allow_http=True, allow_unresolvable=False)
PUBLIC = "93.184.215.14"

type AnyClient = httpx.AsyncClient | httpx2.AsyncClient
type Resolver = Callable[..., None]


def _allow_all(_host: str, _port: int, _address: IPAddress) -> None:
    return None


def _client(stack: str, check=None) -> AnyClient:
    accepted = check or policy_address_check(STRICT)
    if stack == "httpx":
        return httpx.AsyncClient(
            transport=PinnedTransport(accepted, limits=httpx.Limits()), timeout=5
        )
    return httpx2.AsyncClient(
        transport=PinnedTransport2(accepted, limits=httpx2.Limits()), timeout=5
    )


@pytest.fixture
def resolves(monkeypatch) -> Resolver:
    """Answer lookups in turn; the last answer repeats."""

    def install(*answers: list[str]) -> list[str]:
        asked: list[str] = []

        async def getaddrinfo(_self, host, port, **_kwargs):
            answer = answers[min(len(asked), len(answers) - 1)]
            asked.append(host)
            return [
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))
                for address in answer
            ]

        monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", getaddrinfo)
        return asked

    return install


@asynccontextmanager
async def _server() -> AsyncIterator[tuple[int, list[bytes]]]:
    seen: list[bytes] = []

    async def answer(reader, writer):
        seen.append(await reader.readuntil(b"\r\n\r\n"))
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok"
        )
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(answer, "127.0.0.1", 0)
    async with server:
        yield server.sockets[0].getsockname()[1], seen


@pytest.mark.parametrize("stack", ["httpx", "httpx2"])
async def test_a_name_that_changes_after_the_check_is_refused(stack, resolves):
    async with _server() as (port, seen):
        resolves([PUBLIC], ["127.0.0.1"])
        url = f"http://rebind.example:{port}/"
        await assert_safe_url(url, policy=STRICT)

        async with _client(stack) as client:
            with pytest.raises(UnsafeUrlError) as refused:
                await client.get(url)

    assert refused.value.reason == "loopback_address"
    assert seen == []


@pytest.mark.parametrize("stack", ["httpx", "httpx2"])
async def test_one_internal_address_among_public_ones_is_refused(stack, resolves):
    resolves([PUBLIC, "10.0.0.5"])
    async with _client(stack) as client:
        with pytest.raises(UnsafeUrlError):
            await client.get("http://mixed.example/")


@pytest.mark.parametrize("stack", ["httpx", "httpx2"])
async def test_the_request_still_carries_the_name_and_looks_it_up_once(stack, resolves):
    async with _server() as (port, seen):
        asked = resolves(["127.0.0.1"])
        async with _client(stack, _allow_all) as client:
            response = await client.get(f"http://named.example:{port}/")

    assert response.status_code == 200
    assert f"Host: named.example:{port}".lower().encode() in seen[0].lower()
    assert asked[0] == "named.example"
    assert asked.count("named.example") == 1


@pytest.mark.parametrize("stack", ["httpx", "httpx2"])
async def test_a_redirect_to_an_internal_address_is_refused(stack, resolves):
    async def redirect(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(
            b"HTTP/1.1 302 Found\r\nLocation: http://169.254.169.254/\r\n"
            b"Content-Length: 0\r\nConnection: close\r\n\r\n"
        )
        await writer.drain()
        writer.close()

    def only_loopback(host: str, port: int, address: IPAddress) -> None:
        if not address.is_loopback:
            policy_address_check(STRICT)(host, port, address)

    server = await asyncio.start_server(redirect, "127.0.0.1", 0)
    async with server:
        port = server.sockets[0].getsockname()[1]
        async with _client(stack, only_loopback) as client:
            with pytest.raises(UnsafeUrlError) as refused:
                await client.get(f"http://127.0.0.1:{port}/", follow_redirects=True)

    assert refused.value.reason == "link_local_address"


@pytest.mark.parametrize("stack", ["httpx", "httpx2"])
async def test_the_next_address_is_tried_when_one_refuses(stack, resolves):
    async with _server() as (port, _seen):
        # Nothing listens on ::1 at this port, so the first attempt is refused.
        resolves(["::1", "127.0.0.1"])
        async with _client(stack, _allow_all) as client:
            response = await client.get(f"http://two.example:{port}/")
    assert response.status_code == 200


@pytest.mark.parametrize(
    ("stack", "error"),
    [("httpx", httpx.ConnectError), ("httpx2", httpx2.ConnectError)],
)
async def test_a_name_that_does_not_resolve_is_the_stacks_own_error(
    stack, error, monkeypatch
):
    async def nothing(*_args, **_kwargs):
        raise socket.gaierror(socket.EAI_NONAME, "not known")

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", nothing)
    async with _client(stack) as client:
        with pytest.raises(error):
            await client.get("http://nowhere.example/")


@pytest.fixture
def proxy_env(monkeypatch):
    """The proxy settings a deployment might have, starting from none."""
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    # `getproxies` falls back to the machine's own settings when it finds none.
    monkeypatch.setenv("NO_PROXY", "direct.example")
    return monkeypatch.setenv


async def _guarded_transport(url: str) -> httpx.AsyncBaseTransport:
    await http_client.close_shared_http_client()
    try:
        return http_client.get_guarded_http_client()._transport_for_url(httpx.URL(url))
    finally:
        await http_client.close_shared_http_client()


async def test_a_deployment_behind_a_proxy_keeps_its_proxy(proxy_env):
    proxy_env("HTTPS_PROXY", "http://proxy.example:3128")
    transport = await _guarded_transport("https://models.example/")
    assert not isinstance(transport, PinnedTransport)
    assert isinstance(transport._pool, httpcore.AsyncHTTPProxy)


@pytest.mark.parametrize(
    "url",
    [
        "http://models.example/",  # only https has a proxy
        "https://direct.example/",  # NO_PROXY
    ],
)
async def test_what_a_proxy_does_not_carry_is_still_pinned(proxy_env, url):
    proxy_env("HTTPS_PROXY", "http://proxy.example:3128")
    assert isinstance(await _guarded_transport(url), PinnedTransport)


async def test_the_guarded_client_is_pinned_and_the_shared_one_is_not(proxy_env):
    await http_client.close_shared_http_client()
    guarded = http_client.get_guarded_http_client()
    assert isinstance(guarded._transport, PinnedTransport)
    assert guarded is http_client.get_guarded_http_client()
    assert not isinstance(
        http_client.get_shared_http_client()._transport, PinnedTransport
    )

    await http_client.close_shared_http_client()

    assert guarded.is_closed
