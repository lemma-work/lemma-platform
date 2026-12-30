"""HTTP transports that connect only to an address that was just checked.

Checking a name and then handing that name to an HTTP client looks it up twice,
and whoever runs the name's DNS may answer differently each time: a public
address for the check, an internal one for the connection. So the lookup here
belongs to the connection. It resolves the name once, refuses if any answer is
off-limits, and connects to one of the addresses it checked.

Only the TCP connection uses the address. The request keeps its ``Host`` header
and TLS still verifies the certificate against the name.

Every new connection is checked, so a redirect to another host and a reconnect
after an idle connection expired are both covered. A request that reuses an open
connection goes to an address already checked.

``httpx`` does not let a transport be given a network backend, so this one
replaces the pool, as ``desktop_tunnel`` does. The model provider SDKs and MCP
are on ``httpx2``: their transport is ``pinned_transport2``.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
import time
from collections.abc import Callable, Iterable

import httpcore
import httpx
from httpx._utils import get_environment_proxies

from app.core.net.url_guard import GuardPolicy, UnsafeUrlError, disallowed_address

type IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
#: Raises :class:`UnsafeUrlError` for an address the caller may not reach.
type AddressCheck = Callable[[str, int, IPAddress], None]
type SocketOptions = Iterable[
    tuple[int, int, int]
    | tuple[int, int, bytes | bytearray]
    | tuple[int, int, None, int]
]

#: The least one address gets before the next is tried, where time allows. The
#: rest is shared out, so one dead address does not use up the whole timeout.
_MIN_ATTEMPT_SECONDS = 2.0


def policy_address_check(policy: GuardPolicy | None = None) -> AddressCheck:
    """The connector policy (``assert_safe_url``'s), as a check on one address."""

    def check(host: str, _port: int, address: IPAddress) -> None:
        active = policy or GuardPolicy.from_settings()
        reason = disallowed_address(address, allow_private=active.allow_private)
        if reason:
            raise UnsafeUrlError(
                f"Host '{host}' resolves to an address that is not routable on "
                "the public internet.",
                reason=reason,
            )

    return check


async def _checked_addresses(host: str, port: int, check: AddressCheck) -> list[str]:
    """Every address of ``host``, once each, or a refusal if any is off-limits."""
    infos = await asyncio.get_running_loop().getaddrinfo(
        host.strip("[]"), port, type=socket.SOCK_STREAM
    )
    addresses = list(dict.fromkeys(str(info[4][0]) for info in infos))
    for address in addresses:
        check(host, port, ipaddress.ip_address(address))
    return addresses


async def connect_checked[StreamT](
    host: str,
    port: int,
    *,
    check: AddressCheck,
    timeout: float | None,
    connect: Callable[[str, float | None], "asyncio.Future[StreamT]"],
    connect_error: type[Exception],
    connect_timeout: type[Exception],
) -> StreamT:
    """Resolve, check, then try each checked address in the resolver's order."""
    deadline = None if timeout is None else time.monotonic() + timeout
    try:
        async with asyncio.timeout(timeout):
            addresses = await _checked_addresses(host, port, check)
    except TimeoutError as exc:
        raise connect_timeout(str(exc)) from exc
    except OSError as exc:
        raise connect_error(str(exc)) from exc
    failure: Exception = connect_error(f"No address for '{host}'")
    for index, address in enumerate(addresses):
        budget: float | None = None
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            share = remaining / (len(addresses) - index)
            budget = min(remaining, max(share, _MIN_ATTEMPT_SECONDS))
        try:
            return await connect(address, budget)
        except (connect_error, connect_timeout) as exc:
            failure = exc
    raise failure


class _PinnedBackend(httpcore.AsyncNetworkBackend):
    def __init__(self, check: AddressCheck) -> None:
        self._check = check
        self._network = httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: SocketOptions | None = None,
    ) -> httpcore.AsyncNetworkStream:
        return await connect_checked(
            host,
            port,
            check=self._check,
            timeout=timeout,
            connect=lambda address, budget: self._network.connect_tcp(
                address,
                port,
                timeout=budget,
                local_address=local_address,
                socket_options=socket_options,
            ),
            connect_error=httpcore.ConnectError,
            connect_timeout=httpcore.ConnectTimeout,
        )

    async def sleep(self, seconds: float) -> None:
        await self._network.sleep(seconds)


class PinnedTransport(httpx.AsyncHTTPTransport):
    """``httpx``'s transport, connecting only to addresses ``check`` accepts."""

    def __init__(self, check: AddressCheck, *, limits: httpx.Limits) -> None:
        super().__init__()
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=httpx.create_ssl_context(),
            max_connections=limits.max_connections,
            max_keepalive_connections=limits.max_keepalive_connections,
            keepalive_expiry=limits.keepalive_expiry,
            network_backend=_PinnedBackend(check),
        )


_DEFAULT_LIMITS = httpx.Limits(
    max_connections=100, max_keepalive_connections=20, keepalive_expiry=5.0
)


def pinned_transport(
    check: AddressCheck, *, limits: httpx.Limits = _DEFAULT_LIMITS
) -> httpx.AsyncBaseTransport:
    """A transport for a client that calls addresses somebody else supplied.

    Pass ``mounts=proxy_mounts()`` beside it: a client given a transport no
    longer reads the deployment's proxy settings itself.
    """
    return PinnedTransport(check, limits=limits)


def proxy_mounts(
    *, limits: httpx.Limits = _DEFAULT_LIMITS
) -> dict[str, httpx.AsyncBaseTransport | None]:
    """The routes the environment sends through a proxy, as ``httpx`` reads them.

    The proxy does the lookup and the connecting there, so there is no address
    to check. ``None`` is a ``NO_PROXY`` host. That, and every scheme with no
    proxy of its own, connects directly and so through the client's transport.
    """
    return {
        pattern: None
        if proxy is None
        else httpx.AsyncHTTPTransport(proxy=proxy, limits=limits)
        for pattern, proxy in get_environment_proxies().items()
    }


__all__ = [
    "AddressCheck",
    "IPAddress",
    "PinnedTransport",
    "SocketOptions",
    "connect_checked",
    "pinned_transport",
    "policy_address_check",
    "proxy_mounts",
]
