"""RFB cut text: plain Latin-1, and noVNC's Extended Clipboard for UTF-8.

Plain RFB cut text is Latin-1, so an emoji or a line of Cyrillic cannot cross
it. The Extended Clipboard pseudo-encoding carries UTF-8: a negative length
marks an extended message, its first four bytes are flags (formats in the low
16 bits, actions in the high 8), and a Provide is zlib over the text's size
and its NUL-ended UTF-8 bytes with CRLF line ends.
"""

from __future__ import annotations

import struct
import zlib

#: The Extended Clipboard pseudo-encoding (0xC0A1E5CE), and its flags:
#: formats in the low 16 bits, actions in the high 8.
EXTENDED_CLIPBOARD = -1063131698
CLIP_TEXT = 1
CLIP_CAPS = 1 << 24
CLIP_REQUEST = 1 << 25
CLIP_NOTIFY = 1 << 27
CLIP_PROVIDE = 1 << 28
#: Cut text longer than this is a paste nobody meant, or an attack.
MAX_CUT_TEXT = 1024 * 1024


def server_cut_text(text: str) -> bytes:
    encoded = text.encode("latin-1", errors="replace")
    return struct.pack(">BxxxI", 3, len(encoded)) + encoded


def extended_cut_text(flags: int, payload: bytes = b"") -> bytes:
    """An Extended Clipboard ServerCutText: a negative length, then flags."""
    body = struct.pack(">I", flags) + payload
    return struct.pack(">Bxxxi", 3, -len(body)) + body


def clipboard_caps() -> bytes:
    """What this server does with the clipboard: text, up to the cut limit."""
    flags = CLIP_CAPS | CLIP_REQUEST | CLIP_NOTIFY | CLIP_PROVIDE | CLIP_TEXT
    return extended_cut_text(flags, struct.pack(">I", MAX_CUT_TEXT))


def provided_text(text: str) -> bytes:
    """A Provide of ``text``: zlib over its UTF-8 size and bytes, NUL-ended,
    with CRLF line ends, as the extension specifies."""
    data = (text.replace("\r\n", "\n").replace("\n", "\r\n") + "\0").encode()
    payload = zlib.compress(struct.pack(">I", len(data)) + data)
    return extended_cut_text(CLIP_PROVIDE | CLIP_TEXT, payload)


def read_provided_text(payload: bytes) -> str | None:
    """The text in a viewer's Provide, or None if it holds none or too much."""
    inflater = zlib.decompressobj()
    data = inflater.decompress(payload, MAX_CUT_TEXT + 4)
    if len(data) < 4:
        return None
    size = struct.unpack(">I", data[:4])[0]
    if size > MAX_CUT_TEXT or len(data) < 4 + size:
        return None
    text = data[4 : 4 + size].decode("utf-8", errors="replace")
    return text.rstrip("\0").replace("\r\n", "\n")


__all__ = [
    "CLIP_CAPS",
    "CLIP_NOTIFY",
    "CLIP_PROVIDE",
    "CLIP_REQUEST",
    "CLIP_TEXT",
    "EXTENDED_CLIPBOARD",
    "MAX_CUT_TEXT",
    "clipboard_caps",
    "extended_cut_text",
    "provided_text",
    "read_provided_text",
    "server_cut_text",
]
