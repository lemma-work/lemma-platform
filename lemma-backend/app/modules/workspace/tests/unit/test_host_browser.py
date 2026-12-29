"""The agent's browser on the Mac, from the backend's side, against a stand-in
Chrome: a real loopback server that answers the HTTP and CDP calls the gate
passes through, so the client, the RFB bridge, the relay and the capture are
exercised over real sockets with nothing patched.
"""

from __future__ import annotations

import asyncio
import base64
import json
import struct
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from websockets.asyncio.server import serve

from app.modules.workspace.services.host_browser import keys
from app.modules.workspace.services.host_browser.capture import (
    RenderFailed,
    render_page,
)
from app.modules.workspace.services.host_browser.cdp import (
    Connection,
    FrontPage,
    claim_page,
    front_page,
    release_page,
)
from app.modules.workspace.services.host_browser.placement import HostBrowser
from app.modules.workspace.services.host_browser.relay import HostBrowserRelay
from app.modules.workspace.services.host_browser.rfb import (
    CONTROL,
    Frame,
    VIEW,
    RfbBridge,
    compact_length,
    jpeg_size,
    tight_jpeg_update,
)


def _jpeg(width: int, height: int) -> bytes:
    """Enough of a JPEG for its size to be read: SOI, then a baseline SOF."""
    sof = struct.pack(">BHHB", 8, height, width, 3) + b"\x01\x11\x00" * 3
    return b"\xff\xd8\xff\xc0" + struct.pack(">H", len(sof) + 2) + sof + b"\xff\xd9"


