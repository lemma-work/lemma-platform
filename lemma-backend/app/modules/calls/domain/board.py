"""What the team is doing, as the voice is told it.

The voice cannot ask anybody anything; it answers from what it was told. A
person on a call asks "is it done?" and "what did it find?" far more often than
they ask for new work, and each of those sent to the team cost a model step of
silence for an answer the call already had. So the call keeps one list of the
tasks its team was given -- what each is, whether it is working, the start of
what it reported -- and the voice is told the list whenever it changes. The
routing reads it too, so a question it answers stays with the voice.

Pure: the session feeds it what the streams say and asks for the note.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from app.modules.calls.domain.voice_brief import TEAM_NOTE

#: Tasks the note names, newest kept: a voice reading a long list reads it badly.
MAX_LISTED = 6
_LABEL_CHARS = 90
_REPORT_CHARS = 280


class TaskState(StrEnum):
    WORKING = "working"
    DONE = "done"
    FAILED = "failed"


class TaskUpdateLike(Protocol):
    """What a task update carries (``services.signals.TaskUpdate``)."""

    @property
    def conversation_id(self) -> UUID: ...
    @property
    def state(self) -> TaskState: ...
    @property
    def label(self) -> str | None: ...
    @property
    def report(self) -> str | None: ...


@dataclass(frozen=True, slots=True)
class TaskView:
    """A task as a coordinator reads it."""

    conversation_id: UUID
    label: str
    state: TaskState
    report: str


@dataclass(slots=True)
class BoardTask:
    label: str
    state: TaskState = TaskState.WORKING
    report: str = ""


def label_of(brief: str) -> str:
    """A task's name as the person hears it: its brief's first line, cut."""
    line = next((each.strip() for each in brief.splitlines() if each.strip()), "")
    line = line.removeprefix("[caller]").strip()
    if len(line) > _LABEL_CHARS:
        line = line[: _LABEL_CHARS - 1].rstrip() + "…"
    return line or "a task"


class Board:
    def __init__(self) -> None:
        self._tasks: dict[UUID, BoardTask] = {}

    def __contains__(self, conversation_id: UUID) -> bool:
        return conversation_id in self._tasks

    def views(self) -> list[TaskView]:
        """Each task, oldest first."""
        return [
            TaskView(key, task.label, task.state, task.report)
            for key, task in self._tasks.items()
        ]

    def get(self, conversation_id: UUID) -> BoardTask | None:
        return self._tasks.get(conversation_id)

    def update(
        self,
        conversation_id: UUID,
        *,
        state: TaskState,
        label: str | None = None,
        report: str | None = None,
    ) -> bool:
        """Record what a task is doing; True when the note changed."""
        before = self.note()
        task = self._tasks.get(conversation_id)
        if task is None:
            task = self._tasks[conversation_id] = BoardTask(label=label or "a task")
        elif label:
            task.label = label
        task.state = state
        if state is TaskState.WORKING:
            # A new run: what it reported before is not what it is doing now.
            task.report = ""
        elif report is not None:
            task.report = " ".join(report.split())[:_REPORT_CHARS]
        return self.note() != before

    def apply(self, updates: Sequence[TaskUpdateLike]) -> bool:
        """Several updates at once; True when the note changed."""
        before = self.note()
        for each in updates:
            self.update(
                each.conversation_id,
                state=each.state,
                label=each.label,
                report=each.report,
            )
        return self.note() != before

    def idle(self) -> bool:
        """Nothing in the call is running: a task still shown as working had
        its end lost on the way, so it is shown as done. True if changed."""
        changed = False
        for task in self._tasks.values():
            if task.state is TaskState.WORKING:
                task.state = TaskState.DONE
                changed = True
        return changed

    def note(self) -> str:
        """The list as the voice is told it; empty while there are no tasks."""
        if not self._tasks:
            return ""
        listed = list(self._tasks.values())[-MAX_LISTED:]
        lines = [_line(task) for task in listed]
        earlier = len(self._tasks) - len(listed)
        if earlier:
            lines.append(f"- and {earlier} earlier task(s), not listed")
        return (
            f"{TEAM_NOTE} Your team's tasks on this call, oldest first. Answer "
            "questions about them from this list; anything it does not say, "
            "the team is asked:\n" + "\n".join(lines)
        )


def _line(task: BoardTask) -> str:
    match task.state:
        case TaskState.WORKING:
            return f'- "{task.label}": still working'
        case TaskState.FAILED:
            reason = f": {task.report}" if task.report else ""
            return f'- "{task.label}": failed{reason}'
        case TaskState.DONE:
            found = f": {task.report}" if task.report else ""
            return f'- "{task.label}": done{found}'
