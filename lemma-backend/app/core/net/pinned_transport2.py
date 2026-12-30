"""``pinned_transport`` for ``httpx2``, which the model SDKs and MCP are built on.

The two stacks share no classes, so the backend and the transport are written
twice; resolving, checking and choosing an address are not.
"""

from __future__ import annotations

import httpcore2
import httpx2

from app.core.net.pinned_transport import AddressCheck, SocketOptions, connect_checked


class _PinnedBackend2(httpcore2.AsyncNetworkBackend):
    def __init__(self, check: AddressCheck) -> None:
        self._check = check
        self._network = httpcore2.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: SocketOptions | None = None,
    ) -> httpcore2.AsyncNetworkStream:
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
            connect_error=httpcore2.ConnectError,
            connect_timeout=httpcore2.ConnectTimeout,
        )

    async def sleep(self, seconds: float) -> None:
        await self._network.sleep(seconds)


class PinnedTransport2(httpx2.AsyncHTTPTransport):
    """``httpx2``'s transport, connecting only to addresses ``check`` accepts."""

    def __init__(self, check: AddressCheck, *, limits: httpx2.Limits) -> None:
        super().__init__()
        self._pool = httpcore2.AsyncConnectionPool(
            ssl_context=httpx2.create_ssl_context(),
            max_connections=limits.max_connections,
            max_keepalive_connections=limits.max_keepalive_connections,
            keepalive_expiry=limits.keepalive_expiry,
            network_backend=_PinnedBackend2(check),
        )


__all__ = ["PinnedTransport2"]
