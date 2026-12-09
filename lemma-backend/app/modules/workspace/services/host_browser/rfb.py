"""The agent's browser on this Mac, served to the app's VNC pane.

The pane speaks RFB (noVNC) -- the one picture protocol it has. There is no X
display on a Mac to put `x11vnc` in front of, so this is a small RFB server of
its own, fed by Chrome rather than by a framebuffer:

- **Pictures** are CDP's `Page.startScreencast` frames, each a JPEG of the
  whole viewport, sent as one Tight-encoded JPEG rectangle the size of the
  frame. The framebuffer *is* the frame: noVNC scales it to the pane, so a
  click lands where aimed with no translation here (the bug that retired the
  JSON frame pane, #736). A frame of another size (the window was resized)
  is announced with the DesktopSize pseudo-encoding first.
- **Input** is RFB's fixed vocabulary -- pointer, key, cut text -- turned into
  CDP `Input.*` calls here. The viewer never speaks CDP, so nothing it sends
  can become `Runtime.evaluate`; in `view` mode its input is dropped.
- **Paste** is the pane's own: it sends the text, then Ctrl+V. The text is
  typed with `Input.insertText` on that Ctrl+V, because a headless Chrome has
  no clipboard of its own to paste from. Plain RFB cut text is Latin-1, so
  this server offers the Extended Clipboard pseudo-encoding, which noVNC uses
  for UTF-8 -- an emoji or a line of Cyrillic arrives whole. noVNC announces
  such a paste and sends the text only when asked, which can be after its
  Ctrl+V; a Ctrl+V that arrives first waits for the text.
- **Coordinates** are mapped through the frame the viewer is looking at --
  the last one sent, not the newest received -- so a click made just before
  a resize still lands where it was aimed. A frame's own metadata says how
  many CSS pixels it covers, so a HiDPI frame maps 1:1 too.
- **Which tab**: the one Chrome shows (`cdp.front_page`), checked every
  second; the screencast moves with it, and brings a hidden one forward.

RFB pulls: a frame is sent only once the viewer has asked for one. Chrome
waits for each frame's acknowledgement before it sends the next, and a frame
is acknowledged only once it has been sent, so at most one frame is held here
and a slow viewer slows the screencast rather than filling memory.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
import base64
import struct
import time

from app.core.log.log import get_logger
from app.core.request_context import create_inherited_task
from app.modules.workspace.services.host_browser import keys
from app.modules.workspace.services.host_browser.clipboard import (
    CLIP_NOTIFY,
    CLIP_PROVIDE,
    CLIP_REQUEST,
    CLIP_TEXT,
    EXTENDED_CLIPBOARD,
    MAX_CUT_TEXT,
    clipboard_caps,
    extended_cut_text,
    provided_text,
    read_provided_text,
    server_cut_text,
)
from app.modules.workspace.services.host_browser.cdp import (
    CdpError,
    CdpObject,
    Connection,
    front_page,
)

logger = get_logger(__name__)

VIEW = "view"
CONTROL = "control"

_PROTOCOL_VERSION = b"RFB 003.008\n"
_SECURITY_NONE = 1

_TIGHT = 7
_DESKTOP_SIZE = -223
_JPEG_CONTROL = 0x90

#: Client-to-server message types and their fixed lengths, type byte included.
_SET_PIXEL_FORMAT = 0
_SET_ENCODINGS = 2
_UPDATE_REQUEST = 3
_KEY_EVENT = 4
_POINTER_EVENT = 5
_CLIENT_CUT_TEXT = 6
_FIXED_LENGTHS = {
    _SET_PIXEL_FORMAT: 20,
    _UPDATE_REQUEST: 10,
    _KEY_EVENT: 8,
    _POINTER_EVENT: 6,
}

_FOLLOW_EVERY_SECONDS = 1.0
_DOUBLE_CLICK_SECONDS = 0.5
_SCREENCAST_QUALITY = 70

#: RFB's pointer buttons, as CDP names them, by mask bit.
_BUTTONS = ((1, "left", 1), (2, "middle", 4), (4, "right", 2))
#: Wheel "buttons", and the scroll each press is.
_WHEEL = {8: (0, -120), 16: (0, 120), 32: (-120, 0), 64: (120, 0)}

Send = Callable[[bytes], Awaitable[None]]
Receive = Callable[[], Awaitable[bytes | None]]


class ViewerGone(Exception):
    """The viewer closed its socket."""


def jpeg_size(data: bytes) -> tuple[int, int] | None:
    """A JPEG's (width, height), read from its start-of-frame marker."""
    index = 2
    while index + 9 < len(data):
        if data[index] != 0xFF:
            return None
        marker = data[index + 1]
        length = struct.unpack(">H", data[index + 2 : index + 4])[0]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack(">HH", data[index + 5 : index + 9])
            return width, height
        index += 2 + length
    return None


