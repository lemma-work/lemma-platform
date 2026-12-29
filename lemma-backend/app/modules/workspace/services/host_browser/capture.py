"""One page rendered by the agent's browser on the Mac, for `web_fetch`.

The VM renders with `save-webpage`, a shell script around `agent-browser`
and a Node converter, holding a lock so no other command switches its tab
mid-capture. On the Mac the backend is on the same machine as Chrome, so it
asks Chrome directly instead:

- a **tab of its own**, opened in the background and closed after, so the
  page the agent or the person is on is never navigated away and no lock is
  needed; while it is open it is claimed (`cdp.claim_page`), so the pane and
  the toolbar, which follow the agent's page, never pick it;
- the **default profile**, so a site the person signed in to renders signed
  in, as it does in the VM;
- the **HTML**, which the caller reduces to markdown with the same extractor
  the http path uses, and the **PDF or screenshot** Chrome makes itself.

Nothing here runs on the agent's side of the Seatbelt: the bytes come back to
this process, and the caller writes them into the workspace.

**Every document request is checked, redirects included.** `web_fetch` checks
the URL it was given, but a public page may redirect to this Mac's own
services, and Chrome follows a top-level redirect to loopback without asking.
So the tab intercepts each document request (`Fetch`, at the request stage)
and lets it go only if it passes the same policy (`assert_safe_url`); a
refused main-frame hop fails the navigation, and nothing from it is saved.
"""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass, field

from app.core.concurrency.offload import run_blocking
from app.core.net.impersonating_client import web_page_policy
from app.core.net.url_guard import UnsafeUrlError, assert_safe_url
from app.core.request_context import create_inherited_task
from app.modules.workspace.services.host_browser.cdp import (
    CdpError,
    CdpObject,
    Connection,
    claim_page,
    release_page,
)

#: After the load event, how long the page may keep changing before what it
#: shows is taken. Script-built pages fill in after `load`; this is the
#: settle `save-webpage` waits for in the VM.
SETTLE_SECONDS = 2.0
#: How long a page may take to fire `load` before what it has is taken anyway.
LOAD_SECONDS = 30.0
#: How long closing a render's tab, and then its connection, may take in all.
#: Chrome cuts off a page's `pagehide` handlers well before this; it only
#: bounds a browser that is stuck.
CLOSE_SECONDS = 2.0
#: A full-page screenshot taller than this is cut: Chrome refuses a bitmap
#: past its texture limit, and nobody reads a 40,000-pixel picture.
MAX_SCREENSHOT_HEIGHT = 16_384

_PAGE_STATE = (
    "JSON.stringify({html: document.documentElement.outerHTML,"
    " title: document.title, url: location.href})"
)


class RenderFailed(RuntimeError):
    """The browser on the Mac could not render the page; the message says why."""


@dataclass(frozen=True)
class RenderedPage:
    """What the browser made of one URL."""

    url: str
    title: str
    html: str
    #: Per format asked for (`pdf`, `png`, `jpeg`), the file Chrome made.
    files: dict[str, bytes] = field(default_factory=dict)


async def may_open(url: str) -> bool:
    """Whether the browser may request ``url`` for a render: `web_fetch`'s own
    outbound policy, applied to every hop."""
    try:
        await assert_safe_url(url, policy=web_page_policy())
    except UnsafeUrlError:
        return False
    return True


async def render_page(
    port: int,
    url: str,
    *,
    formats: list[str],
    timeout: float,
    allow: Callable[[str], Awaitable[bool]] = may_open,
) -> RenderedPage:
    """Render ``url`` in a new background tab and take what was asked for.

    ``allow`` decides each document request the tab makes (see the module).
    Raises `RenderFailed` when the browser cannot be reached, refuses the
    address, or the page is not taken within ``timeout``.
    """
    try:
        async with asyncio.timeout(timeout) as deadline:
            return await _render(port, url, formats, allow, deadline)
    except TimeoutError as exc:
        raise RenderFailed(
            f"The browser did not finish this page within {int(timeout)}s -- "
            "the page kept loading -- and the capture was stopped."
        ) from exc
    except (CdpError, OSError, KeyError, ValueError) as exc:
        raise RenderFailed(
            f"The browser on this Mac could not render the page: {exc}"
        ) from exc


def _guard_documents(
    cdp: Connection, session: str, allow: Callable[[str], Awaitable[bool]]
) -> set[asyncio.Task[None]]:
    """Hold each document request of ``session`` until ``allow`` answers.

    Decided in a task of its own: a listener runs on the connection's reader,
    which has to stay free to deliver the replies the decision waits on.
    """
    deciding: set[asyncio.Task[None]] = set()

    async def _decide(params: CdpObject) -> None:
        request_id = params.get("requestId")
        address = str((params.get("request") or {}).get("url") or "")
        if await allow(address):
            cdp.send_nowait(
                "Fetch.continueRequest", {"requestId": request_id}, session=session
            )
        else:
            cdp.send_nowait(
                "Fetch.failRequest",
                {"requestId": request_id, "errorReason": "BlockedByClient"},
                session=session,
            )

    def _on_paused(message: CdpObject) -> None:
        if message.get("sessionId") != session:
            return
        task = create_inherited_task(_decide(message.get("params") or {}))
        deciding.add(task)
        task.add_done_callback(deciding.discard)

    cdp.on("Fetch.requestPaused", _on_paused)
    return deciding