class FakeChrome:
    """What headless Chrome answers behind the Agent Host's gate."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any], str | None]] = []
        self.targets: list[dict[str, str]] = [
            {"id": "T1", "type": "page", "url": "https://agent.test/", "title": "Agent"}
        ]
        self.activated: list[str] = []
        #: The page Chrome shows, as headless Chrome for Testing does (seen in
        #: 148): one per window; a new foreground tab, `/json/activate` and
        #: `Page.bringToFront` show theirs, a background tab does not, and
        #: closing the shown page shows the next one listed. The list itself
        #: puts each new or activated page first, background ones included.
        self.shown: str | None = "T1"
        #: Pages whose evaluations fail, as a page under a dialog does.
        self.silent: set[str] = set()
        #: Frames the screencast shows, in order: the first on start, each
        #: next one only once the one before was acknowledged, as Chrome does.
        self.frames: list[tuple[bytes, dict[str, float]]] = [
            (_jpeg(800, 600), {"deviceWidth": 1600, "deviceHeight": 1200})
        ]
        self._screencast: str | None = None
        self.html = "<html><head><title>Late</title></head><body>later</body></html>"
        self.navigate_error = ""
        self.documents: list[str] = []
        #: Runs once Chrome has read its list of pages and before the client
        #: has it: what changes here, that list does not say.
        self.while_listing: Callable[[], None] = lambda: None
        #: Cleared while a page's `pagehide` handler runs: a close is answered
        #: at once, and the tab is listed until the handler is done. The
        #: connection is not read meanwhile, as by a Chrome that is stuck.
        self.unloaded = asyncio.Event()
        self.unloaded.set()
        self.port = 0
        self._server = None
        self._sockets: list[Any] = []

    async def __aenter__(self) -> FakeChrome:
        self._server = await serve(
            self._socket, "127.0.0.1", 0, process_request=self._http
        )
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_exc) -> None:
        self.unloaded.set()
        self._server.close()
        await self._server.wait_closed()

    def methods(self) -> list[str]:
        return [method for method, _params, _session in self.calls]

    def params_of(self, method: str) -> list[dict[str, Any]]:
        return [params for name, params, _session in self.calls if name == method]

    def _http(self, connection, request):
        path = request.path
        if path == "/json/version":
            body = {
                "webSocketDebuggerUrl": f"ws://127.0.0.1:{self.port}/devtools/browser/b"
            }
            return connection.respond(200, json.dumps(body))
        if path == "/json/list":
            listed = json.dumps(self.targets)
            self.while_listing()
            return connection.respond(200, listed)
        for action in ("activate", "close"):
            prefix = f"/json/{action}/"
            if path.startswith(prefix):
                target = path[len(prefix) :]
                known = [t for t in self.targets if t["id"] == target]
                if not known:
                    return connection.respond(404, "No such target id")
                if action == "activate":
                    self.activated.append(target)
                    self.targets = known + [
                        t for t in self.targets if t["id"] != target
                    ]
                    self.shown = target
                else:
                    self._close(target)
                return connection.respond(200, "ok")
        return None

    async def _socket(self, socket) -> None:
        self._sockets.append(socket)
        async for raw in socket:
            message = json.loads(raw)
            method = message["method"]
            params = message.get("params") or {}
            session = message.get("sessionId")
            self.calls.append((method, params, session))
            result, events = self._answer(method, params, session)
            reply: dict[str, Any] = {"id": message["id"], "result": result}
            if isinstance(result, Exception):
                reply = {"id": message["id"], "error": {"message": str(result)}}
            await socket.send(json.dumps(reply))
            if method == "Target.closeTarget":
                socket.transport.pause_reading()
                await self.unloaded.wait()
                socket.transport.resume_reading()
                self._close(params["targetId"])
            for event in events:
                await socket.send(json.dumps(event))

    def _next_frame(self) -> list[dict[str, Any]]:
        if not self.frames:
            return []
        jpeg, metadata = self.frames.pop(0)
        return [
            {
                "method": "Page.screencastFrame",
                "sessionId": self._screencast,
                "params": {
                    "data": base64.b64encode(jpeg).decode(),
                    "sessionId": 1,
                    "metadata": metadata,
                },
            }
        ]

    def _close(self, target: str) -> None:
        self.targets = [t for t in self.targets if t["id"] != target]
        if self.shown == target:
            self.shown = self.targets[0]["id"] if self.targets else None

    def _answer(self, method, params, session):
        events: list[dict[str, Any]] = []
        page = session[2:] if session else None  # "S-<target>"
        if method == "Target.createTarget":
            target = f"T{len(self.targets) + 1}"
            self.targets.insert(
                0, {"id": target, "type": "page", "url": params["url"], "title": ""}
            )
            if not params.get("background"):
                self.shown = target
            return {"targetId": target}, events
        if method == "Target.closeTarget":
            gone = {"sessionId": f"S-{params['targetId']}", **params}
            events.append({"method": "Target.detachedFromTarget", "params": gone})
            return {"success": True}, events
        if method == "Target.attachToTarget":
            return {"sessionId": f"S-{params['targetId']}"}, events
        if method == "Page.bringToFront":
            self.shown = page
            return {}, events
        if method == "Runtime.evaluate" and "visibilityState" in params["expression"]:
            if page in self.silent:
                return RuntimeError("Execution context was destroyed."), events
            state = "visible" if page == self.shown else "hidden"
            return {"result": {"type": "string", "value": state}}, events
        if method == "Page.navigate":
            # Each document request the page makes, its redirects included,
            # paused for the client to decide when it enabled `Fetch`.
            for index, url in enumerate(self.documents):
                events.append(
                    {
                        "method": "Fetch.requestPaused",
                        "sessionId": session,
                        "params": {"requestId": f"R{index}", "request": {"url": url}},
                    }
                )
            if self.navigate_error:
                return {"errorText": self.navigate_error}, events
            events.append(
                {"method": "Page.loadEventFired", "params": {}, "sessionId": session}
            )
            return {"frameId": "F"}, events
        if method == "Runtime.evaluate":
            expression = params["expression"]
            if "outerHTML" in expression:
                value = json.dumps(
                    {
                        "html": self.html,
                        "title": "Late",
                        "url": "https://late.test/final",
                    }
                )
            else:
                value = "selected words"
            return {"result": {"type": "string", "value": value}}, events
        if method == "Page.getLayoutMetrics":
            return {"cssContentSize": {"width": 1024, "height": 50_000}}, events
        if method == "Page.captureScreenshot":
            return {"data": base64.b64encode(b"picture").decode()}, events
        if method == "Page.printToPDF":
            return {"data": base64.b64encode(b"%PDF-1.7").decode()}, events
        if method == "Page.startScreencast":
            self._screencast = session
            events.extend(self._next_frame())
            return {}, events
        if method == "Page.screencastFrameAck":
            events.extend(self._next_frame())
            return {}, events
        if method == "Browser.getWindowForTarget":
            return {"windowId": 1}, events
        if method == "Browser.getWindowBounds":
            return {"bounds": {"width": 1440, "height": 960}}, events
        return {}, events


# -- RFB framing --------------------------------------------------------------


def test_a_jpegs_size_is_read_from_its_frame_header():
    assert jpeg_size(_jpeg(1440, 960)) == (1440, 960)
    assert jpeg_size(b"not a jpeg") is None


@pytest.mark.parametrize(
    ("length", "encoded"),
    [(5, b"\x05"), (200, b"\xc8\x01"), (20_000, b"\xa0\x9c\x01")],
)
def test_tight_lengths_are_compact(length, encoded):
    assert compact_length(length) == encoded


def test_a_resized_frame_is_announced_before_it_is_sent():
    jpeg = _jpeg(10, 20)
    update = tight_jpeg_update(jpeg, 10, 20, resized=True)
    kind, rects = struct.unpack(">BxH", update[:4])
    assert (kind, rects) == (0, 2)
    assert struct.unpack(">HHHHi", update[4:16]) == (0, 0, 10, 20, -223)
    assert struct.unpack(">HHHHi", update[16:28]) == (0, 0, 10, 20, 7)
    assert update[28] == 0x90
    assert update.endswith(jpeg)


# -- the live view ----------------------------------------------------------


class Viewer:
    """noVNC's side of one socket."""

    def __init__(self) -> None:
        self.inbox: asyncio.Queue[bytes | None] = asyncio.Queue()
        self.received = bytearray()
        self.arrived = asyncio.Event()

    async def send(self, data: bytes) -> None:
        self.received.extend(data)
        self.arrived.set()

    async def receive(self) -> bytes | None:
        return await self.inbox.get()

    def says(self, data: bytes) -> None:
        self.inbox.put_nowait(data)

    async def wait_for(self, size: int) -> bytes:
        while len(self.received) < size:
            self.arrived.clear()
            await asyncio.wait_for(self.arrived.wait(), timeout=5)
        out = bytes(self.received[:size])
        del self.received[:size]
        return out


