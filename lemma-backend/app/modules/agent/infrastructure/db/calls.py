"""A call's conversations, what its canvas showed, and what was said on it.

A call is held in a conversation -- a new one (``ConversationOrigin.CALL``)
or the chat it was started from -- whose ``call`` column names it the
coordinator, and in every sub-agent's conversation that carries its mark. Its
canvas is every display tool call any of them made, since the conversation
became a call, that succeeded.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, exists, func, or_, select, tuple_, update
from sqlalchemy.orm import aliased

from app.modules.agent.domain.calls import (
    CANVAS_TOOL_NAMES,
    RELAY_TOOL_NAME,
    VOICED_KEY,
    CallMark,
    CallRole,
)
from app.modules.agent.domain.entities import Message
from app.modules.agent.domain.value_objects import (
    AgentRunStatus,
    MessageKind,
    MessageRole,
)
from app.modules.agent.infrastructure.db.base import UnitOfWorkRepository
from app.modules.agent.infrastructure.models import (
    AgentRunModel,
    ConversationModel,
    MessageModel,
)

#: Sub-agents one call may draw from. A coordinator spawns one per distinct
#: ask; a call that has spawned more than this has stopped being a call.
MAX_CALL_CONVERSATIONS = 200

#: Earlier connections a resumed call reads back, newest kept. The voice is
#: given only the tail of them anyway.
MAX_RESUMED_TRANSCRIPTS = 10

#: Relays a resumed call reads back, at most.
MAX_MISSED_RELAYS = 20
#: Pages of relays a catch-up reads at most.
MAX_RELAY_PAGES = 10

#: The message metadata key a connection's transcript is recorded under.
CALL_TRANSCRIPT_KEY = "call_transcript"


#: ``(written at, message id, relay)``: a relay with what orders it.
type _Stamped = tuple[datetime, UUID, tuple[str, str, str, str | None]]

#: Tasks a reconnecting call reads back, newest kept: what its board lists.
MAX_RESTORED_TASKS = 24


@dataclass(frozen=True, slots=True)
class CallTaskRow:
    """One of the call's tasks as the store has it."""

    conversation_id: UUID
    brief: str
    #: Its latest run's status, or None before it has run.
    status: str | None
    output: object
    error: str | None
    run_id: UUID | None = None


def _tasks_of(call_id: UUID) -> tuple[ColumnElement[bool], ...]:
    """The call's own tasks: its conversation's direct children in the call."""
    return (
        ConversationModel.parent_id == call_id,
        ConversationModel.call["call_id"].astext == str(call_id),
    )


def _has_a_run_going() -> ColumnElement[bool]:
    """The conversation being selected has a run going."""
    return exists(
        select(AgentRunModel.id).where(
            AgentRunModel.conversation_id == ConversationModel.id,
            AgentRunModel.status.in_(
                [AgentRunStatus.RUNNING.value, AgentRunStatus.STOP_REQUESTED.value]
            ),
        )
    )


def _voiced_ids(heard: frozenset[str]) -> list[UUID]:
    """The message ids of the ``voiced:<message id>`` keys among ``heard``."""
    ids: list[UUID] = []
    for key in heard:
        if key.startswith("voiced:"):
            with contextlib.suppress(ValueError):
                ids.append(UUID(key.removeprefix("voiced:")))
    return ids


