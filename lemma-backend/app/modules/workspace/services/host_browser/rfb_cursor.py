"""The pointer the live view draws over the Mac's browser.

A VNC viewer (noVNC) hides the person's own pointer over the picture and draws
the shape the server sends in a Cursor pseudo-encoding rectangle. The VM's X
server sends the page's real cursor; headless Chrome has none to report, so
without this the pointer simply vanished over the pane and clicks landed blind.
A plain arrow is sent once, when the viewer says it can draw one.
"""

from __future__ import annotations

import struct

#: RFB's Cursor pseudo-encoding.
CURSOR = -239

# A standard arrow: `#` black, `o` white, `.` transparent. The tip is the
# hotspot, at (0, 0).
_ARROW = (
    "#...........",
    "##..........",
    "#o#.........",
    "#oo#........",
    "#ooo#.......",
    "#oooo#......",
    "#ooooo#.....",
    "#oooooo#....",
    "#ooooooo#...",
    "#oooooooo#..",
    "#ooooooooo#.",
    "#oooooo#####",
    "#ooo#oo#....",
    "#oo#.#oo#...",
    "#o#..#oo#...",
    "##....#oo#..",
    "#.....#oo#..",
    "......#oo#..",
    ".......##...",
)

# Pixels in the format the server announces (32 bpp, little-endian, red at
# bit 16): blue, green, red, padding.
_PIXEL = {"#": b"\x00\x00\x00\x00", "o": b"\xff\xff\xff\x00", ".": b"\x00\x00\x00\x00"}


def arrow_cursor_update() -> bytes:
    """One FramebufferUpdate carrying the arrow as a Cursor rectangle."""
    width, height = len(_ARROW[0]), len(_ARROW)
    pixels = b"".join(_PIXEL[cell] for row in _ARROW for cell in row)
    row_bytes = (width + 7) // 8
    mask = bytearray()
    for row in _ARROW:
        bits = 0
        for x, cell in enumerate(row):
            if cell != ".":
                bits |= 1 << (row_bytes * 8 - 1 - x)
        mask += bits.to_bytes(row_bytes, "big")
    rect = struct.pack(">HHHHi", 0, 0, width, height, CURSOR) + pixels + bytes(mask)
    return struct.pack(">BxH", 0, 1) + rect


__all__ = ["CURSOR", "arrow_cursor_update"]
