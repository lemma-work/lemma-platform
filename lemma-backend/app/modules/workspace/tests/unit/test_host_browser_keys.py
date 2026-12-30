"""What the pane's key presses become: Chrome's key events and commands."""

from __future__ import annotations

from app.modules.workspace.services.host_browser import keys


def test_a_printable_key_types_its_character():
    key = keys.key_for(ord("a"))
    assert key is not None
    (event,) = keys.key_events(key, down=True, modifiers=0)
    assert event["type"] == "keyDown"
    assert event["text"] == "a" and event["code"] == "KeyA"


def test_a_shortcut_names_its_editing_command_rather_than_typing():
    key = keys.key_for(ord("a"))
    (event,) = keys.key_events(key, down=True, modifiers=keys.META)
    assert event["type"] == "rawKeyDown"
    assert event["commands"] == ["selectAll"]
    assert "text" not in event
    z = keys.key_for(ord("z"))
    assert keys.editing_command(z, keys.CONTROL | keys.SHIFT) == "redo"


def test_special_keys_and_unknown_keysyms():
    enter = keys.key_for(0xFF0D)
    assert enter.key == "Enter" and enter.vk == 13
    assert keys.key_for(0xFFE1).modifier == keys.SHIFT
    assert keys.key_for(0xFFC1).key == "F4"
    assert keys.key_for(0x01000000 + ord("é")).text == "é"
    assert keys.key_for(0xFE50) is None, "a dead key is dropped, not guessed at"
