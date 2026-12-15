"""Where a paused run's question is: at the place the run was asked, once.

A run asked at a platform place -- a member's email, their WhatsApp, a Slack
thread (``domain/run_places``) -- has its prompt shown there by the surface as
it stops, with the agent's lead-in (``agent_surfaces``' ``progress_waiting``).
Its question line is that prompt. It is posted at the place, in reply to the
line the run answers (``channels.contracts.placement``, the rule a run's
answer is placed by), with a delivery there that the surface settles as the
prompt it already showed, with that prompt's id
(``agent_surfaces.services.shown_prompts``). Nobody is pushed of it: it was
seen there (``channels.services.pushes``). Before, the line had no place, so
it was also pushed -- by email, a second copy in a new chain.

A run asked nowhere -- a scheduled run, one asked in Lemma -- has no place
here: its question is asked in the conversation's channel, or the member's
own, and pushed to them (``pause_questions``). So is a private note's run,
which shows nothing on the platform; and one whose place has gone, lost its
bot, or belongs to another channel than the one the question is asked in:
the surface could not have shown it there, and the question is in the same
channel either way.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.agent.domain.private_notes import run_delivers_to_surface
from app.modules.agent.infrastructure.db.runs import Runs
from app.modules.channels.contracts.answers import line_answered_in
from app.modules.channels.contracts.lines import line_by_id
from app.modules.channels.contracts.placement import answer_placement, placement_at
from app.modules.channels.contracts.places import reply_address


@dataclass(frozen=True, slots=True)
class PausePlace:
    """Where in a channel a paused question goes, and the place it is at."""

    thread_root_id: UUID | None
    reply_to_id: UUID | None = None
    #: The platform place the run was asked at; ``None`` for one asked nowhere.
    target_source_id: UUID | None = None
    #: The platform thread it is in, so a Slack or Teams thread is one here too.
    external_thread_id: str | None = None

    @property
    def deliver_to(self) -> list[UUID]:
        return [self.target_source_id] if self.target_source_id else []


async def run_place(
    uow: SqlAlchemyUnitOfWork,
    conversation_id: UUID,
    *,
    run_id: UUID,
    channel_id: UUID,
) -> PausePlace | None:
    """The place ``run_id`` was asked at, in ``channel_id``, for its paused
    question; ``None`` when it was asked nowhere the surface showed it."""
    run = await Runs(uow).get_agent_run(run_id)
    if run is None or not run_delivers_to_surface(run.state):
        # A private note, or a run asked in Lemma: nothing of it goes there.
        return None
    asked_at = run.state.asked_at_source
    if asked_at is None:
        return None
    address = await reply_address(uow, conversation_id, at_source_id=asked_at)
    source = address.source if address is not None else None
    if (
        address is None
        or source is None
        or source.id != asked_at
        or source.surface_id is None
        or source.channel_id != channel_id
    ):
        return None
    answered = await line_answered_in(uow, conversation_id, run_id=run_id)
    answering = await line_by_id(uow, answered) if answered else None
    placement = (
        await answer_placement(uow, answering, source=source)
        if answering is not None and answering.source_id == source.id
        else await placement_at(uow, address)
    )
    thread = (address.ref or {}).get("external_thread_id")
    return PausePlace(
        thread_root_id=placement.thread_root_id,
        reply_to_id=placement.reply_to_id,
        target_source_id=source.id,
        external_thread_id=thread if isinstance(thread, str) else None,
    )


__all__ = ["PausePlace", "run_place"]
