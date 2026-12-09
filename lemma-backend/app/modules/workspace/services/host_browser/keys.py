"""X11 keysyms, as a VNC viewer sends them, as CDP key events.

A VNC viewer names keys by keysym -- the X11 vocabulary RFB inherited -- and
CDP's `Input.dispatchKeyEvent` wants the DOM's `key`, `code` and Windows
virtual-key code. This is the translation, for the keys a person signing in
or reading a page reaches for: printable characters, editing and navigation
keys, function keys and modifiers. Anything else is dropped rather than
guessed at.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.modules.workspace.services.host_browser.keysyms import LEGACY_KEYSYMS

#: CDP's `modifiers` bits.
ALT = 1
CONTROL = 2
META = 4
SHIFT = 8


@dataclass(frozen=True)
class Key:
    key: str
    code: str
    vk: int
    #: The character a key press types, if it types one.
    text: str = ""
    #: Which CDP modifier bit this key is, if it is a modifier.
    modifier: int = 0


_SPECIAL: dict[int, Key] = {
    0xFF08: Key("Backspace", "Backspace", 8),
    0xFF09: Key("Tab", "Tab", 9, "\t"),
    0xFF0D: Key("Enter", "Enter", 13, "\r"),
    0xFF8D: Key("Enter", "NumpadEnter", 13, "\r"),
    0xFF1B: Key("Escape", "Escape", 27),
    0xFFFF: Key("Delete", "Delete", 46),
    0xFF50: Key("Home", "Home", 36),
    0xFF51: Key("ArrowLeft", "ArrowLeft", 37),
    0xFF52: Key("ArrowUp", "ArrowUp", 38),
    0xFF53: Key("ArrowRight", "ArrowRight", 39),
    0xFF54: Key("ArrowDown", "ArrowDown", 40),
    0xFF55: Key("PageUp", "PageUp", 33),
    0xFF56: Key("PageDown", "PageDown", 34),
    0xFF57: Key("End", "End", 35),
    0xFF63: Key("Insert", "Insert", 45),
    0xFFE1: Key("Shift", "ShiftLeft", 16, modifier=SHIFT),
    0xFFE2: Key("Shift", "ShiftRight", 16, modifier=SHIFT),
    0xFFE3: Key("Control", "ControlLeft", 17, modifier=CONTROL),
    0xFFE4: Key("Control", "ControlRight", 17, modifier=CONTROL),
    0xFFE7: Key("Meta", "MetaLeft", 91, modifier=META),
    0xFFE8: Key("Meta", "MetaRight", 92, modifier=META),
    0xFFEB: Key("Meta", "MetaLeft", 91, modifier=META),
    0xFFEC: Key("Meta", "MetaRight", 92, modifier=META),
    0xFFE9: Key("Alt", "AltLeft", 18, modifier=ALT),
    0xFFEA: Key("Alt", "AltRight", 18, modifier=ALT),
    0xFE03: Key("AltGraph", "AltRight", 225),
}
for _index in range(12):
    _SPECIAL[0xFFBE + _index] = Key(f"F{_index + 1}", f"F{_index + 1}", 112 + _index)

#: US-layout codes for the printable ASCII keys, so a page that reads
#: `event.code` (games, editors) sees the key it expects.
_PUNCTUATION_CODES = {
    " ": ("Space", 32),
    "-": ("Minus", 189),
    "_": ("Minus", 189),
    "=": ("Equal", 187),
    "+": ("Equal", 187),
    "[": ("BracketLeft", 219),
    "{": ("BracketLeft", 219),
    "]": ("BracketRight", 221),
    "}": ("BracketRight", 221),
    "\\": ("Backslash", 220),
    "|": ("Backslash", 220),
    ";": ("Semicolon", 186),
    ":": ("Semicolon", 186),
    "'": ("Quote", 222),
    '"': ("Quote", 222),
    ",": ("Comma", 188),
    "<": ("Comma", 188),
    ".": ("Period", 190),
    ">": ("Period", 190),
    "/": ("Slash", 191),
    "?": ("Slash", 191),
    "`": ("Backquote", 192),
    "~": ("Backquote", 192),
}
_SHIFTED_DIGITS = ")!@#$%^&*("


def _character(keysym: int) -> str | None:
    """The character a keysym types: Latin-1 directly, Unicode by offset, and
    the legacy keysyms a viewer still sends for Cyrillic, Greek and the rest
    by table."""
    if 0x20 <= keysym <= 0x7E or 0xA0 <= keysym <= 0xFF:
        return chr(keysym)
    if 0x01000000 <= keysym <= 0x0110FFFF:
        return chr(keysym - 0x01000000)
    legacy = LEGACY_KEYSYMS.get(keysym)
    return chr(legacy) if legacy is not None else None


def _printable(character: str) -> Key:
    lower = character.lower()
    if "a" <= lower <= "z" and len(lower) == 1:
        return Key(character, f"Key{lower.upper()}", ord(lower.upper()), character)
    if character.isdigit() and character.isascii():
        return Key(character, f"Digit{character}", ord(character), character)
    if character in _SHIFTED_DIGITS:
        digit = str(_SHIFTED_DIGITS.index(character))
        return Key(character, f"Digit{digit}", ord(digit), character)
    if character in _PUNCTUATION_CODES:
        code, vk = _PUNCTUATION_CODES[character]
        return Key(character, code, vk, character)
    return Key(character, "", 0, character)


def key_for(keysym: int) -> Key | None:
    """The key a keysym names, or `None` for one this does not translate."""
    special = _SPECIAL.get(keysym)
    if special is not None:
        return special
    character = _character(keysym)
    return _printable(character) if character is not None else None


#: Editing shortcuts a page only honours when the event says which editing
#: command it is: CDP-dispatched keys do not reach the macOS menu that would
#: otherwise turn Cmd+A into "select all".
_COMMANDS = {
    "a": "selectAll",
    "c": "copy",
    "x": "cut",
    "v": "paste",
    "z": "undo",
}


def editing_command(key: Key, modifiers: int) -> str | None:
    """The editing command a shortcut stands for, with Cmd or Ctrl held."""
    if not modifiers & (META | CONTROL) or modifiers & ALT:
        return None
    lower = key.key.lower()
    if lower == "z" and modifiers & SHIFT:
        return "redo"
    return _COMMANDS.get(lower)


def key_events(key: Key, *, down: bool, modifiers: int) -> list[dict[str, object]]:
    """The `Input.dispatchKeyEvent` parameters one key press or release is."""
    base: dict[str, object] = {
        "key": key.key,
        "code": key.code,
        "windowsVirtualKeyCode": key.vk,
        "nativeVirtualKeyCode": key.vk,
        "modifiers": modifiers,
    }
    if not down:
        return [{"type": "keyUp", **base}]
    typing = key.text and not modifiers & (META | CONTROL)
    if typing:
        return [
            {"type": "keyDown", "text": key.text, "unmodifiedText": key.text, **base}
        ]
    command = editing_command(key, modifiers)
    event: dict[str, object] = {"type": "rawKeyDown", **base}
    if command is not None:
        event["commands"] = [command]
    return [event]


__all__ = [
    "ALT",
    "CONTROL",
    "META",
    "SHIFT",
    "Key",
    "editing_command",
    "key_events",
    "key_for",
]
