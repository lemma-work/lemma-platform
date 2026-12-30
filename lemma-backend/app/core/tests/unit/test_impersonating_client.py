"""The impersonating fetch path.

`web_fetch` reads pages from the backend process, through a client that replays
a browser TLS fingerprint. That makes it a server-side fetcher pointed at a URL
the model chose, which is the same shape as the connector case in
`test_url_guard.py` and needs the same guarantees: every hop re-validated, and a
body that cannot grow without bound.

The guard logic itself is tested there. What is tested here is that this client
actually routes through it, because the failure mode is silent — a redirect
followed inside libcurl would never reach `assert_safe_url` at all.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import pytest

from app.core.net.impersonating_client import (
    HttpStatusError,
    PageUnreachableError,
    close_impersonating_client,
    fetch_guarded_impersonated,
    get_impersonating_client,
)
from app.core.net.url_guard import GuardPolicy, UnsafeUrlError

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]


class _FakeResponse:
    def __init__(self, status_code: int, headers: dict, chunks: list[bytes]):
        self.status_code = status_code
        self.headers = headers
        self._chunks = chunks
        self.consumed = 0

    async def aiter_content(self):
        for chunk in self._chunks:
            self.consumed += 1
            yield chunk


class _FakeSession:
    """Stands in for `curl_cffi.requests.AsyncSession`.

    Records every URL it was asked for, so a test can assert that a hop the
    guard should have refused was never actually requested.
    """

    def __init__(self, responses: dict[str, _FakeResponse]):
        self._responses = responses
        self.requested: list[str] = []
        self.last_response: _FakeResponse | None = None

    def stream(self, method: str, url: str, **kwargs):
        # Sync call returning an async context manager, like the real
        # `AsyncSession.stream` — so the caller can `async with` it directly.
        self.requested.append(url)
        response = self._responses.get(url) or _FakeResponse(200, {}, [b"<html/>"])
        self.last_response = response
        return self._hold(response)

    @asynccontextmanager
    async def _hold(self, response: _FakeResponse):
        yield response


@pytest.fixture(autouse=True)
def _names_resolve(monkeypatch):
    """Every name is public, whatever network the suite runs on."""

    async def getaddrinfo(_self, _host, port, **_kwargs):
        return [(2, 1, 6, "", ("93.184.215.14", port))]

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", getaddrinfo)


async def _fetch(session: _FakeSession, url: str, **kwargs):
    return await fetch_guarded_impersonated(url, timeout=5, session=session, **kwargs)


def _redirect(location: str) -> _FakeResponse:
    return _FakeResponse(302, {"location": location}, [])


class TestTheConnectionIsPinned:
    """Through real curl: only it can say which address it used."""

    @staticmethod
    async def _served(resolver, answers: list[list[str]], **kwargs):
        seen: list[bytes] = []

        async def answer(reader, writer):
            seen.append(await reader.readuntil(b"\r\n\r\n"))
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
            await writer.drain()
            writer.close()

        server = await asyncio.start_server(answer, "127.0.0.1", 0)
        async with server:
            port = server.sockets[0].getsockname()[1]
            asked = resolver(answers)
            url = f"http://pinned.invalid:{port}/"
            try:
                return (
                    await fetch_guarded_impersonated(
                        url, max_bytes=1000, timeout=5, **kwargs
                    ),
                    seen,
                    asked,
                )
            finally:
                await close_impersonating_client()

    @pytest.fixture
    def resolver(self, monkeypatch):
        for name in ("http_proxy", "https_proxy", "all_proxy", "no_proxy"):
            monkeypatch.delenv(name, raising=False)
            monkeypatch.delenv(name.upper(), raising=False)

        def install(answers: list[list[str]]) -> list[str]:
            asked: list[str] = []

            async def getaddrinfo(_self, host, port, **_kwargs):
                answer = answers[min(len(asked), len(answers) - 1)]
                asked.append(host)
                return [(2, 1, 6, "", (address, port)) for address in answer]

            monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", getaddrinfo)
            return asked

        return install

    async def test_curl_connects_to_the_address_that_was_checked(self, resolver):
        """`.invalid` resolves nowhere, so curl can only have been told where."""
        page, seen, asked = await self._served(
            resolver,
            [["127.0.0.1"], ["10.0.0.5"]],
            policy=GuardPolicy(allow_private=True, allow_http=True),
        )

        assert page.body == b"ok"
        assert b"host: pinned.invalid:" in seen[0].lower()
        assert asked == ["pinned.invalid"]

    async def test_fetches_at_the_same_time_keep_their_own_addresses(self, resolver):
        policy = GuardPolicy(allow_private=True, allow_http=True)
        names = [f"site{n}.invalid" for n in range(8)]
        all_waiting = asyncio.Barrier(len(names))

        async def answer(reader, writer):
            head = await reader.readuntil(b"\r\n\r\n")
            name = head.lower().split(b"host: ")[1].split(b":")[0]
            await all_waiting.wait()
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(name))
            writer.write(name)
            await writer.drain()
            writer.close()

        resolver([["127.0.0.1"]])
        server = await asyncio.start_server(answer, "127.0.0.1", 0)
        async with server:
            port = server.sockets[0].getsockname()[1]
            try:
                pages = await asyncio.gather(
                    *(
                        fetch_guarded_impersonated(
                            f"http://{name}:{port}/",
                            max_bytes=1000,
                            timeout=5,
                            policy=policy,
                        )
                        for name in names
                    )
                )
            finally:
                await close_impersonating_client()
        assert [page.body.decode() for page in pages] == names

    @pytest.mark.parametrize("host", ["bücher.invalid", "BÜCHER.invalid."])
    async def test_an_international_name_is_pinned_too(self, resolver, host):
        """curl looks these up in punycode: a pin under any other spelling is
        ignored, and curl goes and finds an address of its own."""
        seen: list[bytes] = []

        async def answer(reader, writer):
            head = await reader.readuntil(b"\r\n\r\n")
            seen.append(head)
            if b"GET /moved" in head:
                body = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"
            else:
                body = (
                    f"HTTP/1.1 302 Found\r\nLocation: http://straße.invalid:{port}"
                    "/moved\r\nContent-Length: 0\r\n\r\n"
                ).encode()
            writer.write(body)
            await writer.drain()
            writer.close()

        asked = resolver([["127.0.0.1"]])
        server = await asyncio.start_server(answer, "127.0.0.1", 0)
        async with server:
            port = server.sockets[0].getsockname()[1]
            try:
                page = await fetch_guarded_impersonated(
                    f"http://{host}:{port}/",
                    max_bytes=1000,
                    timeout=5,
                    policy=GuardPolicy(allow_private=True, allow_http=True),
                )
            finally:
                await close_impersonating_client()

        assert page.body == b"ok"
        assert [name.rstrip(".") for name in asked] == [
            "xn--bcher-kva.invalid",
            "xn--strae-oqa.invalid",
        ]
        assert len(seen) == 2

    @pytest.mark.parametrize(
        "url", ["https://ex%61mple.com/", "https://exa\\mple.com/", "https://a..ü/"]
    )
    async def test_a_host_readers_may_disagree_about_is_refused(self, url):
        session = _FakeSession({})
        with pytest.raises(UnsafeUrlError) as refused:
            await _fetch(session, url, max_bytes=1000)
        assert refused.value.reason == "invalid_host"
        assert session.requested == []

    @pytest.mark.parametrize("userinfo", ["@", ":@", "me@", "me:secret@"])
    @pytest.mark.parametrize("redirected", [False, True])
    async def test_anything_before_the_host_is_refused(self, userinfo, redirected):
        """Even when empty: it kept the name from being put in curl's form."""
        url = f"http://{userinfo}bücher.example/"
        session = _FakeSession({"https://example.com/a": _redirect(url)})
        start = "https://example.com/a" if redirected else url

        with pytest.raises(UnsafeUrlError) as refused:
            await _fetch(session, start, max_bytes=1000)

        assert refused.value.reason == "credentials_in_url"
        assert session.requested == (["https://example.com/a"] if redirected else [])

    async def test_a_name_that_resolves_nowhere_is_never_handed_to_curl(self, resolver):
        resolver([[]])
        session = _FakeSession({})
        with pytest.raises(PageUnreachableError):
            await _fetch(
                session,
                "https://nowhere.invalid/",
                max_bytes=1000,
                policy=GuardPolicy(allow_unresolvable=True),
            )
        assert session.requested == []


