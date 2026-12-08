"""The board of tasks the voice answers status questions from."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.modules.calls.domain.board import MAX_LISTED, Board, TaskState, label_of

pytestmark = pytest.mark.unit


def test_a_task_is_named_by_the_first_line_of_its_brief() -> None:
    assert label_of("Find flights to Goa\nfor twelve people, under 8k") == (
        "Find flights to Goa"
    )
    assert label_of("[caller] what's the weather in Pune") == (
        "what's the weather in Pune"
    )
    assert label_of("   \n") == "a task"
    assert label_of("x" * 500).endswith("…") and len(label_of("x" * 500)) == 90


def test_the_note_says_what_each_task_is_doing_and_found() -> None:
    board, flights, venues = Board(), uuid4(), uuid4()
    assert board.note() == ""
    assert board.update(flights, state=TaskState.WORKING, label="Find flights")
    assert board.update(venues, state=TaskState.WORKING, label="Shortlist venues")
    assert board.update(
        flights, state=TaskState.DONE, report="Indigo at 6:10,\n  4.2k each."
    )
    note = board.note()
    assert note.startswith("[team]")
    assert '"Find flights": done: Indigo at 6:10, 4.2k each.' in note
    assert '"Shortlist venues": still working' in note
    # Told the same thing again, the note has not changed: nothing to resend.
    assert not board.update(
        flights, state=TaskState.DONE, report="Indigo at 6:10, 4.2k each."
    )


def test_a_task_working_again_forgets_what_it_reported_before() -> None:
    board, task = Board(), uuid4()
    board.update(task, state=TaskState.WORKING, label="Find flights")
    board.update(task, state=TaskState.DONE, report="Indigo, 4.2k")
    board.update(task, state=TaskState.WORKING)
    assert '"Find flights": still working' in board.note()
    assert "Indigo" not in board.note()


def test_a_failed_task_says_why() -> None:
    board, task = Board(), uuid4()
    board.update(task, state=TaskState.WORKING, label="Book the hall")
    board.update(task, state=TaskState.FAILED, report="the venue's site is down")
    assert '"Book the hall": failed: the venue\'s site is down' in board.note()


def test_nothing_running_means_no_task_is_still_working() -> None:
    # A lost end frame left a task "working" for the rest of the call, and the
    # voice said so.
    board, task = Board(), uuid4()
    board.update(task, state=TaskState.WORKING, label="Find flights")
    assert board.idle()
    assert '"Find flights": done' in board.note()
    assert not board.idle()


def test_a_long_call_lists_only_its_newest_tasks() -> None:
    board = Board()
    for index in range(MAX_LISTED + 3):
        board.update(uuid4(), state=TaskState.DONE, label=f"task {index}")
    note = board.note()
    assert '"task 0"' not in note and f'"task {MAX_LISTED + 2}"' in note
    assert "and 3 earlier task(s)" in note
    assert len(board.views()) == MAX_LISTED + 3
