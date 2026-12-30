"""One outbound HTTP client for the whole process.

Connector execution used to build a fresh ``httpx.AsyncClient`` inside every
call and tear it down again on the way out, so no TCP or TLS connection was ever
reused: each operation paid a fresh handshake against the same handful of hosts.
A process-wide client with a bounded pool removes that cost entirely on a warm
pool, and gives one place to cap concurrency against upstreams.

``follow_redirects`` is off by design. Redirects are followed manually by the
callers that want them, re-validating the target on every hop, because a
tenant-supplied URL that redirects into the private network is otherwise an SSRF
the initial check cannot see.
"""

from __future__ import annotations

import httpx

from app.core.config import settings
from app.core.net.pinned_transport import (
    pinned_transport,
    policy_address_check,
    proxy_mounts,
)

_client: httpx.AsyncClient | None = None
_guarded_client: httpx.AsyncClient | None = None

_USER_AGENT = "lemma-connectors"


def _build_client(*, guarded: bool = False) -> httpx.AsyncClient:
    limits = httpx.Limits(
        max_connections=settings.outbound_http_max_connections,
        max_keepalive_connections=settings.outbound_http_max_keepalive,
        keepalive_expiry=30.0,
    )
    return httpx.AsyncClient(
        follow_redirects=False,
        limits=limits,
        # The pool's limits are the transport's once one is given, so it takes
        # the same ones.
        transport=(
            pinned_transport(policy_address_check(), limits=limits) if guarded else None
        ),
        mounts=proxy_mounts(limits=limits) if guarded else None,
        # Split so a slow upstream body cannot masquerade as a connect failure,
        # and so pool starvation surfaces quickly instead of hanging. Callers
        # override the read timeout per request from their kind's deadline.
        timeout=httpx.Timeout(connect=5.0, read=30.0, write=30.0, pool=5.0),
        headers={"User-Agent": _USER_AGENT},
    )


def get_shared_http_client() -> httpx.AsyncClient:
    """Return the process-wide outbound client, creating it on first use."""
    global _client
    if _client is None or _client.is_closed:
        _client = _build_client()
    return _client


def get_guarded_http_client() -> httpx.AsyncClient:
    """The process-wide client for addresses somebody else supplied.

    It refuses to connect to one the connector policy does not allow, whatever
    the name resolved to when it was checked. The shared client does not: it
    also calls services the operator configured, which may be on the
    deployment's own network.
    """
    global _guarded_client
    if _guarded_client is None or _guarded_client.is_closed:
        _guarded_client = _build_client(guarded=True)
    return _guarded_client


async def close_shared_http_client() -> None:
    """Close both clients. Called from the app lifespan on shutdown."""
    global _client, _guarded_client
    clients = (_client, _guarded_client)
    _client = _guarded_client = None
    for client in clients:
        if client is not None and not client.is_closed:
            await client.aclose()