class Calls(UnitOfWorkRepository):
    """Reads of a call's conversations, canvas and transcript."""

    async def owned(
        self, *, conversation_id: UUID, user_id: UUID, pod_id: UUID
    ) -> bool:
        """Whether this is a call's own conversation, in this pod, this person's."""
        row = (
            await self.session.execute(
                select(
                    ConversationModel.user_id,
                    ConversationModel.pod_id,
                    ConversationModel.call,
                ).where(ConversationModel.id == conversation_id)
            )
        ).one_or_none()
        if row is None or row.user_id != user_id or row.pod_id != pod_id:
            return False
        mark = CallMark.from_json(row.call)
        return mark is not None and mark.role is CallRole.COORDINATOR

    async def inherited_by_child(self, conversation_id: UUID) -> CallMark | None:
        """The mark a sub-agent spawned from this conversation inherits.

        Only while the call is live, so a sub-agent spawned from a live call
        draws on its canvas and one spawned in a chat whose call has ended is an
        ordinary sub-agent. The coordinator's own mark decides: a worker's copy
        is never cleared when the call ends, so a worker spawning after hang-up
        would otherwise pull its child into a call that is over.
        """
        mark = CallMark.from_json(await self._stored_mark(conversation_id))
        if mark is None:
            return None
        if mark.call_id != conversation_id:
            coordinator = CallMark.from_json(await self._stored_mark(mark.call_id))
            live = coordinator is not None and coordinator.live
        else:
            live = mark.live
        return mark.for_worker() if live else None

    async def _stored_mark(self, conversation_id: UUID) -> object:
        return await self.session.scalar(
            select(ConversationModel.call).where(
                ConversationModel.id == conversation_id
            )
        )

    async def conversations(self, call_id: UUID) -> list[UUID]:
        """The call's own conversation and every sub-agent's at any depth,
        oldest first.

        By the mark each one carries rather than by parent: a sub-agent's own
        sub-agents are in the call too, and were missed after a reconnect when
        only direct children were read. The newest are kept when there are more.
        """
        pod_id = await self._pod_of(call_id)
        rows = await self.session.execute(
            select(ConversationModel.id)
            .where(
                ConversationModel.pod_id == pod_id,
                or_(
                    ConversationModel.id == call_id,
                    ConversationModel.call["call_id"].astext == str(call_id),
                ),
            )
            .order_by(ConversationModel.created_at.desc())
            .limit(MAX_CALL_CONVERSATIONS)
        )
        return list(reversed(rows.scalars().all()))

    async def lineage(
        self, call_id: UUID
    ) -> list[tuple[UUID, UUID | None, UUID | None]]:
        """Each conversation in the call with the run that spawned it and the
        conversation that run ran in (None for the call's own, or one made
        outside a run), oldest first: the whole chain from the store, so a
        sub-agent's own sub-agent traces back without its parent's frames."""
        pod_id = await self._pod_of(call_id)
        spawner = aliased(AgentRunModel)
        rows = await self.session.execute(
            select(
                ConversationModel.id,
                ConversationModel.parent_run_id,
                spawner.conversation_id,
            )
            .outerjoin(spawner, spawner.id == ConversationModel.parent_run_id)
            .where(
                ConversationModel.pod_id == pod_id,
                or_(
                    ConversationModel.id == call_id,
                    ConversationModel.call["call_id"].astext == str(call_id),
                ),
            )
            .order_by(ConversationModel.created_at.desc())
            .limit(MAX_CALL_CONVERSATIONS)
        )
        return [(row[0], row[1], row[2]) for row in reversed(rows.all())]

    async def _pod_of(self, call_id: UUID) -> UUID | None:
        return await self.session.scalar(
            select(ConversationModel.pod_id).where(ConversationModel.id == call_id)
        )

    async def working(self, conversation_ids: list[UUID]) -> bool:
        """Whether any of these conversations has a run going."""
        return bool(
            await self.session.scalar(
                select(
                    exists().where(
                        AgentRunModel.conversation_id.in_(conversation_ids),
                        AgentRunModel.status.in_(
                            [
                                AgentRunStatus.RUNNING.value,
                                AgentRunStatus.STOP_REQUESTED.value,
                            ]
                        ),
                    )
                )
            )
        )

    async def call_working(self, call_id: UUID) -> bool:
        """Whether anyone in the call -- its own conversation or any of its
        sub-agents, at any depth and however many -- has a run going: one
        question to the database, so no cap on the call's list leaves one out."""
        in_call = or_(
            ConversationModel.id == call_id,
            ConversationModel.call["call_id"].astext == str(call_id),
        )
        return bool(
            await self.session.scalar(
                select(
                    exists().where(
                        ConversationModel.pod_id
                        == select(ConversationModel.pod_id)
                        .where(ConversationModel.id == call_id)
                        .scalar_subquery(),
                        in_call,
                        _has_a_run_going(),
                    )
                )
            )
        )

    async def retire_if_empty(self, call_id: UUID) -> bool:
        """Archive the call's conversation when it has no message and no
        sub-agent at all."""
        child = aliased(ConversationModel)
        result = await self.session.execute(
            update(ConversationModel)
            .where(
                ConversationModel.id == call_id,
                ~exists().where(MessageModel.conversation_id == call_id),
                ~exists().where(child.parent_id == call_id),
            )
            .values(is_archived=True)
        )
        return bool(result.rowcount)  # type: ignore[attr-defined]

    async def transcripts(self, call_id: UUID) -> list[str]:
        """What was said on the call's earlier connections, oldest first."""
        rows = await self.session.execute(
            select(MessageModel.text)
            .where(
                MessageModel.conversation_id == call_id,
                MessageModel.kind == MessageKind.NOTIFICATION.value,
                MessageModel.message_metadata.has_key(CALL_TRANSCRIPT_KEY),
            )
            .order_by(MessageModel.created_at.desc(), MessageModel.sequence.desc())
            .limit(MAX_RESUMED_TRANSCRIPTS)
        )
        return [text for text in reversed(rows.scalars().all()) if text]

    async def relays_since_last_transcript(
        self, call_id: UUID
    ) -> list[tuple[str, str, str, str | None]]:
        """``(key, text, urgency, agent_run_id)`` of each relay sent, and each
        report the call was to say itself, since the call's last transcript
        was written, oldest first; none when there is no transcript. Keyed as
        the live call hears them, and with its run, so a run already heard
        from is not announced as finished."""
        last = await self.session.scalar(
            select(MessageModel.created_at)
            .where(
                MessageModel.conversation_id == call_id,
                MessageModel.kind == MessageKind.NOTIFICATION.value,
                MessageModel.message_metadata.has_key(CALL_TRANSCRIPT_KEY),
            )
            .order_by(MessageModel.created_at.desc())
            .limit(1)
        )
        if last is None:
            return []
        stamped = await self._relays_since_transcript(call_id, last)
        # A report the call was to say itself, delivered after the last
        # connection's transcript, was heard by nobody either.
        stamped += await self._voiced_since(call_id, last, frozenset())
        stamped.sort(key=lambda row: (row[0], row[1]))
        return [relay for _at, _id, relay in stamped][:MAX_MISSED_RELAYS]

    async def _relays_since_transcript(
        self, call_id: UUID, last: datetime
    ) -> list[_Stamped]:
        rows = await self.session.execute(
            select(
                MessageModel.created_at,
                MessageModel.id,
                MessageModel.tool_args,
                MessageModel.agent_run_id,
                MessageModel.tool_call_id,
            )
            .where(
                MessageModel.conversation_id == call_id,
                MessageModel.kind == MessageKind.TOOL_CALL.value,
                MessageModel.tool_name == RELAY_TOOL_NAME,
                MessageModel.created_at > last,
            )
            .order_by(MessageModel.created_at)
            .limit(MAX_MISSED_RELAYS)
        )
        stamped: list[_Stamped] = [
            (
                at,
                message_id,
                (
                    tool_call_id or f"relay:{message_id}",
                    args["text"],
                    str(args.get("urgency") or "when_idle"),
                    str(run_id) if run_id else None,
                ),
            )
            for at, message_id, args, run_id, tool_call_id in rows.all()
            if isinstance(args, dict) and isinstance(args.get("text"), str)
        ]
        return stamped

    async def relays_since(
        self, call_id: UUID, since: datetime, *, heard: frozenset[str] = frozenset()
    ) -> list[tuple[str, str, str, str | None]]:
        """``(key, text, urgency, agent_run_id)`` of each thing the call was to
        say since ``since``, oldest first: what a stream that dropped and came
        back may have missed. The coordinator's relays (keyed by tool call)
        and the reports the call says itself (``voiced:<message id>``), merged
        in the order they were written.

        The ones the caller ``heard`` live are left out in the query, so no
        number of them hides one it missed: the bound counts unheard ones
        only, and more than that is more than a voice could say.
        """
        stamped = await self._relays_after(call_id, since, heard)
        stamped += await self._voiced_since(call_id, since, heard)
        stamped.sort(key=lambda row: (row[0], row[1]))
        return [relay for _at, _id, relay in stamped]

    async def _relays_after(
        self, call_id: UUID, since: datetime, heard: frozenset[str]
    ) -> list[_Stamped]:
        relays: list[_Stamped] = []
        after: tuple[datetime, UUID] | None = None
        for _page in range(MAX_RELAY_PAGES):
            query = (
                select(
                    MessageModel.created_at,
                    MessageModel.id,
                    MessageModel.tool_call_id,
                    MessageModel.tool_args,
                    MessageModel.agent_run_id,
                )
                .where(
                    MessageModel.conversation_id == call_id,
                    MessageModel.kind == MessageKind.TOOL_CALL.value,
                    MessageModel.tool_name == RELAY_TOOL_NAME,
                    MessageModel.created_at > since,
                    MessageModel.tool_call_id.is_not(None),
                    # Only rows that can be said: a call whose arguments were
                    # stored without a text must not use up the bound below.
                    func.jsonb_typeof(MessageModel.tool_args) == "object",
                    func.jsonb_typeof(MessageModel.tool_args["text"]) == "string",
                    *([MessageModel.tool_call_id.not_in(heard)] if heard else []),
                )
                .order_by(MessageModel.created_at, MessageModel.id)
                .limit(MAX_MISSED_RELAYS)
            )
            if after is not None:
                query = query.where(
                    tuple_(MessageModel.created_at, MessageModel.id) > after
                )
            rows = (await self.session.execute(query)).all()
            for created_at, message_id, tool_call_id, args, run_id in rows:
                after = (created_at, message_id)
                if (
                    tool_call_id
                    and isinstance(args, dict)
                    and isinstance(args.get("text"), str)
                ):
                    relay = (
                        tool_call_id,
                        args["text"],
                        str(args.get("urgency") or "when_idle"),
                        str(run_id) if run_id else None,
                    )
                    relays.append((created_at, message_id, relay))
            if len(rows) < MAX_MISSED_RELAYS:
                break
        return relays

    async def _voiced_since(
        self, call_id: UUID, since: datetime, heard: frozenset[str]
    ) -> list[_Stamped]:
        """Reports the call was to say itself (``VOICED_KEY``) after ``since``,
        keyed ``voiced:<message id>`` as the live call hears them; the heard
        ones left out before the bound, like relays."""
        heard_ids = _voiced_ids(heard)
        rows = await self.session.execute(
            select(
                MessageModel.created_at,
                MessageModel.id,
                MessageModel.message_metadata[VOICED_KEY].astext,
                MessageModel.agent_run_id,
            )
            .where(
                MessageModel.conversation_id == call_id,
                func.jsonb_typeof(MessageModel.message_metadata[VOICED_KEY])
                == "string",
                MessageModel.created_at > since,
                *([MessageModel.id.not_in(heard_ids)] if heard_ids else []),
            )
            .order_by(MessageModel.created_at, MessageModel.id)
            .limit(MAX_MISSED_RELAYS)
        )
        # With its run: the run it starts or steers has been heard from, so
        # its end is not announced as news.
        return [
            (
                created_at,
                message_id,
                (
                    f"voiced:{message_id}",
                    text.strip(),
                    "when_idle",
                    str(run_id) if run_id else None,
                ),
            )
            for created_at, message_id, text, run_id in rows.all()
            if text and text.strip()
        ]

    async def tasks(self, call_id: UUID) -> list[CallTaskRow]:
        """The call's own tasks -- its conversation's direct sub-agents and
        workers -- oldest first, each with the brief it was given and its
        latest run: what a reconnecting call puts back on its board. The
        newest, and every one still working however old, so a task's end is
        tracked whatever came after it."""
        newest = await self.session.scalars(
            select(ConversationModel.id)
            .where(*_tasks_of(call_id))
            .order_by(ConversationModel.created_at.desc())
            .limit(MAX_RESTORED_TASKS)
        )
        ids = list(reversed(newest.all()))
        ids = [*(await self._working_tasks(call_id, exclude=ids)), *ids]
        return [await self._task(child) for child in ids]

    async def _working_tasks(self, call_id: UUID, *, exclude: list[UUID]) -> list[UUID]:
        """The call's tasks with a run going, oldest first, beyond ``exclude``."""
        rows = await self.session.scalars(
            select(ConversationModel.id)
            .where(
                *_tasks_of(call_id),
                _has_a_run_going(),
                ConversationModel.id.not_in(exclude),
            )
            .order_by(ConversationModel.created_at)
            .limit(MAX_CALL_CONVERSATIONS)
        )
        return list(rows.all())

    async def _task(self, conversation_id: UUID) -> CallTaskRow:
        brief = await self.session.scalar(
            select(MessageModel.text)
            .where(
                MessageModel.conversation_id == conversation_id,
                MessageModel.role == MessageRole.USER.value,
            )
            .order_by(MessageModel.created_at, MessageModel.sequence)
            .limit(1)
        )
        run = (
            await self.session.execute(
                select(
                    AgentRunModel.status,
                    AgentRunModel.output_data,
                    AgentRunModel.error,
                    AgentRunModel.id,
                )
                .where(AgentRunModel.conversation_id == conversation_id)
                .order_by(AgentRunModel.created_at.desc())
                .limit(1)
            )
        ).one_or_none()
        status, output, error, run_id = run if run is not None else (None,) * 4
        return CallTaskRow(
            conversation_id=conversation_id,
            brief=brief or "",
            status=status,
            output=output,
            error=error,
            run_id=run_id,
        )

    async def canvas_messages(
        self, conversation_ids: list[UUID], *, since: datetime | None = None
    ) -> list[Message]:
        """The display tool calls and returns in these conversations, in order,
        from ``since`` on when given."""
        rows = await self.session.scalars(
            select(MessageModel)
            .where(
                MessageModel.conversation_id.in_(conversation_ids),
                MessageModel.tool_name.in_(CANVAS_TOOL_NAMES),
                MessageModel.kind.in_(
                    [MessageKind.TOOL_CALL.value, MessageKind.TOOL_RETURN.value]
                ),
                *([MessageModel.created_at >= since] if since is not None else []),
            )
            .order_by(MessageModel.created_at, MessageModel.sequence)
        )
        return [row.to_entity() for row in rows]
