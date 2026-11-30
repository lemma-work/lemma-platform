from __future__ import annotations

import os
import sys

import pytest
from rich.cells import cell_len

from lemma_cli.cli_core import select as sel

ITEMS = [
    {"id": "1", "name": "Alpha", "slug": "alpha-team"},
    {"id": "2", "name": "Beta", "slug": "beta"},
    {"id": "3", "name": "Gamma Ray", "slug": "gamma"},
]


def test_filter_items_empty_text_keeps_everything():
    assert sel.filter_items(ITEMS, "") == ITEMS


def test_filter_items_ignores_case():
    assert sel.filter_items(ITEMS, "ALPHA") == [ITEMS[0]]


def test_filter_items_matches_slug_shown_in_label():
    assert sel.filter_items(ITEMS, "-team") == [ITEMS[0]]


def test_filter_items_matches_inside_the_name():
    assert sel.filter_items(ITEMS, "ray") == [ITEMS[2]]


def test_filter_items_no_match_is_empty():
    assert sel.filter_items(ITEMS, "zzz") == []


def test_filter_items_finds_a_conversation_by_its_title():
    conversations = [
        {"id": "5f0a-1", "title": "Q3 revenue review"},
        {"id": "5f0a-2", "title": "Onboarding notes"},
        {"id": "5f0a-3", "title": None},
    ]
    assert sel.filter_items(conversations, "revenue") == [conversations[0]]
    assert sel.filter_items(conversations, "5f0a-3") == [conversations[2]]


def test_item_label_prefers_name_then_title():
    assert sel.item_label({"id": "1", "name": "N", "title": "T"}) == "N (1)"
    assert sel.item_label({"id": "1", "title": "T"}) == "T (1)"


def test_filter_items_does_not_change_the_input():
    sel.filter_items(ITEMS, "beta")
    assert len(ITEMS) == 3


@pytest.mark.parametrize(
    ("count", "selected", "height", "expected"),
    [
        (5, 0, 10, (0, 5)),  # everything fits
        (100, 0, 10, (0, 10)),  # top of the list
        (100, 50, 10, (45, 55)),  # selection stays in the middle
        (100, 99, 10, (90, 100)),  # bottom of the list
        (100, 3, 10, (0, 10)),  # near the top, no window before the start
    ],
)
def test_visible_window(count, selected, height, expected):
    assert sel._visible_window(count, selected, height) == expected


def _frame(
    items, *, selected=0, filter_text="", terminal_lines=24, terminal_columns=80
):
    return sel._selector_text(
        items,
        label="pod",
        selected=selected,
        filter_text=filter_text,
        terminal_lines=terminal_lines,
        terminal_columns=terminal_columns,
    )


def _cells(line):
    """A frame line's width on screen, without the highlight's escape codes."""
    return cell_len(line.replace("\033[7m", "").replace("\033[0m", ""))


MANY = [{"id": str(n), "name": f"pod-{n:03d}"} for n in range(100)]


def test_long_list_keeps_header_and_filter_on_screen():
    frame = _frame(MANY[:30], filter_text="pod", terminal_lines=10)
    lines = frame.splitlines()
    assert lines[0].startswith("Select pod")
    assert lines[1] == "Filter: pod"
    assert len(lines) + 1 <= 10  # the cursor rests on one more line


def test_long_list_draws_the_selected_row():
    frame = _frame(MANY, selected=60, terminal_lines=10)
    assert "pod-060" in frame
    assert "pod-000" not in frame


def test_short_list_draws_every_row():
    frame = _frame(ITEMS, terminal_lines=24)
    assert all(name in frame for name in ("Alpha", "Beta", "Gamma Ray"))


TITLED = [
    {
        "id": f"5f0a1c1e-1111-4aaa-9bbb-{n:012d}",
        "title": f"Quarterly revenue review {n}",
    }
    for n in range(32)
]


def test_narrow_terminal_cuts_rows_so_header_and_filter_stay_on_screen():
    frame = _frame(
        TITLED, selected=5, filter_text="rev", terminal_lines=12, terminal_columns=40
    )
    lines = frame.splitlines()
    assert all(_cells(line) < 40 for line in lines)  # so no line wraps
    assert lines[0].startswith("Select pod")
    assert lines[1] == "Filter: rev"
    assert len(lines) + 1 <= 12
    assert lines[0].endswith("…")