async def _connect_viewer(
    chrome: FakeChrome, mode: str, *, encodings: tuple[int, ...] = (7, -223)
):
    cdp = await Connection.open(chrome.port)
    viewer = Viewer()
    bridge = asyncio.create_task(
        RfbBridge(
            cdp, port=chrome.port, mode=mode, send=viewer.send, receive=viewer.receive
        ).run()
    )
    assert await viewer.wait_for(12) == b"RFB 003.008\n"
    viewer.says(b"RFB 003.008\n")
    assert await viewer.wait_for(2) == b"\x01\x01"
    viewer.says(b"\x01")
    assert await viewer.wait_for(4) == b"\x00\x00\x00\x00"
    viewer.says(b"\x01")
    init = await viewer.wait_for(24)
    name_length = struct.unpack(">I", init[20:24])[0]
    await viewer.wait_for(name_length)
    # Tight and DesktopSize, as noVNC asks.
    viewer.says(struct.pack(f">BxH{len(encodings)}i", 2, len(encodings), *encodings))
    return cdp, viewer, bridge, struct.unpack(">HH", init[:4])


async def _close(cdp, viewer, bridge):
    viewer.says(None)
    await asyncio.wait_for(bridge, timeout=5)
    await cdp.close()


async def test_the_viewer_sees_the_agents_page_and_clicks_land_where_aimed():
    async with FakeChrome() as chrome:
        cdp, viewer, bridge, size = await _connect_viewer(chrome, CONTROL)
        assert size == (800, 600), "the framebuffer is the frame"
        viewer.says(struct.pack(">BBHHHH", 3, 0, 0, 0, 800, 600))
        header = await viewer.wait_for(4)
        assert struct.unpack(">BxH", header) == (0, 1)
        rect = await viewer.wait_for(13)
        assert struct.unpack(">HHHHi", rect[:12]) == (0, 0, 800, 600, 7)

        # A click at (400, 300) on an 800-wide picture of a 1600-wide page.
        viewer.says(struct.pack(">BBHH", 5, 1, 400, 300))
        viewer.says(struct.pack(">BBHH", 5, 0, 400, 300))
        await _until(lambda: len(chrome.params_of("Input.dispatchMouseEvent")) >= 2)
        pressed, released = chrome.params_of("Input.dispatchMouseEvent")[:2]
        assert pressed["type"] == "mousePressed" and pressed["button"] == "left"
        assert (pressed["x"], pressed["y"]) == (800.0, 600.0)
        assert released["type"] == "mouseReleased"
        await _close(cdp, viewer, bridge)
        assert "Page.stopScreencast" in chrome.methods()


async def test_a_paste_types_the_viewers_text_into_the_page():
    async with FakeChrome() as chrome:
        cdp, viewer, bridge, _size = await _connect_viewer(chrome, CONTROL)
        text = b"hunter2 is not my password"
        viewer.says(struct.pack(">BxxxI", 6, len(text)) + text)
        viewer.says(struct.pack(">BBxxI", 4, 1, 0xFFE3))  # Control down
        viewer.says(struct.pack(">BBxxI", 4, 1, ord("v")))
        # Ordered after the keys above: once Chrome has its key-up, the bridge
        # has handled everything sent before it.
        viewer.says(struct.pack(">BBxxI", 4, 0, 0xFFE3))
        await _until(lambda: _key_up(chrome, "Control"))
        assert chrome.params_of("Input.insertText") == [{"text": text.decode()}]
        assert not [
            event
            for event in chrome.params_of("Input.dispatchKeyEvent")
            if event.get("key") == "v" and event["type"] != "keyUp"
        ], "the V itself is not typed"
        await _close(cdp, viewer, bridge)


async def test_a_watcher_cannot_steer():
    async with FakeChrome() as chrome:
        cdp, viewer, bridge, _size = await _connect_viewer(chrome, VIEW)
        viewer.says(struct.pack(">BBHH", 5, 1, 10, 10))
        viewer.says(struct.pack(">BBxxI", 4, 1, ord("a")))
        # Answered in order: once the frame comes, the input before it has
        # been handled -- and dropped.
        viewer.says(struct.pack(">BBHHHH", 3, 0, 0, 0, 800, 600))
        await viewer.wait_for(4)
        assert not [m for m in chrome.methods() if m.startswith("Input.")]
        await _close(cdp, viewer, bridge)


# -- web_fetch's render -----------------------------------------------------