class TestRedirectsAreRevalidated:
    async def test_a_redirect_into_the_private_network_is_refused(self):
        """The whole reason redirects are followed here rather than in libcurl:
        a public URL that answers `302 -> 10.0.0.5` is how a fetcher gets walked
        onto the internal network."""
        session = _FakeSession(
            {"https://example.com/a": _redirect("http://10.0.0.5/admin")}
        )

        with pytest.raises(UnsafeUrlError) as excinfo:
            await _fetch(session, "https://example.com/a", max_bytes=1000)

        assert excinfo.value.reason == "private_address"
        # The refusal has to happen before the request, not after it.
        assert session.requested == ["https://example.com/a"]

    async def test_the_metadata_service_is_refused_through_a_redirect(self):
        session = _FakeSession(
            {"https://example.com/a": _redirect("http://169.254.169.254/latest/")}
        )

        with pytest.raises(UnsafeUrlError) as excinfo:
            await _fetch(session, "https://example.com/a", max_bytes=1000)
        assert excinfo.value.reason == "link_local_address"

    async def test_a_relative_redirect_is_resolved_against_the_current_hop(self):
        """`Location` is allowed to be relative, and a naive implementation
        would validate the relative string and then request something else."""
        session = _FakeSession(
            {
                "https://example.com/a": _redirect("/b"),
                "https://example.com/b": _FakeResponse(
                    200, {"content-type": "text/html"}, [b"<html>ok</html>"]
                ),
            }
        )

        result = await _fetch(session, "https://example.com/a", max_bytes=1000)

        assert result.body == b"<html>ok</html>"
        assert result.final_url == "https://example.com/b"
        assert session.requested == ["https://example.com/a", "https://example.com/b"]

    async def test_a_redirect_without_a_location_is_refused(self):
        session = _FakeSession({"https://example.com/a": _FakeResponse(302, {}, [])})

        with pytest.raises(UnsafeUrlError) as excinfo:
            await _fetch(session, "https://example.com/a", max_bytes=1000)
        assert excinfo.value.reason == "invalid_redirect"

    async def test_the_hop_limit_is_enforced(self):
        session = _FakeSession(
            {
                "https://example.com/a": _redirect("https://example.com/b"),
                "https://example.com/b": _redirect("https://example.com/c"),
                "https://example.com/c": _redirect("https://example.com/d"),
                "https://example.com/d": _redirect("https://example.com/e"),
            }
        )

        with pytest.raises(UnsafeUrlError) as excinfo:
            await _fetch(
                session, "https://example.com/a", max_bytes=1000, max_redirects=3
            )
        assert excinfo.value.reason == "too_many_redirects"


