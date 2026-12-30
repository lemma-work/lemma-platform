"""Fetch a public page as a real browser would, without being one.

Sites that gate scripted clients do it on the TLS handshake -- the JA3/JA4
fingerprint of the cipher list, extension order and HTTP/2 SETTINGS frame -- and
that happens *before* the first header is read. So a browser-shaped
``User-Agent`` cannot help: by the time the server sees it, it has already
decided. Measured on fifteen ordinary research URLs, the plain client got seven;
this one gets ten, and the three it rescues (Britannica, Reuters, Medium) each
used to cost a ~5s browser render in the sandbox to read a static article.

``curl_cffi`` is libcurl patched to replay a real Chrome fingerprint, which is
what closes that gap. It is a genuinely async client, so nothing here needs
:func:`app.core.concurrency.offload.run_blocking`.

This grants no reach the platform did not already have -- the sandbox runs a
headed Chrome against these same URLs on the fallback path. It just stops us
starting a browser to read an article.

Redirects are followed *here*, one hop at a time, with
:func:`app.core.net.url_guard.checked_addresses` re-run on every hop, because a
public URL answering ``302 -> 169.254.169.254`` is the obvious way past a check
that only looked at what the caller typed. That is the same contract
:func:`app.core.net.url_guard.fetch_guarded` provides for httpx; it could not be
reused directly because it is written against ``httpx.Response``. The validation
itself is not reimplemented -- only the loop is.

curl is told which address to use on each hop: one the guard just accepted. Left
to look the name up again it could be given a different answer.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING
from urllib.parse import urljoin, urlsplit, urlunsplit

import idna

from app.core.config import settings
from app.core.log.log import get_logger
from app.core.net.url_guard import GuardPolicy, UnsafeUrlError, checked_addresses

if TYPE_CHECKING:
    from curl_cffi.requests import AsyncSession

logger = get_logger(__name__)

# curl_cffi is imported where it is used, not at module scope. It pulls in ~60
# modules through cffi, and `web_fetch` is a tool the agent reaches for
# occasionally -- not something on the path to serving a request. Paying that at
# every process start put the import budget over its tolerance. `url_guard` defers
# httpx for the same reason.
_session: "AsyncSession | None" = None

#: Where the fetch running in this context may connect: curl's RESOLVE entries.
_pinned: ContextVar[tuple[str, ...]] = ContextVar("impersonated_pin", default=())

# The fingerprint to wear. "chrome" tracks the newest Chrome curl_cffi knows,
# which is the point: a pinned old version is itself a tell.
_IMPERSONATE = "chrome"

_HOST_NAME = re.compile(r"[a-z0-9._-]+")

_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


class HttpStatusError(RuntimeError):
    """The page came back with a non-success status.

    Carries the headers and the body, because the status alone cannot tell a
    bot defence from a broken page, and the caller's next decision depends on
    knowing which. Measured: `reuters.com` answers 429 with the whole
    article, `g2.com` answers 403 with `x-dd-b` and 1.7 KB of challenge, and
    roughly a fifth of 403/429/503 responses are not blocks at all.
    """

    def __init__(
        self,
        status_code: int,
        *,
        headers: Mapping[str, str] | None = None,
        body: bytes = b"",
    ):
        super().__init__(f"The site returned HTTP {status_code}.")
        self.status_code = status_code
        #: Lowercased keys. A caller matching `cf-mitigated` should not have
        #: to care that one server sent `CF-Mitigated`.
        self.headers: Mapping[str, str] = headers or {}
        self.body = body


class PageUnreachableError(RuntimeError):
    """The page could not be retrieved at all — DNS, TLS, connection, timeout.

    Exists so callers do not have to import curl_cffi's exception hierarchy to
    catch a failed fetch; the client that raised it is an implementation detail
    of this module.
    """


@dataclass(frozen=True)
class FetchedBody:
    body: bytes
    content_type: str | None
    final_url: str
    #: Defaulted so every existing construction still type-checks; the
    #: fallback httpx path in `page_extract` builds one of these too.
    status: int = 200
    headers: Mapping[str, str] = field(default_factory=dict)


def normalized_headers(raw: object) -> dict[str, str]:
    """Header names lowercased, values as strings.

    curl_cffi's own mapping already does this; a plain dict from a test
    double does not, and a rule that matched `cf-mitigated` but not
    `CF-Mitigated` would pass every test and fail on the wire.
    """
    try:
        items = raw.items()  # type: ignore[union-attr]
    except AttributeError:
        return {}
    return {str(key).lower(): str(value) for key, value in items}


async def _read_capped(response: object, max_bytes: int) -> tuple[bytes, bool]:
    """The body, stopping at `max_bytes`. True when there was more.

    Hoisted out of the fetch so the >=400 path can read a body too without
    duplicating the mid-transfer cut-off -- and kept module-level rather than
    nested, because the fetch it came from is already near the complexity
    the architecture gate allows.
    """
    chunks: list[bytes] = []
    total = 0
    async for chunk in response.aiter_content():  # type: ignore[attr-defined]
        total += len(chunk)
        if total > max_bytes:
            return b"".join(chunks), True
        chunks.append(chunk)
    return b"".join(chunks), False


def get_impersonating_client() -> "AsyncSession":
    """Return the process-wide impersonating client, creating it on first use.

    One session for the process, like :func:`app.core.net.http_client
    .get_shared_http_client`: building a libcurl session per call would throw
    away connection reuse and is what ``check_io_hygiene``'s
    ``process-lifetime-construction`` rule exists to catch.
    """

    global _session
    if _session is None:
        _session = _pinning_session_type()(
            max_clients=settings.outbound_http_max_connections
        )
    return _session


def _pinning_session_type() -> "type[AsyncSession]":
    """A session that gives each request the pin of the fetch making it.

    curl_cffi takes curl options for a whole session, not for one HTTP request,
    and this session serves every fetch at once. It reads them as it sets a
    request up, in the task that asked, so a context variable keeps them apart.
    """
    from curl_cffi import CurlOpt
    from curl_cffi.requests import AsyncSession

    class PinningSession(AsyncSession):
        @property
        def curl_options(self) -> dict[CurlOpt, object]:
            pinned = _pinned.get()
            return {CurlOpt.RESOLVE: list(pinned)} if pinned else {}

        @curl_options.setter
        def curl_options(self, _options: object) -> None:
            """Set by the base class as it is built; there are no others."""

    return PinningSession


async def close_impersonating_client() -> None:
    """Close the shared session. Called from the API and worker shutdowns."""
    global _session
    if _session is not None:
        await _session.close()
    _session = None


def web_page_policy() -> GuardPolicy:
    """The guard policy for reading a public web page.

    Identical to the connector policy except that plain ``http`` stays allowed.
    ``GuardPolicy.from_settings`` turns http off outside development, which is
    right for a connector carrying credentials and wrong here: this fetch sends
    no secret, plenty of the web is still http, and refusing it would break
    pages agents read today. Everything with teeth -- the private-address rules,
    the port policy, the never-negotiable link-local rejection -- is inherited.
    """
    return replace(GuardPolicy.from_settings(), allow_http=True)


def _with_ascii_host(url: str) -> str:
    """``url`` with its host in the one form every reader agrees on.

    curl turns an international name into punycode before looking it up, so a
    pin under the name as written would never match, and curl would look it up
    itself. The host left here is plain letters, digits, dots and hyphens (or
    an IPv6 literal): nothing the check could read one way and curl another.
    """
    parts = urlsplit(url.strip())
    host = parts.hostname or ""
    if not host or "@" in parts.netloc:
        return url  # The guard refuses both, and says which.
    try:
        name = host if host.isascii() else idna.encode(host, uts46=True).decode()
        port = parts.port
    except (idna.IDNAError, ValueError) as exc:
        raise UnsafeUrlError("URL has an invalid host.", reason="invalid_host") from exc
    if ":" in name:
        netloc = f"[{name}]"
    elif _HOST_NAME.fullmatch(name):
        netloc = name
    else:
        raise UnsafeUrlError("URL has an invalid host.", reason="invalid_host")
    if port is not None:
        netloc = f"{netloc}:{port}"
    return urlunsplit(parts._replace(netloc=netloc))


async def _pin_to_checked_address(url: str, policy: GuardPolicy) -> tuple[str, ...]:
    """Check ``url``, and curl's entry for connecting where it was checked.

    ``Host`` and the certificate check stay on the name. ``+`` lets the entry
    age out of curl's cache; every fetch supplies its own. Where the traffic
    goes through a proxy, the proxy does the lookup and curl ignores this.
    """
    parts = urlsplit(url)
    host = parts.hostname or ""
    addresses = await checked_addresses(url, policy=policy)
    if not addresses:
        # Allowed only under test and on a developer's machine. Nothing was
        # checked, so curl must not go and find an address of its own.
        raise PageUnreachableError(f"Could not resolve host '{host}'.")
    if ":" in host:
        return ()  # An IPv6 literal: there is no name to look up.
    port = parts.port or (443 if parts.scheme == "https" else 80)
    answers = ",".join(
        dict.fromkeys(f"[{a}]" if a.version == 6 else str(a) for a in addresses)
    )
    return (f"+{host}:{port}:{answers}",)


async def fetch_guarded_impersonated(
    url: str,
    *,
    max_bytes: int,
    timeout: float,
    headers: dict[str, str] | None = None,
    max_redirects: int = 3,
    policy: GuardPolicy | None = None,
    error_max_bytes: int | None = None,
    session: "AsyncSession | None" = None,
) -> FetchedBody:
    """GET ``url`` as Chrome, re-validating every hop and capping the body.

    Mirrors :func:`app.core.net.url_guard.fetch_guarded` -- same argument names,
    same :class:`UnsafeUrlError` reasons -- so the two read as siblings.

    The body is cut off *during* the transfer rather than measured afterwards: a
    host that advertises a small response and sends a large one should cost us
    ``max_bytes``, not its whole body.

    ``error_max_bytes`` bounds the body read from a >=400 response, and
    defaults to ``max_bytes`` on purpose. A tighter cap looks appealing
    because a block page is tiny -- 1.7 KB and 5.6 KB measured -- but the
    case this reading exists to serve is the opposite one: Reuters answering
    429 with a 526 KB article that should be kept rather than re-fetched
    through a browser. The seam is here so that choice can be revisited
    without restructuring anything.
    """
    from curl_cffi.requests.errors import RequestsError

    session = session or get_impersonating_client()
    policy = policy or web_page_policy()
    current = url
    for _ in range(max_redirects + 1):
        current = _with_ascii_host(current)
        pin = _pinned.set(await _pin_to_checked_address(current, policy))
        try:
            async with session.stream(
                "GET",
                current,
                headers=headers or {},
                timeout=timeout,
                impersonate=_IMPERSONATE,
                allow_redirects=False,
            ) as response:
                if response.status_code in _REDIRECT_STATUSES:
                    location = response.headers.get("location")
                    if not location:
                        raise UnsafeUrlError(
                            "Redirect without a target.", reason="invalid_redirect"
                        )
                    current = urljoin(current, location)
                    continue
                headers_seen = normalized_headers(response.headers)
                if response.status_code >= 400:
                    # Read the body before raising. It used to raise here,
                    # so a challenge page's markup -- the thing that names
                    # the defence -- was never downloaded, and the caller
                    # got "escalate to the browser" for a site the browser
                    # is refused by too. Truncation is silent on this path:
                    # a block page measured 1.7-5.6 KB, and an error body
                    # big enough to hit the cap is not evidence of anything.
                    try:
                        body, _ = await _read_capped(
                            response, error_max_bytes or max_bytes
                        )
                    except RequestsError as exc:
                        # A body that will not read is a reason to have no
                        # body, not a reason to forget the status. Letting
                        # this reach the outer handler turned it into
                        # `PageUnreachableError`, and a 404 that arrives as
                        # "unreachable" is escalated to the browser -- which
                        # spends one of five renders in a 240s budget to be
                        # told 404 again.
                        raise HttpStatusError(
                            response.status_code, headers=headers_seen, body=b""
                        ) from exc
                    raise HttpStatusError(
                        response.status_code, headers=headers_seen, body=body
                    )
                body, overflowed = await _read_capped(response, max_bytes)
                if overflowed:
                    raise UnsafeUrlError(
                        f"Response exceeds the {max_bytes} byte limit.",
                        reason="response_too_large",
                    )
                logger.debug(
                    "net.impersonating_client.fetch_completed.observed",
                    status_code=response.status_code,
                    bytes=len(body),
                )
                return FetchedBody(
                    body=body,
                    content_type=response.headers.get("content-type"),
                    final_url=current,
                    status=response.status_code,
                    headers=headers_seen,
                )
        except RequestsError as exc:
            raise PageUnreachableError(str(exc)) from exc
        finally:
            _pinned.reset(pin)
    raise UnsafeUrlError("Too many redirects.", reason="too_many_redirects")