def test_narrow_terminal_keeps_the_highlight_on_the_cut_row():
    lines = _frame(TITLED, selected=0, terminal_columns=40).splitlines()
    assert lines[1].startswith("\033[7m> Quarterly revenue review 0")
    assert lines[1].endswith("…\033[0m")


def test_wide_characters_are_measured_in_cells():
    items = [{"id": "1", "name": "数据分析团队的季度回顾会议记录"}]
    lines = _frame(items, terminal_columns=20).splitlines()
    assert all(_cells(line) < 20 for line in lines)


def test_rows_that_fit_are_not_cut():
    frame = _frame(ITEMS, terminal_columns=80)
    assert "…" not in frame
    assert "  Gamma Ray (gamma)\n" in frame


def test_tiny_terminal_still_draws_one_row():
    assert "pod-000" in _frame(MANY, terminal_lines=1)


def test_no_matches_line_is_drawn():
    assert "No matches" in _frame([], filter_text="zzz")


def test_initial_index_uses_current_id():
    assert sel._initial_index(ITEMS, "2") == 1
    assert sel._initial_index(ITEMS, "missing") == 0
    assert sel._initial_index(ITEMS, None) == 0


def test_typing_adds_to_filter_and_resets_selection():
    state = sel._MenuState(selected=2)
    state, done = sel._apply_key("b", state, 3)
    assert (state.filter_text, state.selected, done) == ("b", 0, None)


def test_q_is_a_letter_not_cancel():
    state, done = sel._apply_key("q", sel._MenuState(), 3)
    assert (state.filter_text, done) == ("q", None)


def test_non_ascii_letter_is_typed():
    state, _ = sel._apply_key("é", sel._MenuState(), 3)
    assert state.filter_text == "é"


@pytest.mark.parametrize("key", ["\x7f", "\x08"])
def test_backspace_removes_last_letter(key):
    state, done = sel._apply_key(key, sel._MenuState("be"), 1)
    assert (state.filter_text, done) == ("b", None)


def test_backspace_on_empty_filter_does_nothing():
    before = sel._MenuState(selected=2)
    state, done = sel._apply_key("\x7f", before, 3)
    assert (state, done) == (before, None)  # the highlight stays on row 2


@pytest.mark.parametrize(
    ("key", "selected", "expected"),
    [("\x1b[B", 0, 1), ("\x1b[B", 2, 0), ("\x1b[A", 0, 2), ("\x1b[A", 2, 1)],
)
def test_arrows_move_and_wrap(key, selected, expected):
    state, done = sel._apply_key(key, sel._MenuState(selected=selected), 3)
    assert (state.selected, done) == (expected, None)


@pytest.mark.parametrize("key", ["\x1b[A", "\x1b[B"])
def test_arrows_do_nothing_without_matches(key):
    state, done = sel._apply_key(key, sel._MenuState("zzz"), 0)
    assert (state.selected, done) == (0, None)


def test_enter_picks_when_something_is_visible():
    assert sel._apply_key("\r", sel._MenuState(selected=1), 2)[1] == "pick"
    assert sel._apply_key("\n", sel._MenuState(selected=1), 2)[1] == "pick"


def test_enter_does_nothing_without_matches():
    assert sel._apply_key("\r", sel._MenuState("zzz"), 0)[1] is None


@pytest.mark.parametrize("key", ["\x1b", "\x03", "\x04"])
def test_cancel_keys(key):
    assert sel._apply_key(key, sel._MenuState("be"), 1)[1] == "cancel"


@pytest.mark.parametrize(("key", "expected"), [("\x1bOA", 2), ("\x1bOB", 1)])
def test_application_mode_arrows_move(key, expected):
    state, done = sel._apply_key(key, sel._MenuState(selected=0), 3)
    assert (state.selected, done) == (expected, None)


def test_unknown_escape_sequence_is_ignored():
    state, done = sel._apply_key("\x1b[C", sel._MenuState("b"), 1)
    assert (state.filter_text, done) == ("b", None)


def _pipe_with(data: bytes) -> int:
    r, w = os.pipe()
    os.write(w, data)
    os.close(w)
    return r


