"""The call coordinated by decisions: no agent between the voice and the tasks.

Each finished caller turn is one decision with two questions: what it is
(conversation for the voice, work for an existing task, a new task, or unclear
which), and which task it is about. Work for a task is a message in that task's
own conversation, which steers its run or starts one; a new task is a new
worker conversation under the call's (``open_call_worker``). When a task
reports, a second decision says whether the person hears it now, the voice
only knows it, or it is dropped as nothing new.

What it trades against ``AgentCoordinator``: a turn reaches the work one
decision after it is said, and a report reaches the voice one decision after
it is written, instead of a coordinator agent's step each way. What it gives
up is an editor: a report reaches the voice as its task wrote it, every task
speaks for itself, and "that" or "the other one" is resolved by a one-shot
decision rather than an agent that read the whole call.

Unsure answers lean the way that loses nothing: a turn not confidently
conversation is work, work with no confident destination is asked about when
there is more than one place it could go and a new task when there is none,
and a report with no confident verdict is spoken.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from pydantic import JsonValue
from pydantic_ai.exceptions import AgentRunError
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.core.domain.errors import DomainError
from app.core.log.log import get_logger
from app.modules.calls.domain.board import TaskState, TaskView, label_of
from app.modules.calls.services.coordinator import Handled, Say, Turn
from app.modules.calls.services.decision_questions import (
    DELIVERY_INSTRUCTION,
    ROUTE_INSTRUCTION,
    delivery_schema,
    route_schema,
)
from app.modules.calls.services.gate import Caller, Decide
from app.modules.calls.services.signals import TaskUpdate
from app.modules.decisions.contracts import (
    Answer,
    DecisionCaller,
    DecisionRequest,
    DecisionResult,
)
from app.modules.decisions.contracts.decide import decide

logger = get_logger(__name__)

#: A routing answer below this is not trusted to keep a turn from the work.
VOICE_CONFIDENCE = 0.7
#: A destination below this is not trusted to receive the work.
TARGET_CONFIDENCE = 0.6
#: A report's verdict below this is spoken: dropping it would lose it.
DELIVERY_CONFIDENCE = 0.65
#: Tasks the routing question names, newest kept, besides those still working.
MAX_TARGETS = 24
#: Working tasks it names at most: all of them, short of the decision schema's
#: cap on choices -- far past what one call runs at once.
MAX_WORKING_TARGETS = 60
_TAIL_CHARS = 3000
_CONTEXT_LINES = 10
_SPOKEN_REPORT_CHARS = 1500
_UNDECIDED = (
    DomainError,
    AgentRunError,
    SQLAlchemyError,
    RedisError,
    OSError,
    TimeoutError,
)


class Workers(Protocol):
    """The call's worker conversations (``services/workers``)."""

    async def open_task(self, label: str) -> UUID:
        """A new task, followed by the call before it is given anything."""
        ...

    async def give(self, conversation_id: UUID, content: str) -> None: ...


class Destination(StrEnum):
    VOICE = "voice"
    EXISTING = "existing"
    NEW = "new"
    CLARIFY = "clarify"


@dataclass(frozen=True, slots=True)
class Route:
    to: Destination
    #: The task's index among the targets offered, for ``EXISTING``.
    target: int | None = None


def route_from(result: DecisionResult | None, targets: int) -> Route:
    """The routing decision as the call acts on it; None when it failed."""
    if result is None:
        return Route(Destination.NEW)
    action = result.answers.get("action")
    target = result.answers.get("target")
    if action is not None and action.value == "voice":
        if action.confidence is None or action.confidence >= VOICE_CONFIDENCE:
            return Route(Destination.VOICE)
    value = action.value if action is not None else None
    if value == "new":
        return Route(Destination.NEW)
    if value == "clarify" and targets:
        return Route(Destination.CLARIFY)
    chosen = _target(target, targets)
    if chosen is not None:
        return Route(Destination.EXISTING, chosen)
    return Route(Destination.CLARIFY if targets > 1 else Destination.NEW)


def _target(target: Answer | None, targets: int) -> int | None:
    """The task a confident answer names, by its index; None for none."""
    if target is None or not isinstance(target.value, str):
        return None
    if target.confidence is not None and target.confidence < TARGET_CONFIDENCE:
        return None
    index = target.value.removeprefix("t")
    if not index.isdigit() or int(index) >= targets:
        return None
    return int(index)