def compact_length(length: int) -> bytes:
    """Tight's 1-3 byte length prefix."""
    out = bytearray([length & 0x7F])
    if length > 0x7F:
        out[0] |= 0x80
        out.append((length >> 7) & 0x7F)
        if length > 0x3FFF:
            out[1] |= 0x80
            out.append((length >> 14) & 0xFF)
    return bytes(out)


def tight_jpeg_update(jpeg: bytes, width: int, height: int, *, resized: bool) -> bytes:
    """One FramebufferUpdate: a DesktopSize if the size changed, then the frame."""
    rects = []
    if resized:
        rects.append(struct.pack(">HHHHi", 0, 0, width, height, _DESKTOP_SIZE))
    rects.append(
        struct.pack(">HHHHi", 0, 0, width, height, _TIGHT)
        + bytes([_JPEG_CONTROL])
        + compact_length(len(jpeg))
        + jpeg
    )
    return struct.pack(">BxH", 0, len(rects)) + b"".join(rects)


def server_init(width: int, height: int, name: str) -> bytes:
    """ServerInit: the size, 32-bit true colour, and a name."""
    pixel_format = struct.pack(">BBBBHHHBBBxxx", 32, 24, 0, 1, 255, 255, 255, 16, 8, 0)
    encoded = name.encode()
    return (
        struct.pack(">HH", width, height)
        + pixel_format
        + struct.pack(">I", len(encoded))
        + encoded
    )


@dataclass
class Frame:
    jpeg: bytes
    width: int
    height: int
    #: The page's size in CSS pixels, which input coordinates are in.
    css_width: float
    css_height: float
    #: The CDP session and screencast frame to acknowledge once it is sent.
    #: None once acknowledged.
    session: str | None = None
    ack: object = None


class _Reader:
    """Bytes from the viewer, however its WebSocket frames cut them."""

    def __init__(self, receive: Receive) -> None:
        self._receive = receive
        self._buffer = bytearray()

    async def exactly(self, count: int) -> bytes:
        while len(self._buffer) < count:
            chunk = await self._receive()
            if chunk is None:
                raise ViewerGone
            self._buffer.extend(chunk)
        out = bytes(self._buffer[:count])
        del self._buffer[:count]
        return out