def _watch_for_close(cdp: Connection, session: str) -> asyncio.Event:
    """Set once the tab ``session`` is attached to is gone."""
    gone = asyncio.Event()

    def _on_detached(message: CdpObject) -> None:
        if (message.get("params") or {}).get("sessionId") == session:
            gone.set()

    cdp.on("Target.detachedFromTarget", _on_detached)
    return gone


async def _close_tab(
    cdp: Connection, target: str, gone: asyncio.Event | None, *, until: float
) -> None:
    """Close ``target`` and wait, up to ``until``, for Chrome to stop listing it.

    Chrome answers the close before the page's `pagehide` handlers have run,
    and lists the tab until they have. Released on that answer, the tab would
    pass for one of the agent's.
    """
    with suppress(CdpError, TimeoutError):
        async with asyncio.timeout_at(until):
            await cdp.call("Target.closeTarget", {"targetId": target})
            if gone is not None:
                await gone.wait()


async def _render(
    port: int,
    url: str,
    formats: list[str],
    allow: Callable[[str], Awaitable[bool]],
    deadline: asyncio.Timeout,
) -> RenderedPage:
    cdp = await Connection.open(port)
    target = ""
    gone: asyncio.Event | None = None
    try:
        created = await cdp.call(
            "Target.createTarget", {"url": "about:blank", "background": True}
        )
        target = str(created.get("targetId") or "")
        # Not the agent's page: the pane and the toolbar leave it alone.
        claim_page(target)
        attached = await cdp.call(
            "Target.attachToTarget", {"targetId": target, "flatten": True}
        )
        session = str(attached.get("sessionId") or "")
        gone = _watch_for_close(cdp, session)
        loaded = asyncio.Event()

        def _on_load(message: CdpObject) -> None:
            if message.get("sessionId") == session:
                loaded.set()

        cdp.on("Page.loadEventFired", _on_load)
        _guard_documents(cdp, session, allow)
        await cdp.call(
            "Fetch.enable",
            {"patterns": [{"resourceType": "Document", "requestStage": "Request"}]},
            session=session,
        )
        await cdp.call("Page.enable", session=session)
        navigated = await cdp.call(
            "Page.navigate", {"url": url}, session=session, timeout=LOAD_SECONDS
        )
        if navigated.get("errorText"):
            raise CdpError(
                f"the browser could not open the page: {navigated['errorText']}"
            )
        with suppress(TimeoutError):
            await asyncio.wait_for(loaded.wait(), timeout=LOAD_SECONDS)
        await asyncio.sleep(SETTLE_SECONDS)
        state = await _evaluate(cdp, session, _PAGE_STATE)
        files: dict[str, bytes] = {}
        for fmt in formats:
            if fmt == "pdf":
                printed = await cdp.call(
                    "Page.printToPDF",
                    {"printBackground": True, "preferCSSPageSize": True},
                    session=session,
                    timeout=LOAD_SECONDS,
                )
                files["pdf"] = base64.b64decode(printed["data"])
            elif fmt in {"png", "jpeg"}:
                files[fmt] = await _screenshot(cdp, session, fmt)
        return RenderedPage(
            url=str(state.get("url") or url),
            title=str(state.get("title") or ""),
            html=str(state.get("html") or ""),
            files=files,
        )
    finally:
        # The deadline is for taking the page. Cleaning up has a limit of its
        # own: running into the deadline there would lose what was taken.
        if not deadline.expired():
            deadline.reschedule(None)
        until = asyncio.get_running_loop().time() + CLOSE_SECONDS
        try:
            if target:
                await _close_tab(cdp, target, gone, until=until)
        finally:
            release_page(target)
            await cdp.close(until=until)


async def _evaluate(cdp: Connection, session: str, expression: str) -> CdpObject:
    evaluated = await cdp.call(
        "Runtime.evaluate",
        {"expression": expression, "returnByValue": True},
        session=session,
    )
    value = (evaluated.get("result") or {}).get("value")
    if not isinstance(value, str):
        raise CdpError("the page could not be read")
    # A page's whole HTML: megabytes on a large page, so off the loop.
    parsed = await run_blocking(json.loads, value, limiter="cpu_bound")
    return parsed if isinstance(parsed, dict) else {}


async def _screenshot(cdp: Connection, session: str, fmt: str) -> bytes:
    """The whole page, as `save-webpage --formats png` takes it."""
    metrics = await cdp.call("Page.getLayoutMetrics", session=session)
    content = metrics.get("cssContentSize") or metrics.get("contentSize") or {}
    width = max(1, int(content.get("width") or 0))
    height = max(1, min(MAX_SCREENSHOT_HEIGHT, int(content.get("height") or 0)))
    params: CdpObject = {
        "format": fmt,
        "captureBeyondViewport": True,
        "clip": {"x": 0, "y": 0, "width": width, "height": height, "scale": 1},
    }
    if fmt == "jpeg":
        params["quality"] = 80
    shot = await cdp.call(
        "Page.captureScreenshot", params, session=session, timeout=LOAD_SECONDS
    )
    return base64.b64decode(shot["data"])


__all__ = ["RenderFailed", "RenderedPage", "may_open", "render_page"]
