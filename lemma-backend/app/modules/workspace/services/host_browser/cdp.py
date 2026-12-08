"""A small CDP client for the agent's browser on this Mac.

One browser-level socket, with pages attached to it as flat sessions
(`Target.attachToTarget(flatten=True)`), so a viewer that follows the agent
from tab to tab keeps one connection rather than opening one per page. Calls
are matched to replies by id; events are handed to whoever subscribed to
their method, in order.

Reached through the Agent Host's gate (`desktop/agent-host/src/host_browser`),
never Chrome's own port: the gate's address does not change when Chrome
restarts, and a connection through it is what keeps an idle Chrome from being
stopped under somebody watching.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
import itertools
from functools import lru_cache
import json
from typing import Any

import httpx
import websockets
from websockets.asyncio.client import ClientConnection

from app.core.concurrency.offload import run_blocking
from app.core.log.log import get_logger
from app.core.request_context import create_inherited_task

logger = get_logger(__name__)

#: Chrome answers a call in well under this unless it is wedged.
CALL_TIMEOUT_SECONDS = 15.0

#: A screencast frame is a JPEG of the whole viewport, base64'd.
MAX_MESSAGE_BYTES = 32 * 1024 * 1024

#: The first connection through the gate may wait for Chrome to be
#: downloaded and started.
CONNECT_TIMEOUT_SECONDS = 120.0

#: A CDP message, reply or params: JSON whose shape is the method's.
CdpObject = dict[str, Any]
Listener = Callable[[CdpObject], Awaitable[None] | None]

#: Replies up to this size are decoded on the loop: a reply, an event or
#: an acknowledgement, which decode in microseconds. A screencast frame,
#: a screenshot or a page's HTML is far larger and goes to a thread.
INLINE_JSON_BYTES = 64 * 1024


class CdpError(RuntimeError):
    """Chrome refused a call, or went away."""


@lru_cache(maxsize=1)
def _client() -> httpx.AsyncClient:
    """One client for the process. Loopback only, so never through a
    proxy the environment names."""
    return httpx.AsyncClient(trust_env=False)


async def browser_url(port: int, *, timeout: float = CONNECT_TIMEOUT_SECONDS) -> str:
    """The browser-level debugger URL behind the gate at `port`."""
    try:
        response = await _client().get(
            f"http://127.0.0.1:{port}/json/version", timeout=timeout
        )
    except httpx.HTTPError as exc:
        raise CdpError(f"the browser on this Mac did not answer: {exc}") from exc
    if response.status_code != 200:
        raise CdpError(
            response.text.strip() or f"the browser answered {response.status_code}"
        )
    url = str(response.json().get("webSocketDebuggerUrl") or "")
    if not url:
        raise CdpError("the browser on this Mac named no debugger address")
    return url


async def page_targets(port: int, *, timeout: float = 10.0) -> list[dict[str, str]]:
    """Open pages, most recently used first, as Chrome lists them."""
    try:
        response = await _client().get(
            f"http://127.0.0.1:{port}/json/list", timeout=timeout
        )
    except httpx.HTTPError as exc:
        raise CdpError(f"the browser on this Mac did not answer: {exc}") from exc
    if response.status_code != 200:
        raise CdpError(f"the browser answered {response.status_code}")
    return [
        {
            "id": str(target.get("id", "")),
            "title": str(target.get("title", "")),
            "url": str(target.get("url", "")),
        }
        for target in response.json()
        if target.get("type") == "page" and target.get("id")
    ]


async def target_action(port: int, action: str, target: str) -> bool:
    """`/json/activate/<id>` or `/json/close/<id>`; whether Chrome took it."""
    response = await _client().get(
        f"http://127.0.0.1:{port}/json/{action}/{target}", timeout=10.0
    )
    return response.status_code == 200


class Connection:
    """One browser-level CDP socket."""

    def __init__(self, socket: ClientConnection) -> None:
        self._socket = socket
        self._ids = itertools.count(1)
        self._pending: dict[int, asyncio.Future[CdpObject]] = {}
        self._listeners: dict[str, list[Listener]] = {}
        self._reader = create_inherited_task(self._read())
        self.closed = asyncio.Event()

    @classmethod
    async def open(cls, port: int) -> Connection:
        url = await browser_url(port)
        socket = await websockets.connect(
            url, max_size=MAX_MESSAGE_BYTES, compression=None, open_timeout=30
        )
        return cls(socket)

    def on(self, method: str, listener: Listener) -> None:
        self._listeners.setdefault(method, []).append(listener)

    async def call(
        self,
        method: str,
        params: CdpObject | None = None,
        *,
        session: str | None = None,
        timeout: float = CALL_TIMEOUT_SECONDS,
    ) -> CdpObject:
        if self.closed.is_set():
            raise CdpError("the browser connection is closed")
        request_id = next(self._ids)
        message: CdpObject = {
            "id": request_id,
            "method": method,
            "params": params or {},
        }
        if session:
            message["sessionId"] = session
        reply: asyncio.Future[CdpObject] = asyncio.get_running_loop().create_future()
        self._pending[request_id] = reply
        try:
            await self._socket.send(_encode(message))
            return await asyncio.wait_for(reply, timeout=timeout)
        except asyncio.TimeoutError as exc:
            raise CdpError(f"the browser did not answer {method}") from exc
        except websockets.exceptions.WebSocketException as exc:
            raise CdpError("the browser connection closed") from exc
        finally:
            self._pending.pop(request_id, None)

    def send_nowait(
        self,
        method: str,
        params: CdpObject | None = None,
        *,
        session: str | None = None,
    ) -> None:
        """A call whose reply nobody waits for: input, frame acks."""

        async def _send() -> None:
            with suppress(CdpError):
                await self.call(method, params, session=session)

        task = create_inherited_task(_send())
        task.add_done_callback(lambda done: done.exception())

    async def close(self) -> None:
        with suppress(Exception):
            await self._socket.close()
        self._reader.cancel()
        with suppress(asyncio.CancelledError):
            await self._reader

    async def _read(self) -> None:
        try:
            async for raw in self._socket:
                message = (
                    _decode_small(raw)
                    if len(raw) <= INLINE_JSON_BYTES
                    else await run_blocking(json.loads, raw, limiter="cpu_bound")
                )
                if "id" in message:
                    self._answer(message)
                else:
                    await self._dispatch(message)
        except websockets.exceptions.WebSocketException, OSError, ValueError:
            pass
        finally:
            self.closed.set()
            for pending in self._pending.values():
                if not pending.done():
                    pending.set_exception(CdpError("the browser connection closed"))

    def _answer(self, message: CdpObject) -> None:
        pending = self._pending.get(int(message["id"]))
        if pending is None or pending.done():
            return
        if "error" in message:
            error = message["error"]
            pending.set_exception(CdpError(str(error.get("message", error))))
        else:
            pending.set_result(message.get("result") or {})

    async def _dispatch(self, message: CdpObject) -> None:
        for listener in self._listeners.get(str(message.get("method")), []):
            try:
                outcome = listener(message)
                if outcome is not None:
                    await outcome
            except CdpError, ValueError, KeyError, TypeError:
                # One frame or event this side could not use; the
                # connection, and every other listener, carries on.
                logger.error(
                    "workspace.host_browser.cdp_listener.failed",
                    method=message.get("method"),
                    exc_info=True,
                )


def _encode(message: CdpObject) -> str:
    """A call this side sends: a method and its few parameters."""
    return json.dumps(message)


def _decode_small(raw: str | bytes) -> CdpObject:
    """A message under `INLINE_JSON_BYTES`, cheap enough for the loop."""
    return json.loads(raw)


__all__ = [
    "CdpError",
    "Connection",
    "browser_url",
    "page_targets",
    "target_action",
]