class TestTheBodyIsBounded:
    async def test_the_body_is_cut_off_during_the_transfer(self):
        """A host that advertises a small response and sends a large one should
        cost us `max_bytes`, not its whole body — so the cap has to stop the
        iteration, not measure what was already buffered."""
        chunks = [b"x" * 100] * 50
        response = _FakeResponse(200, {"content-type": "text/html"}, chunks)
        session = _FakeSession({"https://example.com/big": response})

        with pytest.raises(UnsafeUrlError) as excinfo:
            await _fetch(session, "https://example.com/big", max_bytes=500)

        assert excinfo.value.reason == "response_too_large"
        # Stopped early rather than reading all fifty chunks.
        assert response.consumed == 6
        assert response.consumed < len(chunks)

    async def test_a_body_within_the_cap_is_returned_whole(self):
        session = _FakeSession(
            {
                "https://example.com/ok": _FakeResponse(
                    200, {"content-type": "text/html; charset=utf-8"}, [b"ab", b"cd"]
                )
            }
        )

        result = await _fetch(session, "https://example.com/ok", max_bytes=1000)

        assert result.body == b"abcd"
        assert result.content_type == "text/html; charset=utf-8"


class TestStatusHandling:
    async def test_a_refused_page_reports_its_status(self):
        """The caller turns this into "escalate to the browser", so the status
        has to survive rather than becoming a generic transport error."""
        session = _FakeSession({"https://example.com/x": _FakeResponse(403, {}, [])})

        with pytest.raises(HttpStatusError) as excinfo:
            await _fetch(session, "https://example.com/x", max_bytes=1000)
        assert excinfo.value.status_code == 403
        assert "403" in str(excinfo.value)


class TestTheClientIsProcessWide:
    async def test_the_session_is_built_once(self):
        """`check_io_hygiene`'s process-lifetime rule in test form: building a
        libcurl session per call would throw away every kept-alive connection."""
        try:
            first = get_impersonating_client()
            second = get_impersonating_client()
            assert first is second
        finally:
            # This is the one test that builds the real thing; leaving it open
            # leaks a libcurl handle into the rest of the suite.
            await close_impersonating_client()
