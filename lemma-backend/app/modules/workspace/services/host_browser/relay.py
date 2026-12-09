"""The agent's browser on this Mac, behind the same calls as a sandbox's relay.

`BrowserRelayClient` reaches a relay process inside a sandbox; this reaches
Chrome itself, over CDP, through the Agent Host's loopback gate. It answers
the same calls -- `health`, `ensure_browser`, `targets`, the profile's cookies
and sign-in marks, the toolbar's commands, the display's size -- so the view
service and the sign-in flow need not know which browser they are talking to.

What it does not have is a socket URL: the picture is served here, in the API
process, by `rfb.RfbBridge` (`view_handler`).

Cookies are read and forgotten by the sandbox relay's own functions
(`sandbox_runtime/browser_relay/cookies.py`), which take a CDP port: the
gate's is one. No cookie value leaves them, here as there.
"""

from __future__ import annotations

from functools import partial
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager

import httpx
from pydantic import TypeAdapter, ValidationError

from app.core.concurrency.offload import run_blocking
from app.core.log.log import get_logger
from app.modules.workspace.contracts.browser import host_of
from app.modules.workspace.services.browser_relay_client import (
    BrowserRelayUnavailable,
    ProfileCookies,
)
from app.modules.workspace.services.host_browser.cdp import (
    CdpError,
    CdpObject,
    Connection,
    front_page,
    page_targets,
    target_action,
)
from app.modules.workspace.services.host_browser.placement import HostBrowser
from app.modules.workspace.services.host_browser.rfb import CONTROL, VIEW, RfbBridge
from sandbox_runtime.browser_relay import marks
from sandbox_runtime.browser_relay.chrome import BrowserNotRunning
from sandbox_runtime.browser_relay.commands import (
    BrowserCommand,
    History,
    Navigate,
    TabAction,
    address_for,
)
from sandbox_runtime.browser_relay.cookies import forget_domains, list_cookie_domains

logger = get_logger(__name__)

#: The window the browser starts with, as the Agent Host launches it.
DEFAULT_SIZE = (1440, 960)
_MIN_SIZE = (320, 240)
_MAX_SIZE = (3840, 2400)

#: Viewers per host, counted in this process: Desktop runs one API process.
_VIEWERS: dict[str, int] = {}  # memory: bounded one entry per paired Mac

ViewHandler = Callable[
    [Callable[[bytes], Awaitable[None]], Callable[[], Awaitable[bytes | None]]],
    Awaitable[None],
]


#: One call on one page: (method, params) -> reply.
OnPage = Callable[..., Awaitable[CdpObject]]


def _response(status: int, body: CdpObject) -> httpx.Response:
    return httpx.Response(status, json=body)


async def _on_session(
    cdp: Connection, session: str, method: str, params: CdpObject | None = None
) -> CdpObject:
    return await cdp.call(method, params, session=session)