async def test_a_render_uses_a_background_tab_of_its_own_and_closes_it():
    async with FakeChrome() as chrome:
        rendered = await render_page(
            chrome.port, "https://late.test/", formats=["pdf", "png"], timeout=20
        )
        assert rendered.html == chrome.html
        assert rendered.url == "https://late.test/final"
        assert rendered.files == {"pdf": b"%PDF-1.7", "png": b"picture"}
        (created,) = chrome.params_of("Target.createTarget")
        assert created["background"] is True
        assert chrome.params_of("Target.closeTarget") == [{"targetId": "T2"}]
        assert [t["id"] for t in chrome.targets] == ["T1"], (
            "the agent's tab is left alone"
        )
        (shot,) = chrome.params_of("Page.captureScreenshot")
        assert shot["clip"]["height"] == 16_384, "a very long page is cut"


async def test_a_page_the_browser_cannot_open_is_a_reason_not_a_crash():
    async with FakeChrome() as chrome:
        chrome.navigate_error = "net::ERR_NAME_NOT_RESOLVED"
        with pytest.raises(RenderFailed, match="ERR_NAME_NOT_RESOLVED"):
            await render_page(
                chrome.port, "https://nowhere.test/", formats=[], timeout=20
            )
        assert chrome.params_of("Target.closeTarget"), "the tab is closed anyway"


async def test_a_page_still_loading_at_the_deadline_is_a_reason():
    async with FakeChrome() as chrome:
        with pytest.raises(RenderFailed, match="did not finish"):
            await render_page(chrome.port, "https://a.test/", formats=[], timeout=0.5)
        assert [t["id"] for t in chrome.targets] == ["T1"], "the tab is closed anyway"


async def test_a_redirect_to_this_macs_own_services_is_never_requested():
    """A public page that redirects to loopback: the redirect's request is
    failed before Chrome makes it. (Chrome then fails the navigation with
    `net::ERR_BLOCKED_BY_CLIENT`, which is a `RenderFailed` like any other.)"""
    async with FakeChrome() as chrome:
        chrome.documents = ["https://public.test/", "http://127.0.0.1:8711/admin"]
        await render_page(chrome.port, "https://public.test/", formats=[], timeout=20)
        (enabled,) = chrome.params_of("Fetch.enable")
        assert enabled["patterns"] == [
            {"resourceType": "Document", "requestStage": "Request"}
        ]
    assert chrome.params_of("Fetch.continueRequest") == [{"requestId": "R0"}]
    assert chrome.params_of("Fetch.failRequest") == [
        {"requestId": "R1", "errorReason": "BlockedByClient"}
    ]


async def test_no_browser_is_a_reason():
    with pytest.raises(RenderFailed, match="did not answer"):
        await render_page(1, "https://a.test/", formats=[], timeout=5)


# -- the relay ----------------------------------------------------------------


def _relay(chrome: FakeChrome, profile: Path | None = None) -> HostBrowserRelay:
    return HostBrowserRelay(
        HostBrowser(
            host_id=uuid4(), cdp_port=chrome.port, profile=profile, installed=True
        )
    )


async def test_sign_in_brings_a_tab_on_that_site_forward_or_opens_one():
    async with FakeChrome() as chrome:
        relay = _relay(chrome)
        chrome.targets.append(
            {"id": "T9", "type": "page", "url": "https://github.com/login", "title": ""}
        )
        shown = await relay.ensure_browser(origin="https://github.com")
        assert shown["target_id"] == "T9" and chrome.activated == ["T9"]

        shown = await relay.ensure_browser(origin="https://gitlab.com")
        (created,) = chrome.params_of("Target.createTarget")
        assert created["url"] == "https://gitlab.com"
        assert shown["target_id"] == chrome.targets[0]["id"]


async def test_the_toolbar_navigates_the_page_in_front():
    async with FakeChrome() as chrome:
        relay = _relay(chrome)
        response = await relay.request(
            "POST",
            "/browser:command",
            json_body={"action": {"command": "navigate", "url": "example.com"}},
        )
        assert response.status_code == 200, response.text
        (navigated,) = chrome.params_of("Page.navigate")
        target = urlsplit(navigated["url"])
        assert (target.scheme, target.hostname) == ("https", "example.com")
        assert response.json()["tabs"][0]["id"] == "T1"


async def test_the_window_follows_the_pane_within_limits():
    async with FakeChrome() as chrome:
        relay = _relay(chrome)
        assert await relay.resize_display(width=99_999, height=10) == "3840x240"
        (bounds,) = chrome.params_of("Browser.setWindowBounds")
        assert bounds["bounds"] == {"width": 3840, "height": 240}
        display = await relay.request("GET", "/display")
        assert display.json()["size"] == "1440x960"


def test_the_sign_in_marks_live_beside_the_profile():
    browser = HostBrowser(
        host_id=uuid4(), cdp_port=1, profile=Path("/d/browser/profile"), installed=True
    )
    assert browser.marks_file == Path("/d/browser/signed-in.json")
    assert (
        HostBrowser(
            host_id=uuid4(), cdp_port=1, profile=None, installed=False
        ).marks_file
        is None
    )


_EXTENDED_CLIPBOARD = -1063131698
_CLIP_TEXT, _CLIP_CAPS, _CLIP_REQUEST = 1, 1 << 24, 1 << 25
_CLIP_NOTIFY, _CLIP_PROVIDE = 1 << 27, 1 << 28


