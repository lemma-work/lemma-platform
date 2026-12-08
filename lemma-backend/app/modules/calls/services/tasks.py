"""Which of the call's conversations are tasks, and what each last reported.

A task is a worker conversation the call knows the purpose of: a coordinator
delegated it (its brief is in the ``delegate`` call), or the call opened it for
a routed request (``CallAgents.watch_task``). A sub-agent's own sub-agents are
its business, not tasks of the call's: the person asked for the one, not them.

Read off the same frames ``CallAgents`` already reads; pure, so the stream
reader stays a reader.
"""

from __future__ import annotations

import contextlib
from collections.abc import Sequence
from dataclasses import replace
from uuid import UUID

from pydantic import JsonValue

from app.modules.agent.contracts.calls import VOICED_KEY, CallTask
from app.modules.calls.domain.board import TaskState, label_of
from app.modules.calls.services.signals import TaskUpdate


def voiced(data: dict[str, JsonValue]) -> str | None:
    """What a report delivered into the coordinator says to the person
    straight away (``VOICED_KEY``), or None for any other message."""
    metadata = data.get("metadata")
    if not isinstance(metadata, dict):
        return None
    text = metadata.get(VOICED_KEY)
    return text.strip() if isinstance(text, str) and text.strip() else None


def working_after(stored: bool, *, moved: bool, streams: bool) -> bool:
    """Whether anything runs, from a store read and the streams around it.

    The store is the answer unless a run started or ended while it was read
    (``moved``); then the streams' word is newer -- but only to add a run, not
    to take one away: a run going since before the call subscribed has sent
    no frame, so the streams cannot know of it. A stale "working" is corrected
    by the next recheck; a stale "nothing" would have the voice deny work."""
    return stored or (moved and streams)


def failure(frame: dict[str, JsonValue]) -> str | None:
    """Why a run ended in error, or None for a run that did not."""
    if frame.get("type") != "error":
        return None
    reason = frame.get("data")
    return str(reason) if reason else "The work failed."


def of_run(data: dict[str, JsonValue], run_id: JsonValue) -> dict[str, JsonValue]:
    """A message as its run's: one queued into a running run names that run
    only on the frame that carries it."""
    return {**data, "agent_run_id": data.get("agent_run_id") or run_id}


class TaskTracker:
    def __init__(self) -> None:
        #: Briefs of a ``delegate`` call whose return has not come back, by
        #: tool call: the return names the conversations, in task order.
        self._briefs: dict[str, list[str]] = {}
        self._labels: dict[UUID, str] = {}
        self._last_text: dict[UUID, str] = {}
        self._state: dict[UUID, TaskState] = {}
        #: What a conversation reported before it was known to be a task: a
        #: child of ``delegate(wait="all")`` can end before the return that
        #: names it arrives.
        self._held: dict[UUID, str | None] = {}
        #: The run each held report is of.
        self._held_runs: dict[UUID, str | None] = {}

    def __contains__(self, conversation_id: UUID) -> bool:
        return conversation_id in self._labels

    def delegated(self, tool_call_id: str, args: JsonValue) -> None:
        tasks = args.get("tasks") if isinstance(args, dict) else None
        if not isinstance(tasks, list):
            return
        self._briefs[tool_call_id] = [
            str(task.get("brief") or "") if isinstance(task, dict) else ""
            for task in tasks
        ]

    def children(self, tool_call_id: str, result: JsonValue) -> list[TaskUpdate]:
        """The tasks a ``delegate`` return started, each named by its brief."""
        briefs = self._briefs.pop(tool_call_id, [])
        children = result.get("children") if isinstance(result, dict) else None
        if not isinstance(children, list):
            return []
        started: list[TaskUpdate] = []
        for child in children:
            if not isinstance(child, dict):
                continue
            index, raw = child.get("task"), child.get("conversation_id")
            if not isinstance(raw, str):
                continue
            brief = (
                briefs[index] if isinstance(index, int) and index < len(briefs) else ""
            )
            with contextlib.suppress(ValueError):
                started.append(self.adopt(UUID(raw), label_of(brief)))
        return started

    def adopt(self, conversation_id: UUID, label: str) -> TaskUpdate:
        """Make this conversation a task: named, and as it stands -- with
        what it reported, when it ended before it was known to be one."""
        self._labels[conversation_id] = label
        state = self._state.setdefault(conversation_id, TaskState.WORKING)
        report = (
            None
            if state is TaskState.WORKING
            else self._held.pop(conversation_id, None)
        )
        return TaskUpdate(conversation_id, state, label=label, report=report)

    def restore(self, tasks: Sequence[CallTask]) -> list[TaskUpdate]:
        """The tasks a connection that took the call over finds already there:
        put back on its board, not reported again. One whose run this
        connection already heard end -- after it subscribed, before it read
        the store -- is news to this connection: reported, as heard."""
        restored: list[TaskUpdate] = []
        for task in tasks:
            if task.conversation_id in self._labels:
                continue
            label = label_of(task.brief)
            if task.conversation_id in self._held:
                held_run = self._held_runs.pop(task.conversation_id, None)
                update = self.adopt(task.conversation_id, label)
                if update.report is None and held_run and held_run == task.run_id:
                    # The same run: its words came before this connection
                    # listened, and the store has them.
                    update = replace(update, report=task.report)
                restored.append(update)
                continue
            self._labels[task.conversation_id] = label
            # A run heard starting since subscribing is newer than the store.
            state = self._state.setdefault(task.conversation_id, TaskState(task.state))
            report = task.report if state.value == task.state else None
            restored.append(
                TaskUpdate(
                    task.conversation_id,
                    state,
                    label=label,
                    report=report,
                    restored=True,
                )
            )
        return restored

    def heard(self, conversation_id: UUID, data: dict[str, JsonValue]) -> None:
        """Keep a worker's last written words: its report, once its run ends."""
        text = data.get("text")
        if (
            data.get("role") == "assistant"
            and data.get("kind") == "TEXT"
            and isinstance(text, str)
            and text.strip()
        ):
            self._last_text[conversation_id] = text.strip()

    def started(self, conversation_id: UUID) -> TaskUpdate | None:
        self._last_text.pop(conversation_id, None)
        self._state[conversation_id] = TaskState.WORKING
        if conversation_id not in self._labels:
            return None
        return TaskUpdate(conversation_id, TaskState.WORKING)

    def ended(
        self, conversation_id: UUID, *, error: str | None, run_id: str | None = None
    ) -> TaskUpdate | None:
        state = TaskState.FAILED if error is not None else TaskState.DONE
        self._state[conversation_id] = state
        report = (
            error if error is not None else self._last_text.pop(conversation_id, None)
        )
        if conversation_id not in self._labels:
            self._held[conversation_id] = report
            self._held_runs[conversation_id] = run_id
            return None
        return TaskUpdate(conversation_id, state, report=report)