class HostBrowserRelay:
    """One person's browser on their Mac."""

    #: The pane has no WebRTC peer to reach on a Mac; it watches over VNC.
    transport = "vnc"

    def __init__(self, browser: HostBrowser) -> None:
        self._browser = browser
        self._port = browser.cdp_port

    @property
    def provider_id(self) -> str:
        return f"host-browser-{self._browser.host_id}"

    # -- liveness ---------------------------------------------------------

    async def health(self, *, start: bool = False) -> str:
        """`running` once Chrome answers. Asking through the gate starts it,
        so `start` changes nothing here: there is no sandbox to wake."""
        try:
            await page_targets(self._port, timeout=120.0)
        except CdpError as exc:
            raise BrowserRelayUnavailable(str(exc)) from exc
        return "running"

    async def viewers(self) -> int | None:
        return _VIEWERS.get(self.provider_id, 0)

    async def endpoint_is_public(self) -> bool:
        """Loopback on the person's own Mac: never."""
        return False

    # -- pages --------------------------------------------------------------

    async def targets(self, *, domain: str | None = None) -> list[dict[str, object]]:
        try:
            found = await page_targets(self._port)
        except CdpError as exc:
            raise BrowserRelayUnavailable(str(exc)) from exc
        if domain:
            found = [t for t in found if host_of(t["url"]) == domain.lower()]
        return list(found)

    async def ensure_browser(
        self,
        *,
        origin: str | None = None,
        session: str | None = None,
        domain: str | None = None,
    ) -> dict[str, object]:
        """Chrome up, a page on `origin` in front, and which page that is.

        A tab already on the origin's host is brought forward; otherwise a
        new one is opened, so the agent's own page is not navigated away
        under it.
        """
        del session, domain
        try:
            found = await page_targets(self._port, timeout=120.0)
            async with self._connection() as cdp:
                if origin:
                    await self._bring_forward(cdp, origin, found)
                front = await front_page(cdp, self._port)
        except (CdpError, OSError) as exc:
            raise BrowserRelayUnavailable(str(exc)) from exc
        if front is None:
            raise BrowserRelayUnavailable("the browser has no page")
        target = front.page
        return {
            "target_id": target["id"],
            "url": target["url"],
            "title": target.get("title", ""),
            "started": False,
            "session": None,
        }

    async def _bring_forward(
        self, cdp: Connection, origin: str, found: list[dict[str, str]]
    ) -> None:
        """Show a page on `origin`'s host: `/json/activate` shows it, as the
        page `front_page` then finds."""
        host = host_of(origin)
        for target in found:
            if host and host_of(target["url"]) == host:
                await target_action(self._port, "activate", target["id"])
                return
        created = await cdp.call("Target.createTarget", {"url": origin})
        await target_action(self._port, "activate", str(created.get("targetId") or ""))

    @asynccontextmanager
    async def _connection(self):
        cdp = await Connection.open(self._port)
        try:
            yield cdp
        finally:
            await cdp.close()

    # -- the toolbar --------------------------------------------------------

    async def request(
        self,
        method: str,
        path: str,
        *,
        json_body: CdpObject | None = None,
        params: CdpObject | None = None,
        timeout: float = 30.0,
    ) -> httpx.Response:
        """The relay routes the API's callers use, answered here."""
        del params, timeout
        if method == "GET" and path == "/health":
            return _response(
                200,
                {
                    "chrome": "running",
                    "viewers": _VIEWERS.get(self.provider_id, 0),
                    "watching": [],
                },
            )
        if method == "GET" and path == "/display":
            return _response(200, {"density": 1, "size": await self._size()})
        if method == "POST" and path == "/browser:command":
            return await self._command(json_body or {})
        return _response(
            404, {"detail": f"{path} is not served by the browser on this Mac"}
        )

    async def _command(self, body: CdpObject) -> httpx.Response:
        try:
            action = TypeAdapter(BrowserCommand).validate_python(body.get("action"))
        except ValidationError as exc:
            return _response(422, {"detail": str(exc)})
        try:
            if isinstance(action, TabAction):
                if not await target_action(self._port, action.command, action.target):
                    return _response(404, {"detail": "that tab is not open"})
            elif isinstance(action, Navigate | History):
                url = ""
                if isinstance(action, Navigate):
                    try:
                        url = address_for(action.url)
                    except ValueError as exc:
                        return _response(422, {"detail": str(exc)})
                async with self._connection() as cdp:
                    page = await self._front(cdp)
                    if isinstance(action, Navigate):
                        await page("Page.navigate", {"url": url})
                    else:
                        await self._history(page, action.command)
            tabs = await page_targets(self._port)
        except (CdpError, OSError) as exc:
            return _response(409, {"detail": str(exc)})
        return _response(200, {"tabs": tabs})

    async def _front(self, cdp: Connection) -> OnPage:
        """Calls on the page the agent is looking at (`front_page`)."""
        front = await front_page(cdp, self._port)
        if front is None:
            raise CdpError("the browser has no page")
        attached = await cdp.call(
            "Target.attachToTarget", {"targetId": front.page["id"], "flatten": True}
        )
        session = str(attached.get("sessionId") or "")
        return partial(_on_session, cdp, session)

    async def _history(self, page: OnPage, command: str) -> None:
        if command == "reload":
            await page("Page.reload")
            return
        history = await page("Page.getNavigationHistory")
        entries = history.get("entries") or []
        index = int(history.get("currentIndex") or 0) + (-1 if command == "back" else 1)
        if 0 <= index < len(entries):
            await page("Page.navigateToHistoryEntry", {"entryId": entries[index]["id"]})

    # -- the window ---------------------------------------------------------

    async def _window(self, cdp: Connection) -> int | None:
        front = await front_page(cdp, self._port)
        if front is None:
            return None
        window = await cdp.call(
            "Browser.getWindowForTarget", {"targetId": front.page["id"]}
        )
        return int(window["windowId"]) if "windowId" in window else None

    async def _size(self) -> str | None:
        try:
            async with self._connection() as cdp:
                window = await self._window(cdp)
                if window is None:
                    return None
                bounds = (
                    await cdp.call("Browser.getWindowBounds", {"windowId": window})
                )["bounds"]
        except CdpError, KeyError, OSError:
            return None
        return f"{bounds.get('width')}x{bounds.get('height')}"

    async def resize_display(
        self, *, width: int, height: int, viewer: str | None = None
    ) -> str:
        """Fit the window to the pane. The picture follows: the next frame
        is the new size, and the viewer is told before it arrives."""
        del viewer
        width = max(_MIN_SIZE[0], min(_MAX_SIZE[0], int(width)))
        height = max(_MIN_SIZE[1], min(_MAX_SIZE[1], int(height)))
        try:
            async with self._connection() as cdp:
                window = await self._window(cdp)
                if window is None:
                    raise BrowserRelayUnavailable("the browser has no window")
                await cdp.call(
                    "Browser.setWindowBounds",
                    {"windowId": window, "bounds": {"width": width, "height": height}},
                )
        except (CdpError, OSError) as exc:
            raise BrowserRelayUnavailable(str(exc)) from exc
        return f"{width}x{height}"

    async def reset_display(self) -> str:
        return await self.resize_display(width=DEFAULT_SIZE[0], height=DEFAULT_SIZE[1])

    # -- the profile --------------------------------------------------------

    async def profile_cookies(self, *, start: bool = False) -> ProfileCookies:
        del start
        signed_in = marks.signed_in_sites(self._browser.marks_file)
        try:
            cookies = await list_cookie_domains(port=self._port)
        except BrowserNotRunning:
            return {"running": False, "cookies": [], "signed_in": signed_in}
        return {
            "running": True,
            "signed_in": signed_in,
            "cookies": [
                {
                    "domain": str(cookie.get("domain") or ""),
                    "expires": (
                        float(cookie["expires"])
                        if isinstance(cookie.get("expires"), (int, float))
                        else None
                    ),
                }
                for cookie in cookies
                if cookie.get("domain")
            ],
        }

    async def mark_signed_in(self, *, site: str) -> None:
        await run_blocking(
            partial(marks.mark_signed_in, site, self._browser.marks_file),
            limiter="cpu_bound",
        )

    async def forget_cookies(self, *, domains: list[str], sites: list[str]) -> int:
        try:
            outcome = await forget_domains(domains, port=self._port)
        except BrowserNotRunning as exc:
            raise BrowserRelayUnavailable(str(exc)) from exc
        if outcome.refused:
            raise BrowserRelayUnavailable(
                f"the browser refused to clear {outcome.refused} of "
                f"{outcome.origins} origins; still signed in"
            )
        await run_blocking(
            partial(marks.forget_marks, sites, self._browser.marks_file),
            limiter="cpu_bound",
        )
        return outcome.dropped

    # -- the picture --------------------------------------------------------

    def view_handler(self, *, mode: str) -> ViewHandler:
        """What carries one viewer's socket: an RFB server fed by Chrome."""
        mode = CONTROL if mode == CONTROL else VIEW

        async def serve(
            send: Callable[[bytes], Awaitable[None]],
            receive: Callable[[], Awaitable[bytes | None]],
        ) -> None:
            try:
                cdp = await Connection.open(self._port)
            except (CdpError, OSError) as exc:
                raise BrowserRelayUnavailable(str(exc)) from exc
            _VIEWERS[self.provider_id] = _VIEWERS.get(self.provider_id, 0) + 1
            try:
                await RfbBridge(
                    cdp, port=self._port, mode=mode, send=send, receive=receive
                ).run()
            finally:
                _VIEWERS[self.provider_id] = max(
                    0, _VIEWERS.get(self.provider_id, 1) - 1
                )
                await cdp.close()

        return serve


__all__ = ["DEFAULT_SIZE", "HostBrowserRelay", "ViewHandler"]
