"""The loopback ports Lemma itself listens on, on the machine it runs on.

On Desktop the backend shares the Mac's loopback with a host sandbox, so a
port a host command could be previewed or reached on may be Lemma's own: its
API, its app, its database, its cache, its auth core, the agent's browser, a
pod's function runtime. Handing one of those to whoever holds a preview link
hands them Lemma -- signed-in session and all.

Read from the URLs this backend was configured with, which are the listeners
locald started for it; a name that resolves to loopback (``localhost``, any
``*.localhost`` such as Desktop's ``app.lemma.localhost``, ``127.0.0.1``,
``::1``) is this machine. A hosted URL names no port here. And from what this
Mac's Agent Host records beside its config about the agent's browser
(``browser/ports.json``: the gate, and Chrome's own debugging port), and the
function runtimes this process started.
"""

from __future__ import annotations

import json
import weakref
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

from app.core.config import settings
from app.modules.function.contracts.runtime_gateway import host_runtime_gateway_url
from app.modules.workspace.config import workspace_settings

#: Beside the Agent Host's ``config.json``: the browser's ports
#: (``host_browser::PORTS_FILE`` in desktop/agent-host).
_BROWSER_PORTS = Path("browser") / "ports.json"


class _RuntimePorts(Protocol):
    def runtime_ports(self) -> frozenset[int]: ...


_function_runtimes: weakref.WeakSet[_RuntimePorts] = weakref.WeakSet()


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
        host_runtime_gateway_url(),
    )


def loopback_port(url: str | None) -> int | None:
    """The port ``url`` names on this machine's loopback, if it names one."""
    if not isinstance(url, str) or not url:
        return None
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if not _is_loopback(parts.hostname):
        return None
    if port is None:
        if parts.scheme not in {"http", "https"}:
            return None
        port = 443 if parts.scheme == "https" else 80
    return port


def agent_browser_ports() -> frozenset[int]:
    """The agent's browser's gate and Chrome's own debugging port on this
    Mac, as its Agent Host last recorded them; none when there is no Agent
    Host here or it has not started its browser's gate."""
    config = workspace_settings.desktop_agent_host_config_path
    if not config:
        return frozenset()
    try:
        recorded = json.loads((Path(config).parent / _BROWSER_PORTS).read_bytes())
    except OSError, ValueError:
        return frozenset()
    if not isinstance(recorded, dict):
        return frozenset()
    return frozenset(
        port
        for port in (recorded.get("gate"), recorded.get("chrome"))
        if type(port) is int and 1 <= port <= 65_535
    )


def watch_function_runtimes(provider: _RuntimePorts) -> None:
    """Count ``provider``'s function runtimes' ports among Lemma's own, for as
    long as it exists."""
    _function_runtimes.add(provider)


def lemma_ports_on_this_machine() -> frozenset[int]:
    """The loopback ports Lemma's own listeners use here. See the module."""
    ports = {port for url in _configured_urls() if (port := loopback_port(url))}
    ports |= agent_browser_ports()
    for provider in list(_function_runtimes):
        ports |= provider.runtime_ports()
    return frozenset(ports)


__all__ = [
    "agent_browser_ports",
    "lemma_ports_on_this_machine",
    "loopback_port",
    "watch_function_runtimes",
]