def _pointer(x: int, y: int, mask: int = 0) -> bytes:
    return struct.pack(">BBHH", 5, mask, x, y)


def _key(keysym: int, *, down: bool = True) -> bytes:
    return struct.pack(">BBxxI", 4, int(down), keysym)


def _update_request() -> bytes:
    return struct.pack(">BBHHHH", 3, 0, 0, 0, 4096, 4096)


async def _frame_header(viewer: Viewer) -> list[tuple[int, int, int, int, int]]:
    """The rectangles of the next FramebufferUpdate, their payload consumed."""
    _kind, count = struct.unpack(">BxH", await viewer.wait_for(4))
    rects = []
    for _ in range(count):
        rect = struct.unpack(">HHHHi", await viewer.wait_for(12))
        rects.append(rect)
        if rect[4] == 7:
            await viewer.wait_for(1)
            length, shift, value = 0, 0, 0x80
            while value & 0x80:
                value = (await viewer.wait_for(1))[0]
                length |= (value & 0x7F) << shift
                shift += 7
            await viewer.wait_for(length)
    return rects


async def _until(condition, *, seconds: float = 5.0) -> None:
    """Wait on ``condition``, never on the clock alone."""
    deadline = asyncio.get_running_loop().time() + seconds
    while not condition():
        assert asyncio.get_running_loop().time() < deadline, "never happened"
        await asyncio.sleep(0.01)


def _key_up(chrome: FakeChrome, key: str) -> bool:
    return any(
        event["type"] == "keyUp" and event.get("key") == key
        for event in chrome.params_of("Input.dispatchKeyEvent")
    )


def _mouse(chrome: FakeChrome, kind: str) -> list[tuple[float, float]]:
    return [
        (event["x"], event["y"])
        for event in chrome.params_of("Input.dispatchMouseEvent")
        if event["type"] == kind
    ]


async def test_a_hidpi_frame_maps_clicks_back_to_css_pixels():
    async with FakeChrome() as chrome:
        # Device pixel ratio 2: the picture is twice the page's CSS size.
        chrome.frames = [(_jpeg(1600, 1200), {"deviceWidth": 800, "deviceHeight": 600})]
        cdp, viewer, bridge, size = await _connect_viewer(chrome, CONTROL)
        assert size == (1600, 1200)
        viewer.says(_pointer(1600, 1200, 1))
        viewer.says(_pointer(1600, 1200, 0))
        await _until(lambda: _mouse(chrome, "mouseReleased"))
        assert _mouse(chrome, "mousePressed") == [(800.0, 600.0)]
        await _close(cdp, viewer, bridge)


async def test_after_a_resize_a_click_maps_through_the_frame_the_viewer_sees():
    async with FakeChrome() as chrome:
        chrome.frames = [
            (_jpeg(800, 600), {"deviceWidth": 800, "deviceHeight": 600}),
            (_jpeg(1000, 500), {"deviceWidth": 2000, "deviceHeight": 1000}),
        ]
        cdp, viewer, bridge, _size = await _connect_viewer(chrome, CONTROL)
        viewer.says(_update_request())
        assert await _frame_header(viewer) == [(0, 0, 800, 600, 7)]
        # Acked, so Chrome sends the resized frame.
        await _until(lambda: not chrome.frames)
        # The resized frame has arrived, but the viewer still shows the old
        # one: its click is in the old frame's pixels.
        viewer.says(_pointer(400, 300, 1))
        viewer.says(_pointer(400, 300, 0))
        await _until(lambda: _mouse(chrome, "mouseReleased"))
        assert _mouse(chrome, "mousePressed") == [(400.0, 300.0)]

        viewer.says(_update_request())
        assert await _frame_header(viewer) == [
            (0, 0, 1000, 500, -223),
            (0, 0, 1000, 500, 7),
        ]
        viewer.says(_pointer(500, 250, 1))
        viewer.says(_pointer(500, 250, 0))
        await _until(lambda: len(_mouse(chrome, "mouseReleased")) >= 2)
        assert _mouse(chrome, "mousePressed")[-1] == (1000.0, 500.0)
        await _close(cdp, viewer, bridge)


async def test_a_frame_is_acknowledged_only_once_the_viewer_has_it():
    async with FakeChrome() as chrome:
        chrome.frames = [
            (_jpeg(800, 600), {"deviceWidth": 800, "deviceHeight": 600}),
            (_jpeg(800, 600), {"deviceWidth": 800, "deviceHeight": 600}),
            (_jpeg(800, 600), {"deviceWidth": 800, "deviceHeight": 600}),
        ]
        cdp, viewer, bridge, _size = await _connect_viewer(chrome, CONTROL)
        await _until(lambda: len(chrome.frames) == 2)
        # A viewer that has asked for nothing holds Chrome at one frame.
        assert chrome.methods().count("Page.screencastFrameAck") == 0
        assert len(chrome.frames) == 2

        viewer.says(_update_request())
        await _frame_header(viewer)
        await _until(lambda: len(chrome.frames) == 1)
        assert chrome.methods().count("Page.screencastFrameAck") == 1
        assert len(chrome.frames) == 1, "the next frame came only after the ack"
        await _close(cdp, viewer, bridge)