needs_posix = pytest.mark.skipif(
    sys.platform == "win32", reason="select() on a pipe is POSIX-only"
)


@needs_posix
def test_read_key_arrow_sequence():
    r = _pipe_with(b"\x1b[A")
    try:
        assert sel._read_key(sel._KeyReader(r)) == "\x1b[A"
    finally:
        os.close(r)


@needs_posix
def test_read_key_lone_escape_does_not_block():
    r, w = os.pipe()  # writer stays open: a blocking read(2) would hang here
    try:
        os.write(w, b"\x1b")
        assert sel._read_key(sel._KeyReader(r)) == "\x1b"
    finally:
        os.close(r)
        os.close(w)


@needs_posix
def test_read_key_reads_a_whole_utf8_character():
    r = _pipe_with("é".encode())
    try:
        assert sel._read_key(sel._KeyReader(r)) == "é"
    finally:
        os.close(r)


@needs_posix
@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"\x1b[A", "\x1b[A"),
        (b"\x1b[3~", "\x1b[3~"),  # Delete is one key, tail included
        (b"\x1b[1;5C", "\x1b[1;5C"),  # Ctrl+Right
        (b"\x1bOA", "\x1bOA"),
    ],
)
def test_read_key_returns_the_whole_escape_sequence(data, expected):
    r = _pipe_with(data)
    try:
        assert sel._read_key(sel._KeyReader(r)) == expected
    finally:
        os.close(r)


@needs_posix
def test_escape_sequence_tail_never_reaches_the_filter():
    r = _pipe_with(b"\x1b[3~x")
    try:
        assert sel._read_key(sel._KeyReader(r)) == "\x1b[3~"
        assert sel._read_key(sel._KeyReader(r)) == "x"
    finally:
        os.close(r)


class _ScriptedReader:
    """Hands over the given bytes one at a time, then reports silence."""

    def __init__(self, *chunks: bytes) -> None:
        self._chunks = list(chunks)
        self.pushed_back: list[bytes] = []

    def read_within_wait(self) -> bytes | None:
        return self._chunks.pop(0) if self._chunks else None

    def push_back(self, byte: bytes) -> None:
        self.pushed_back.append(byte)


def test_read_utf8_gathers_bytes_delivered_one_at_a_time():
    keys = _ScriptedReader(b"\x82", b"\xac")  # the rest of a euro sign
    assert sel._read_utf8(keys, b"\xe2").decode() == "€"


def test_read_utf8_stops_when_nothing_more_arrives():
    assert sel._read_utf8(_ScriptedReader(), b"\xe2") == b"\xe2"


def test_read_utf8_pushes_back_a_byte_that_is_not_a_continuation():
    keys = _ScriptedReader(b"a", b"b")
    assert sel._read_utf8(keys, b"\xe2") == b"\xe2"
    assert keys.pushed_back == [b"a"]  # "b" was never read


def _all_keys(data: bytes) -> list[str]:
    """Every key read from ``data``, leaving out the empty one a stray byte gives."""
    r = _pipe_with(data)
    try:
        keys = sel._KeyReader(r)
        found = []
        while (key := sel._read_key(keys)) != "\x04":
            found.append(key)
        return [key for key in found if key]
    finally:
        os.close(r)


@needs_posix
@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"\xe2ab", ["a", "b"]),  # stray lead byte, then plain keys
        (b"\xe2\x1b[B", ["\x1b[B"]),  # the arrow still moves down
        (b"\xe2\xc3\xa9", ["é"]),  # the next character stays whole
    ],
)
def test_stray_lead_byte_does_not_swallow_the_next_key(data, expected):
    assert _all_keys(data) == expected


@needs_posix
def test_stray_lead_byte_alone_does_not_block():
    r, w = os.pipe()  # writer stays open: waiting for more would hang here
    try:
        os.write(w, b"\xe2")
        assert sel._read_key(sel._KeyReader(r)) == ""
    finally:
        os.close(r)
        os.close(w)


@needs_posix
def test_read_key_treats_end_of_input_as_ctrl_d():
    r, w = os.pipe()
    os.close(w)
    try:
        assert sel._read_key(sel._KeyReader(r)) == "\x04"
    finally:
        os.close(r)