class RfbBridge:
    """One viewer of the agent's browser, over RFB."""

    def __init__(
        self,
        connection: Connection,
        *,
        port: int,
        mode: str,
        send: Send,
        receive: Receive,
    ) -> None:
        self._cdp = connection
        self._port = port
        self._mode = mode
        self._send = send
        self._reader = _Reader(receive)
        self._session: str | None = None
        self._target: str | None = None
        self._frame: Frame | None = None
        #: The frame the viewer is looking at: what its coordinates mean.
        self._shown: Frame | None = None
        self._sent_size: tuple[int, int] | None = None
        self._wanted = asyncio.Event()
        self._fresh = asyncio.Event()
        self._tight = False
        self._desktop_size = False
        self._buttons = 0
        self._modifiers = 0
        self._last_click: tuple[float, int, int, int] | None = None
        self._release_clicks = 1
        self._cut_text = ""
        self._extended_clipboard = False
        #: A paste announced and asked for, whose text has not come yet.
        self._clipboard_asked = False
        #: The page session a Ctrl+V was pressed on while its text was still
        #: on the way: the text goes there, or nowhere.
        self._paste_waiting: str | None = None

    async def run(self) -> None:
        """Serve the viewer until it leaves or the browser goes."""
        self._cdp.on("Page.screencastFrame", self._on_frame)
        await self._follow()
        if self._frame is None:
            await self._wait_first_frame()
        width, height = self._initial_size()
        await self._handshake(width, height)
        self._sent_size = (width, height)
        self._shown = self._frame
        tasks = [
            create_inherited_task(self._read_messages()),
            create_inherited_task(self._pump_frames()),
            create_inherited_task(self._follow_loop()),
            create_inherited_task(self._cdp.closed.wait()),
        ]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            for task in tasks:
                with suppress(asyncio.CancelledError, ViewerGone, CdpError):
                    await task
            await self._stop_screencast()

    # -- the picture ------------------------------------------------------

    def _initial_size(self) -> tuple[int, int]:
        if self._frame is not None:
            return self._frame.width, self._frame.height
        return 1440, 960

    async def _wait_first_frame(self) -> None:
        with suppress(asyncio.TimeoutError):
            await asyncio.wait_for(self._fresh.wait(), timeout=5.0)

    async def _on_frame(self, event: CdpObject) -> None:
        params = event.get("params") or {}
        if event.get("sessionId") != self._session:
            return
        jpeg = base64.b64decode(params.get("data") or "")
        size = jpeg_size(jpeg)
        frame_ack = params.get("sessionId")
        if size is None:
            self._acknowledge(self._session, frame_ack)
            return
        metadata = params.get("metadata") or {}
        self._frame = Frame(
            jpeg=jpeg,
            width=size[0],
            height=size[1],
            css_width=float(metadata.get("deviceWidth") or size[0]),
            css_height=float(metadata.get("deviceHeight") or size[1]),
            session=self._session,
            ack=frame_ack,
        )
        self._fresh.set()

    def _acknowledge(self, session: str | None, frame_ack: object) -> None:
        """Let Chrome send the next frame."""
        if session is None or frame_ack is None:
            return
        self._cdp.send_nowait(
            "Page.screencastFrameAck", {"sessionId": frame_ack}, session=session
        )

    def _done_with(self, frame: Frame) -> None:
        self._acknowledge(frame.session, frame.ack)
        frame.ack = None

    async def _pump_frames(self) -> None:
        while True:
            await self._wanted.wait()
            await self._fresh.wait()
            self._wanted.clear()
            self._fresh.clear()
            frame = self._frame
            if frame is None:
                continue
            size = (frame.width, frame.height)
            resized = size != self._sent_size
            if resized and not self._desktop_size:
                # A viewer that cannot be told the size changed cannot be
                # shown a frame of another size either.
                self._done_with(frame)
                continue
            self._sent_size = size
            await self._send(
                tight_jpeg_update(
                    frame.jpeg, frame.width, frame.height, resized=resized
                )
            )
            self._shown = frame
            self._done_with(frame)

    async def _follow_loop(self) -> None:
        while True:
            await asyncio.sleep(_FOLLOW_EVERY_SECONDS)
            await self._follow()

    async def _follow(self) -> None:
        """Screencast the page the agent is looking at, moving when it moves."""
        try:
            front = await front_page(self._cdp, self._port, current=self._target)
        except CdpError:
            return
        if front is None or front.page["id"] == self._target:
            # Kept while hidden too: behind a render's tab for a moment, and
            # pulled forward it lands over the page the agent moved to.
            return
        await self._stop_screencast()
        # The old page's picture is not this one's: no input lands until the
        # viewer has been sent a frame of the page it would land on.
        self._frame = self._shown = None
        target = front.page["id"]
        try:
            attached = await self._cdp.call(
                "Target.attachToTarget", {"targetId": target, "flatten": True}
            )
            session = str(attached.get("sessionId") or "")
            self._session, self._target = session, target
            if not front.shown:  # a hidden page sends no frames
                await self._cdp.call("Page.bringToFront", session=session)
            await self._cdp.call(
                "Page.startScreencast",
                {"format": "jpeg", "quality": _SCREENCAST_QUALITY, "everyNthFrame": 1},
                session=session,
            )
        except CdpError:
            logger.warning(
                "workspace.host_browser.screencast_failed.degraded", target=target
            )
            self._session = self._target = None

    async def _stop_screencast(self) -> None:
        session = self._session
        self._session = self._target = None
        if not session:
            return
        with suppress(CdpError):
            await self._cdp.call("Page.stopScreencast", session=session, timeout=3.0)
        with suppress(CdpError):
            await self._cdp.call(
                "Target.detachFromTarget", {"sessionId": session}, timeout=3.0
            )

    # -- the protocol -------------------------------------------------------

    async def _handshake(self, width: int, height: int) -> None:
        await self._send(_PROTOCOL_VERSION)
        await self._reader.exactly(12)
        await self._send(bytes([1, _SECURITY_NONE]))
        await self._reader.exactly(1)
        await self._send(struct.pack(">I", 0))
        await self._reader.exactly(1)  # ClientInit's shared flag.
        await self._send(server_init(width, height, "Lemma browser"))

    async def _read_messages(self) -> None:
        while True:
            kind = (await self._reader.exactly(1))[0]
            if kind == _SET_ENCODINGS:
                header = await self._reader.exactly(3)
                count = struct.unpack(">xH", header)[0]
                raw = await self._reader.exactly(4 * count)
                encodings = struct.unpack(f">{count}i", raw)
                self._tight = _TIGHT in encodings
                self._desktop_size = _DESKTOP_SIZE in encodings
                if EXTENDED_CLIPBOARD in encodings and not self._extended_clipboard:
                    self._extended_clipboard = True
                    await self._send(clipboard_caps())
            elif kind == _CLIENT_CUT_TEXT:
                length = struct.unpack(">xxxi", await self._reader.exactly(7))[0]
                if abs(length) > MAX_CUT_TEXT:
                    raise ViewerGone
                body = await self._reader.exactly(abs(length))
                if self._mode != CONTROL:
                    continue
                if length >= 0:
                    self._cut_text = body.decode("latin-1")
                else:
                    await self._extended_cut_text(body)
            elif kind in _FIXED_LENGTHS:
                body = await self._reader.exactly(_FIXED_LENGTHS[kind] - 1)
                await self._handle(kind, body)
            else:
                # Not a message this server knows the length of, so nothing
                # after it can be read correctly either.
                raise ViewerGone

    async def _extended_cut_text(self, body: bytes) -> None:
        """Extended Clipboard: caps (ignored), a paste announced, or the text."""
        if len(body) < 4:
            return
        flags = struct.unpack(">I", body[:4])[0]
        if not flags & CLIP_TEXT:
            return
        if flags & CLIP_NOTIFY:
            self._clipboard_asked = True
            await self._send(extended_cut_text(CLIP_REQUEST | CLIP_TEXT))
        elif flags & CLIP_PROVIDE:
            text = read_provided_text(body[4:])
            self._clipboard_asked = False
            if text is not None:
                self._cut_text = text
            waiting, self._paste_waiting = self._paste_waiting, None
            if waiting is not None and waiting == self._session:
                self._insert_cut_text()

    def _insert_cut_text(self) -> None:
        if self._cut_text and self._session is not None:
            self._cdp.send_nowait(
                "Input.insertText", {"text": self._cut_text}, session=self._session
            )

    async def _handle(self, kind: int, body: bytes) -> None:
        if kind == _UPDATE_REQUEST:
            if not self._tight:
                # Every frame is a JPEG; a viewer that will not take Tight
                # gets nothing rather than a picture it cannot decode.
                return
            self._wanted.set()
            if not body[0]:
                # A full update: send the newest frame again.
                if self._frame is not None:
                    self._fresh.set()
            return
        if not self._steerable():
            if kind == _KEY_EVENT:  # not sent, but a released Shift must not stick
                self._track(*struct.unpack(">BxxI", body))
            return
        if kind == _POINTER_EVENT:
            mask, x, y = struct.unpack(">BHH", body)
            self._pointer(mask, x, y)
        elif kind == _KEY_EVENT:
            down, keysym = struct.unpack(">BxxI", body)
            await self._key(keysym, down=bool(down))

    def _steerable(self) -> bool:
        """Input goes only from a controller looking at that very page's frame."""
        shown = self._shown
        return (
            self._mode == CONTROL
            and self._session is not None
            and shown is not None
            and shown.session == self._session
        )

    def _css(self, x: int, y: int) -> tuple[float, float]:
        frame = self._shown or self._frame
        if frame is None or not frame.width or not frame.height:
            return float(x), float(y)
        return x * frame.css_width / frame.width, y * frame.css_height / frame.height

    def _pointer(self, mask: int, x: int, y: int) -> None:
        css_x, css_y = self._css(x, y)
        held = 0
        for rfb_bit, _name, cdp_bit in _BUTTONS:
            if mask & rfb_bit:
                held |= cdp_bit
        base = {"x": css_x, "y": css_y, "modifiers": self._modifiers}
        for wheel_bit, (dx, dy) in _WHEEL.items():
            if mask & wheel_bit and not self._buttons & wheel_bit:
                self._dispatch_mouse(
                    {"type": "mouseWheel", "deltaX": dx, "deltaY": dy, **base}
                )
        changed = False
        for rfb_bit, name, _cdp_bit in _BUTTONS:
            was, now = bool(self._buttons & rfb_bit), bool(mask & rfb_bit)
            if was == now:
                continue
            changed = True
            kind = "mousePressed" if now else "mouseReleased"
            clicks = self._click_count(rfb_bit, x, y) if now else self._release_clicks
            self._dispatch_mouse(
                {
                    "type": kind,
                    "button": name,
                    "buttons": held,
                    "clickCount": clicks,
                    **base,
                }
            )
        if not changed:
            self._dispatch_mouse({"type": "mouseMoved", "buttons": held, **base})
        self._buttons = mask

    def _click_count(self, bit: int, x: int, y: int) -> int:
        now = time.monotonic()
        last = self._last_click
        count = 1
        if (
            last is not None
            and last[1] == bit
            and now - last[0] < _DOUBLE_CLICK_SECONDS
            and abs(last[2] - x) < 5
            and abs(last[3] - y) < 5
        ):
            count = 2
        self._last_click = (now, bit, x, y) if count == 1 else None
        self._release_clicks = count
        return count

    def _dispatch_mouse(self, params: dict[str, object]) -> None:
        self._cdp.send_nowait("Input.dispatchMouseEvent", params, session=self._session)

    async def _key(self, keysym: int, *, down: bool) -> None:
        key = self._track(down, keysym)
        if key is None:
            return
        if down and self._is_paste(key):
            if self._clipboard_asked:
                # The text is on its way; type it when it lands, on this page.
                self._paste_waiting = self._session
            else:
                self._insert_cut_text()
            return
        if down and keys.editing_command(key, self._modifiers) == "copy":
            await self._copy_selection()
        for event in keys.key_events(key, down=down, modifiers=self._modifiers):
            self._cdp.send_nowait(
                "Input.dispatchKeyEvent", event, session=self._session
            )

    def _track(self, down: int, keysym: int) -> keys.Key | None:
        key = keys.key_for(keysym)
        if key is not None and key.modifier:
            held = self._modifiers | key.modifier
            self._modifiers = held if down else held & ~key.modifier
        return key

    def _is_paste(self, key: keys.Key) -> bool:
        return keys.editing_command(key, self._modifiers) == "paste"

    async def _copy_selection(self) -> None:
        """Hand the page's selection to the viewer, as its clipboard."""
        try:
            result = await self._cdp.call(
                "Runtime.evaluate",
                {"expression": "String(getSelection())", "returnByValue": True},
                session=self._session,
                timeout=3.0,
            )
        except CdpError:
            return
        text = str((result.get("result") or {}).get("value") or "")
        if text:
            await self._send(
                provided_text(text)
                if self._extended_clipboard
                else server_cut_text(text)
            )


__all__ = [
    "CONTROL",
    "VIEW",
    "RfbBridge",
    "ViewerGone",
    "compact_length",
    "jpeg_size",
    "server_init",
    "tight_jpeg_update",
]