async def test_keys_from_other_layouts_and_with_modifiers():
    async with FakeChrome() as chrome:
        cdp, viewer, bridge, _size = await _connect_viewer(chrome, CONTROL)
        viewer.says(_key(0x6C1))  # Cyrillic_a, as noVNC sends a Russian "а"
        viewer.says(_key(0x6C1, down=False))
        viewer.says(_key(0xFC))  # udiaeresis: German "ü"
        viewer.says(_key(0x010020AC))  # "€" by Unicode offset
        viewer.says(_key(0xFFE1))  # Shift
        viewer.says(_key(0xFF51))  # ArrowLeft: extend the selection
        viewer.says(_key(0xFFE1, down=False))
        viewer.says(_key(0xFFEB))  # Cmd, as noVNC sends it from a Mac
        viewer.says(_key(ord("a")))
        await _until(
            lambda: any(
                e.get("key") == "a" for e in chrome.params_of("Input.dispatchKeyEvent")
            )
        )
        events = chrome.params_of("Input.dispatchKeyEvent")
        typed = [e["text"] for e in events if e["type"] == "keyDown"]
        assert typed == ["а", "ü", "€"]
        (arrow,) = [e for e in events if e["key"] == "ArrowLeft"]
        assert arrow["type"] == "rawKeyDown" and arrow["modifiers"] == keys.SHIFT
        (select_all,) = [e for e in events if e["key"] == "a"]
        assert select_all["commands"] == ["selectAll"]
        assert select_all["modifiers"] == keys.META
        await _close(cdp, viewer, bridge)


async def test_a_utf8_paste_arrives_whole_even_after_its_ctrl_v():
    text = "first line\nsecond line – 😀 привет"
    async with FakeChrome() as chrome:
        cdp, viewer, bridge, _size = await _connect_viewer(
            chrome, CONTROL, encodings=(7, -223, _EXTENDED_CLIPBOARD)
        )
        kind, length = struct.unpack(">Bxxxi", await viewer.wait_for(8))
        body = await viewer.wait_for(-length)
        flags = struct.unpack(">I", body[:4])[0]
        assert kind == 3 and flags & _CLIP_CAPS and flags & _CLIP_NOTIFY
        assert flags & _CLIP_PROVIDE and flags & _CLIP_TEXT

        # noVNC: its caps back, then on paste a notify and Ctrl+V at once.
        viewer.says(
            struct.pack(">Bxxxi", 6, -8)
            + struct.pack(">II", _CLIP_CAPS | _CLIP_TEXT, 0)
        )
        viewer.says(
            struct.pack(">Bxxxi", 6, -4) + struct.pack(">I", _CLIP_NOTIFY | _CLIP_TEXT)
        )
        viewer.says(_key(0xFFE3))
        viewer.says(_key(ord("v")))
        kind, length = struct.unpack(">Bxxxi", await viewer.wait_for(8))
        request = struct.unpack(">I", await viewer.wait_for(-length))[0]
        assert request == _CLIP_REQUEST | _CLIP_TEXT
        viewer.says(_key(0xFFE3, down=False))
        await _until(lambda: _key_up(chrome, "Control"))
        assert chrome.params_of("Input.insertText") == [], (
            "nothing typed before the text"
        )

        data = (text.replace("\n", "\r\n") + "\0").encode()
        provide = struct.pack(">I", _CLIP_PROVIDE | _CLIP_TEXT) + zlib.compress(
            struct.pack(">I", len(data)) + data
        )
        viewer.says(struct.pack(">Bxxxi", 6, -len(provide)) + provide)
        await _until(lambda: chrome.params_of("Input.insertText"))
        assert chrome.params_of("Input.insertText") == [{"text": text}]
        await _close(cdp, viewer, bridge)


async def test_a_copy_goes_to_the_viewer_as_utf8():
    async with FakeChrome() as chrome:
        cdp, viewer, bridge, _size = await _connect_viewer(
            chrome, CONTROL, encodings=(7, -223, _EXTENDED_CLIPBOARD)
        )
        _kind, length = struct.unpack(">Bxxxi", await viewer.wait_for(8))
        await viewer.wait_for(-length)
        viewer.says(_key(0xFFE3))
        viewer.says(_key(ord("c")))
        _kind, length = struct.unpack(">Bxxxi", await viewer.wait_for(8))
        body = await viewer.wait_for(-length)
        assert struct.unpack(">I", body[:4])[0] == _CLIP_PROVIDE | _CLIP_TEXT
        data = zlib.decompress(body[4:])
        size = struct.unpack(">I", data[:4])[0]
        assert data[4 : 4 + size].decode() == "selected words\0"
        await _close(cdp, viewer, bridge)


async def test_the_pane_is_told_vnc_up_front_rather_than_failing_over():
    from app.modules.workspace.services.browser_stream_status import stream_details

    async with FakeChrome() as chrome:
        details = await stream_details(_relay(chrome), uuid4())
    assert details["transport"] == "vnc"
    assert details["size"] == "1440x960"


