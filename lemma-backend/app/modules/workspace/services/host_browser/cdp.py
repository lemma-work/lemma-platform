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
from dataclasses import dataclass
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

#: How long a page has to say whether it is shown. A page that answers
#: nothing in this time is busy or under a dialog, and is not chosen for it.
SHOWN_TIMEOUT_SECONDS = 2.0

#: Pages this process opened for itself, while they are open. Desktop runs
#: one API process, so the viewer that reads this is in the process that
#: opened them.
_OWN_PAGES: set[str] = set()  # memory: bounded by the renders in flight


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
    """Open pages, in the order Chrome lists them.

    That order is not which page is in front: headless Chrome lists the page
    created or activated last first, and a page opened in the background
    goes first too. `front_page` answers which one is shown.
    """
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


def claim_page(target: str) -> None:
    """Mark a page this process opened for itself (a `web_fetch` render's
    tab): never the page the agent is looking at."""
    _OWN_PAGES.add(target)


def release_page(target: str) -> None:
    _OWN_PAGES.discard(target)


@dataclass(frozen=True)
class FrontPage:
    """The page the agent is looking at, and whether Chrome is showing it."""

    page: dict[str, str]
    #: False only for the fallback: no page said it was shown, and a hidden
    #: page paints nothing until it is brought to the front.
    shown: bool


async def page_shown(cdp: Connection, target: str) -> bool | None:
    """Whether Chrome shows `target`: its `document.visibilityState`.

    None when the page did not say: it is gone, or a JavaScript dialog is
    open on it, which holds every evaluation until it is answered.
    """
    try:
        attached = await cdp.call(
            "Target.attachToTarget", {"targetId": target, "flatten": True}
        )
    except CdpError:
        return None
    session = str(attached.get("sessionId") or "")
    try:
        evaluated = await cdp.call(
            "Runtime.evaluate",
            {"expression": "document.visibilityState", "returnByValue": True},
            session=session,
            timeout=SHOWN_TIMEOUT_SECONDS,
        )
    except CdpError:
        return None
    finally:
        with suppress(CdpError):
            await cdp.call(
                "Target.detachFromTarget",
                {"sessionId": session},
                timeout=SHOWN_TIMEOUT_SECONDS,
            )
    return (evaluated.get("result") or {}).get("value") == "visible"


async def front_page(
    cdp: Connection, port: int, *, current: str | None = None
) -> FrontPage | None:
    """The page the agent is looking at, for the pane and the toolbar.

    The page Chrome shows: headless Chrome shows one page per window, and
    showing it is what `agent-browser`'s tab switch (`Page.bringToFront`), a
    new foreground tab and `/json/activate` all do. Pages this process opened
    for itself (`claim_page`) are left out. `current`, the page a viewer is
    already on, is asked first and kept while it is shown, or while it cannot
    say (a dialog is open on it), so a viewer does not hop between pages.
    With no page shown, the first one Chrome lists, unshown.
    """
    # Claims from before the listing and after it: a render that ends while
    # Chrome answers is still in the list but no longer claimed, and one that
    # starts is claimed only by the time the list is here.
    own = set(_OWN_PAGES)
    listed = await page_targets(port)
    own |= _OWN_PAGES
    pages = [page for page in listed if page["id"] not in own]
    if not pages:
        return None
    for page in sorted(pages, key=lambda page: page["id"] != current):
        shown = await page_shown(cdp, page["id"])
        if shown or (shown is None and page["id"] == current):
            return FrontPage(page=page, shown=True)
    return FrontPage(page=pages[0], shown=False)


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

    async def close(self, *, until: float | None = None) -> None:
        """Close the socket, dropping it at ``until`` (the loop's time) if
        Chrome has not answered the close by then."""
        if until is not None:
            left = until - asyncio.get_running_loop().time()
            self._socket.close_timeout = max(0.0, left)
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
    "FrontPage",
    "browser_url",
    "claim_page",
    "front_page",
    "page_shown",
    "page_targets",
    "release_page",
    "target_action",
]