class DecisionCoordinator:
    def __init__(
        self, *, workers: Workers, caller: Caller, decide: Decide = decide
    ) -> None:
        self._workers = workers
        self._caller = caller
        self._decide = decide
        #: The task the call last talked about: what "it" and "that" mean.
        self._focus: UUID | None = None
        #: Tasks this coordinator opened: a start the board has not heard of
        #: yet still counts against the cap.
        self._opened: set[UUID] = set()

    async def take(self, turn: Turn) -> Handled:
        targets = _offered(turn.tasks)
        route = route_from(await self._route(turn, targets), len(targets))
        if route.to is Destination.VOICE:
            return Handled.VOICE
        if route.to is Destination.CLARIFY:
            return Handled.CLARIFY
        if route.target is not None:
            chosen = targets[route.target].conversation_id
        else:
            _room_for_another(turn.tasks, self._opened)
            chosen = await self._workers.open_task(label_of(turn.text))
            self._opened.add(chosen)
        await self._workers.give(chosen, _brief(turn))
        self._focus = chosen
        return Handled.PASSED_ON

    async def repair(self, text: str, *, owner: UUID | None) -> None:
        # The task that drew it is told; without one, the focused task.
        task = owner or self._focus
        if task is not None:
            await self._workers.give(task, text)

    async def reported(
        self, update: TaskUpdate, *, label: str, status: str, recent: Sequence[str]
    ) -> Sequence[Say]:
        if update.state is TaskState.WORKING:
            return ()
        if update.state is TaskState.FAILED:
            reason = update.report or "no reason was given"
            return (
                Say(
                    f'Your team\'s task "{label}" failed: {reason[:300]} Tell the '
                    "person plainly that it did not get done, and why.",
                    "now",
                ),
            )
        report = (update.report or "").strip()
        if not report:
            return (
                Say(
                    f'Your team finished "{label}" without anything to report. Tell '
                    "the person if they are waiting on it.",
                    "when_idle",
                ),
            )
        verdict = await self._delivery(label, report, status, recent)
        if verdict == "ignore":
            return ()
        if verdict == "speak":
            self._focus = update.conversation_id
        text = f'Your team finished "{label}": {report[:_SPOKEN_REPORT_CHARS]}'
        return (Say(text, "context" if verdict == "context" else "when_idle"),)

    async def _route(
        self, turn: Turn, targets: Sequence[TaskView]
    ) -> DecisionResult | None:
        focus = next(
            (
                f"t{index}"
                for index, task in enumerate(targets)
                if task.conversation_id == self._focus
            ),
            "none",
        )
        evidence: dict[str, JsonValue] = {
            "latest_turn": turn.text,
            "recent_call": "\n".join(turn.recent)[-_TAIL_CHARS:],
            "focused_task": focus,
            "tasks": [
                {
                    "id": f"t{index}",
                    "task": task.label,
                    "state": task.state.value,
                    "last_report": task.report,
                }
                for index, task in enumerate(targets)
            ],
        }
        return await self._ask(ROUTE_INSTRUCTION, evidence, route_schema(targets))

    async def _delivery(
        self, label: str, report: str, status: str, recent: Sequence[str]
    ) -> str:
        evidence: dict[str, JsonValue] = {
            "task": label,
            "report": report[:_SPOKEN_REPORT_CHARS],
            "team_status": status,
            "recent_call": "\n".join(recent)[-_TAIL_CHARS:],
        }
        result = await self._ask(DELIVERY_INSTRUCTION, evidence, delivery_schema())
        answer = result.answers.get("delivery") if result is not None else None
        if answer is None or not isinstance(answer.value, str):
            return "speak"
        if answer.confidence is not None and answer.confidence < DELIVERY_CONFIDENCE:
            # Unsure: known to the voice, not dropped and not cutting in.
            return "context"
        return answer.value

    async def _ask(
        self, instruction: str, evidence: JsonValue, schema: dict[str, object]
    ) -> DecisionResult | None:
        request = DecisionRequest(
            instruction=instruction,
            evidence=evidence,
            schema=schema,
            priority="interactive",
        )
        who = DecisionCaller(
            user_id=self._caller.user_id,
            organization_id=self._caller.organization_id,
            pod_id=self._caller.pod_id,
            source_type="call",
            source_id=str(self._caller.call_id),
        )
        try:
            return await self._decide(request, caller=who)
        # Every way the decision path fails, by family, as the gate does: a
        # decision that cannot be had must never be what drops a request.
        except _UNDECIDED:
            logger.warning("calls.decisions.undecided.degraded", exc_info=True)
            return None


class TooManyTasks(DomainError):
    """A call already running as many tasks as routing can name."""

    def __init__(self) -> None:
        super().__init__(
            f"{MAX_WORKING_TARGETS} tasks are already running on this call; a "
            "new one can start once some of them finish.",
            code="CALL_TOO_MANY_TASKS",
            status_code=429,
        )


def _room_for_another(tasks: Sequence[TaskView], opened: set[UUID]) -> None:
    """Refuse a new task past ``MAX_WORKING_TARGETS`` working ones: routing
    names at most that many, so one more would push the oldest out of reach,
    and a request for it would open a duplicate. Refused, the voice says so.
    Counted with the ones just ``opened`` that the board does not show yet."""
    working = {
        task.conversation_id for task in tasks if task.state is TaskState.WORKING
    }
    ended = {task.conversation_id for task in tasks} - working
    if len(working | (opened - ended)) >= MAX_WORKING_TARGETS:
        raise TooManyTasks()


def _offered(tasks: Sequence[TaskView]) -> list[TaskView]:
    """The tasks a turn may be routed to, oldest first: every one still
    working, however old or many -- a request for it must not open a
    duplicate -- then the newest of the rest, up to ``MAX_TARGETS`` in all."""
    working = [task for task in tasks if task.state is TaskState.WORKING]
    working = working[-MAX_WORKING_TARGETS:]
    room = max(MAX_TARGETS - len(working), 0)
    rest = [task for task in tasks if task.state is not TaskState.WORKING]
    chosen = working + (rest[-room:] if room else [])
    keep = {task.conversation_id for task in chosen}
    return [task for task in tasks if task.conversation_id in keep]


def _brief(turn: Turn) -> str:
    """What a task is given: the turn, with the call around it -- a worker sees
    nothing of the call but what it is given. Both windows end just before
    the turn, so the longer holds the shorter: everything not yet sent, or the
    last few lines when that is more."""
    content = f"[caller] {turn.text}"
    earlier = max(list(turn.recent)[-_CONTEXT_LINES:], list(turn.unsent), key=len)
    if earlier:
        content += "\n\nEarlier on the call, for context:\n" + "\n".join(earlier)
    return content