class _RecordingCdp:
    """Only what input reaches: the CDP messages sent without waiting."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, dict[str, Any], str | None]] = []

    def send_nowait(self, method, params=None, *, session=None):
        self.sent.append((method, params or {}, session))


async def _no_viewer(_data: bytes) -> None:
    return None


async def _nothing() -> bytes | None:
    return None


def _shown(session: str) -> Frame:
    return Frame(
        jpeg=b"", width=800, height=600, css_width=800, css_height=600, session=session
    )


def _bridge_on(session: str, *, shown: str) -> tuple[RfbBridge, _RecordingCdp]:
    cdp = _RecordingCdp()
    bridge = RfbBridge(cdp, port=0, mode=CONTROL, send=_no_viewer, receive=_nothing)
    bridge._session = session
    bridge._shown = _shown(shown)
    return bridge, cdp


async def test_no_input_lands_on_a_page_the_viewer_has_not_been_shown():
    # The screencast moved to page B; the viewer still looks at A's picture.
    bridge, cdp = _bridge_on("S-B", shown="S-A")
    await bridge._handle(5, struct.pack(">BHH", 1, 10, 10))
    await bridge._handle(4, struct.pack(">BxxI", 1, ord("a")))
    assert cdp.sent == []

    # A modifier released meanwhile is not sent, but is no longer held.
    bridge._modifiers = keys.SHIFT
    await bridge._handle(4, struct.pack(">BxxI", 0, 0xFFE1))
    assert cdp.sent == []
    assert bridge._modifiers == 0, "Shift would ride on the next key of page B"

    # Once a frame of B has been sent, input goes to B.
    bridge._shown = _shown("S-B")
    await bridge._handle(5, struct.pack(">BHH", 1, 10, 10))
    assert [(method, session) for method, _p, session in cdp.sent] == [
        ("Input.dispatchMouseEvent", "S-B")
    ]


async def test_a_paste_waiting_for_its_text_lands_only_on_the_page_it_was_pressed_on():
    bridge, cdp = _bridge_on("S-A", shown="S-A")
    bridge._clipboard_asked = True
    bridge._modifiers = keys.CONTROL
    await bridge._key(ord("v"), down=True)
    assert cdp.sent == [], "nothing typed before the text"

    bridge._session = "S-B"  # the screencast followed another tab meanwhile
    data = b"secret\0"
    provide = struct.pack(">I", _CLIP_PROVIDE | _CLIP_TEXT) + zlib.compress(
        struct.pack(">I", len(data)) + data
    )
    await bridge._extended_cut_text(provide)
    assert not [m for m, _p, _s in cdp.sent if m == "Input.insertText"]


# -- which page is the agent's ------------------------------------------------


def _page(target: str, url: str = "https://agent.test/") -> dict[str, str]:
    return {"id": target, "type": "page", "url": url, "title": ""}


def _screencast_sessions(chrome: FakeChrome) -> list[str | None]:
    return [s for m, _p, s in chrome.calls if m == "Page.startScreencast"]


async def test_the_front_page_is_the_one_chrome_shows_not_the_one_listed_first():
    async with FakeChrome() as chrome:
        # A tab opened in the background is listed first, and is not shown.
        chrome.targets.insert(0, _page("T2", "about:blank"))
        cdp = await Connection.open(chrome.port)
        try:
            front = await front_page(cdp, chrome.port)
            assert front == FrontPage(
                page={"id": "T1", "title": "Agent", "url": "https://agent.test/"},
                shown=True,
            )

            chrome.shown = "T2"  # the agent switched to it
            front = await front_page(cdp, chrome.port)
            assert front is not None and front.page["id"] == "T2"
        finally:
            await cdp.close()


async def test_a_page_this_process_opened_is_never_the_front_page():
    async with FakeChrome() as chrome:
        # The agent's page closed while a render's tab was open: Chrome shows
        # the render's tab, which is still not the agent's.
        chrome.targets.insert(0, _page("T2", "about:blank"))
        chrome.shown = "T2"
        claim_page("T2")
        cdp = await Connection.open(chrome.port)
        try:
            front = await front_page(cdp, chrome.port)
            assert front is not None
            assert (front.page["id"], front.shown) == ("T1", False)
            release_page("T2")
            front = await front_page(cdp, chrome.port)
            assert front is not None and front.page["id"] == "T2"
        finally:
            release_page("T2")
            await cdp.close()


@pytest.mark.parametrize("change", [release_page, claim_page])
async def test_a_render_that_ends_or_starts_during_the_listing_is_left_out(
    change: Callable[[str], None],
):
    async with FakeChrome() as chrome:
        chrome.targets.insert(0, _page("T2", "about:blank"))
        # Chrome shows a page opened since: with none of these shown, the
        # first one listed is the answer, which must not be the render's.
        chrome.shown = "T3"
        if change is release_page:
            claim_page("T2")
        chrome.while_listing = lambda: change("T2")
        cdp = await Connection.open(chrome.port)
        try:
            front = await front_page(cdp, chrome.port, current="T1")
            assert front is not None
            assert (front.page["id"], front.shown) == ("T1", False)
        finally:
            release_page("T2")
            await cdp.close()


# The second deadline passes after the page is taken, while its tab closes.
@pytest.mark.parametrize(("closes", "timeout"), [(True, 20), (False, 3.5)])
async def test_a_renders_tab_is_left_out_until_chrome_has_closed_it(
    closes: bool, timeout: float
):
    async with FakeChrome() as chrome:
        chrome.shown = "T3"
        chrome.unloaded.clear()
        render = asyncio.create_task(
            render_page(chrome.port, "https://late.test/", formats=[], timeout=timeout)
        )
        await _until(lambda: chrome.params_of("Target.closeTarget"))
        cdp = await Connection.open(chrome.port)
        front = await front_page(cdp, chrome.port, current="T1")
        assert front is not None and front.page["id"] == "T1"
        if closes:
            chrome.unloaded.set()
        # A stuck Chrome holds the render for one short limit, not for good.
        rendered = await asyncio.wait_for(render, timeout=5)
        assert rendered.html == chrome.html
        await cdp.close()


async def test_a_page_that_cannot_say_keeps_its_viewer():
    async with FakeChrome() as chrome:
        chrome.targets.append(_page("T2"))
        chrome.shown = "T2"
        chrome.silent = {"T1"}  # a dialog is open on it
        cdp = await Connection.open(chrome.port)
        try:
            kept = await front_page(cdp, chrome.port, current="T1")
            assert kept is not None and kept.page["id"] == "T1"
            fresh = await front_page(cdp, chrome.port)
            assert fresh is not None and fresh.page["id"] == "T2"
        finally:
            await cdp.close()


async def test_the_pane_stays_on_the_agents_page_while_a_render_runs():
    async with FakeChrome() as chrome:
        cdp, viewer, bridge, _size = await _connect_viewer(chrome, VIEW)
        assert _screencast_sessions(chrome) == ["S-T1"]
        # The render's tab is listed first while it is open; the follower
        # checks every second, and the settle alone outlasts that.
        await render_page(chrome.port, "https://late.test/", formats=[], timeout=20)
        assert _screencast_sessions(chrome) == ["S-T1"]
        # Hidden behind the render's tab is not a reason to pull it forward.
        assert "Page.bringToFront" not in chrome.methods()

        chrome.targets.insert(0, _page("T3"))
        chrome.shown = "T3"  # the agent brings its new tab forward
        await _until(lambda: _screencast_sessions(chrome) == ["S-T1", "S-T3"])
        await _close(cdp, viewer, bridge)


async def test_the_pane_brings_a_hidden_page_forward_before_watching_it():
    async with FakeChrome() as chrome:
        chrome.shown = None
        cdp, viewer, bridge, _size = await _connect_viewer(chrome, VIEW)
        ordered = [
            (method, session)
            for method, _params, session in chrome.calls
            if method in {"Page.bringToFront", "Page.startScreencast"}
        ]
        assert ordered == [
            ("Page.bringToFront", "S-T1"),
            ("Page.startScreencast", "S-T1"),
        ]
        await _close(cdp, viewer, bridge)


async def test_the_toolbar_and_the_window_act_on_the_page_chrome_shows():
    async with FakeChrome() as chrome:
        chrome.targets.insert(0, _page("T2", "about:blank"))  # background, hidden
        relay = _relay(chrome)
        response = await relay.request(
            "POST",
            "/browser:command",
            json_body={"action": {"command": "navigate", "url": "example.com"}},
        )
        assert response.status_code == 200, response.text
        assert [s for m, _p, s in chrome.calls if m == "Page.navigate"] == ["S-T1"]
        response = await relay.request(
            "POST", "/browser:command", json_body={"action": {"command": "reload"}}
        )
        assert response.status_code == 200, response.text
        assert [s for m, _p, s in chrome.calls if m == "Page.reload"] == ["S-T1"]

        await relay.resize_display(width=1000, height=800)
        assert chrome.params_of("Browser.getWindowForTarget") == [{"targetId": "T1"}]
        shown = await relay.ensure_browser()
        assert shown["target_id"] == "T1"


async def test_a_viewer_that_draws_cursors_is_sent_an_arrow():
    """noVNC hides the person's pointer over the picture and draws the shape
    the server sends; with none sent, the pointer vanished over the pane."""
    from app.modules.workspace.services.host_browser.rfb_cursor import CURSOR

    async with FakeChrome() as chrome:
        cdp, viewer, bridge, _size = await _connect_viewer(
            chrome, CONTROL, encodings=(7, -223, CURSOR)
        )
        kind, rects = struct.unpack(">BxH", await viewer.wait_for(4))
        x, y, width, height, encoding = struct.unpack(
            ">HHHHi", await viewer.wait_for(12)
        )
        assert (kind, rects, encoding) == (0, 1, CURSOR)
        assert (x, y) == (0, 0), "the hotspot is the arrow's tip"
        body = await viewer.wait_for(width * height * 4 + (width + 7) // 8 * height)
        mask = body[width * height * 4 :]
        assert mask[0] & 0x80, "the tip is drawn"
        assert any(mask), "an arrow, not an empty cursor"
        await _close(cdp, viewer, bridge)
