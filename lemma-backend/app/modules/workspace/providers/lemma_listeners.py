"""The loopback ports Lemma itself listens on, on the machine it runs on.

On Desktop the backend shares the Mac's loopback with a host sandbox, so a
port a host command could be previewed or reached on may be Lemma's own: its
API, its app, its database, its cache, its auth core. Handing one of those to
whoever holds a preview link hands them Lemma -- signed-in session and all.

Read from the URLs this backend was configured with, which are the listeners
locald started for it; a name that resolves to loopback (``localhost``, any
``*.localhost`` such as Desktop's ``app.lemma.localhost``, ``127.0.0.1``,
``::1``) is this machine. A hosted URL names no port here.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from app.core.config import settings


def _is_loopback(hostname: str | None) -> bool:
    if hostname is None:
        return False
    name = hostname.lower().rstrip(".")
    return (
        name in {"localhost", "::1"}
        or name.endswith(".localhost")
        or name.startswith("127.")
    )


def _configured_urls() -> tuple[str | None, ...]:
    return (
        settings.api_url,
        settings.frontend_url,
        settings.cli_api_url,
        settings.supertokens_core_url,
        settings.database_url,
        settings.redis_url,
    )


def lemma_ports_on_this_machine() -> frozenset[int]:
    """The loopback ports Lemma's own listeners use here. See the module."""
    ports: set[int] = set()
    for url in _configured_urls():
        if not isinstance(url, str) or not url:
            continue
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError:
            continue
        if not _is_loopback(parts.hostname):
            continue
        if port is None:
            if parts.scheme not in {"http", "https"}:
                continue
            port = 443 if parts.scheme == "https" else 80
        ports.add(port)
    return frozenset(ports)


__all__ = ["lemma_ports_on_this_machine"]
