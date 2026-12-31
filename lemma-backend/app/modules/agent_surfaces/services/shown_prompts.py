"""A paused run's prompt, shown at its place once: by the surface, as its line.

A run asked at a platform place that pauses on ``ask_user`` or an approval
has its prompt shown there by the surface, with the agent's lead-in, as the
run stops (``progress_waiting``). Once the run has ended the pause is also a
line waiting on the member (``agent.services.pause_questions``), posted at
that same place with a delivery to it. That delivery sends nothing: the
prompt the surface showed is that line at the place. It is recorded ``SENT``
with the platform's id for the prompt -- what a reply to it names -- and the
member is not pushed of it either (``channels.services.pushes``), so the
question reaches them once.

The surface notes each prompt it shows here, by the pause's callback id
(``conversation_id|tool_call_id``) and the place it went to. A line whose
prompt the surface never showed there -- the second pause of one step, of
which a WAITING event renders only the first; a place other than the one the
line is for -- is sent by its delivery like any other line, so it is at the
place once either way.

Display state, so Redis with a TTL, like decision-card handles: the line is
posted as the run ends, moments after the prompt. A record that could not be
read says neither: the delivery is tried again on its backoff (``FAILED``),
never closed as shown on a guess nor sent a second time on one, and the
record outlives every retry. Every call here is best effort and never raises.
"""

from __future__ import annotations

from enum import Enum
from typing import Final
from uuid import UUID

from pydantic import BaseModel, ValidationError
from redis.exceptions import RedisError

from app.core.log.log import get_logger
from app.modules.agent_surfaces.caches import SHOWN_PROMPTS, surface_caches
from app.modules.agent_surfaces.domain.envelope import DeliveryReceipt, SurfaceEnvelope
from app.modules.agent_surfaces.services.delivery_outcome import Outcome
from app.modules.agent_surfaces.services.display_resource_renderer import (
    build_callback_id,
)
from app.modules.channels.contracts import ChannelMessage, QuestionAsker, Source

logger = get_logger(__name__)

_STORE_ERRORS = (RedisError, OSError)

#: What a paused question's delivery says when the surface's prompt was it.
SHOWN_WHEN_PAUSED = (
    "Shown there when the run paused: the prompt asking it is this line."
)
#: What it says while whether the surface showed it cannot be read.
NOT_KNOWN_YET = (
    "Whether it was shown there when the run paused could not be read just "
    "now. It will be tried again."
)


class _Unread(Enum):
    UNREAD = "unread"


#: The record of a pause's prompt could not be read: shown or not is unknown.
UNREAD: Final = _Unread.UNREAD


class ShownPrompt(BaseModel):
    """Where a pause's prompt was shown, and the platform's id for it."""

    #: ``None``: the run's place, not noted -- a prompt asked in plain words,
    #: or a record that names no place.
    source_id: UUID | None = None
    external_message_id: str | None = None


async def remember_prompt_shown(
    callback_id: str, *, source_id: UUID, external_message_id: str | None
) -> None:
    """Note that a pause's prompt reached ``source_id``. Never raises."""
    if not callback_id:
        return
    shown = ShownPrompt(source_id=source_id, external_message_id=external_message_id)
    try:
        await surface_caches.get(SHOWN_PROMPTS).set_raw(
            callback_id, shown.model_dump_json()
        )
    except _STORE_ERRORS:
        logger.warning(
            "agent_surfaces.shown_prompts.not_stored.degraded", exc_info=True
        )


async def remember_envelope_prompt(
    envelope: SurfaceEnvelope, receipt: DeliveryReceipt, *, source_id: UUID
) -> None:
    """Note the prompt an envelope carried to ``source_id``, if it carried one
    and it arrived -- natively or as words. Never raises."""
    prompt = envelope.choices or envelope.decision
    if prompt is None or {"choices", "decision"} & set(receipt.undelivered):
        return
    await remember_prompt_shown(
        prompt.callback_id,
        source_id=source_id,
        external_message_id=receipt.external_message_id,
    )


async def remember_prompt_asked_in_words(callback_id: str) -> None:
    """Note a prompt asked again in plain words, at the run's place, once its
    native form reached nobody -- unless a prompt is noted already. Never
    raises."""
    if not callback_id:
        return
    shown = ShownPrompt()
    try:
        await surface_caches.get(SHOWN_PROMPTS).set_raw_if_absent(
            callback_id, shown.model_dump_json()
        )
    except _STORE_ERRORS:
        logger.warning(
            "agent_surfaces.shown_prompts.not_stored.degraded", exc_info=True
        )


async def prompt_shown(callback_id: str) -> ShownPrompt | _Unread | None:
    """Where the surface showed this pause's prompt; ``None`` if it never
    did; ``UNREAD`` if the record could not be read. A record there that
    does not parse is shown, at no place in particular. Never raises."""
    try:
        raw = await surface_caches.get(SHOWN_PROMPTS).get_raw(callback_id)
    except _STORE_ERRORS:
        logger.warning("agent_surfaces.shown_prompts.not_read.degraded", exc_info=True)
        return UNREAD
    if raw is None:
        return None
    try:
        return ShownPrompt.model_validate_json(raw)
    except ValidationError:
        return ShownPrompt()


def _paused_call(line: ChannelMessage) -> str | None:
    """The callback id of the pause a line asks about, if it asks one."""
    question = line.question
    asker = question.asked_by if question is not None else None
    if (
        question is None
        or question.asker is not QuestionAsker.TOOL
        or asker is None
        or asker.conversation_id is None
    ):
        return None
    return build_callback_id(asker.conversation_id, asker.key)


def is_paused_question(line: ChannelMessage) -> bool:
    """A line asking what a paused run of a conversation waits on."""
    return _paused_call(line) is not None


async def shown_when_paused(line: ChannelMessage, source: Source) -> Outcome | None:
    """A paused question's line at ``source``, whose prompt the surface showed
    there already: delivered, with that prompt's id, and nothing sent -- or,
    whether it did unknown, to be tried again. ``None`` for any other line, or
    a prompt it did not show there."""
    callback_id = _paused_call(line)
    if callback_id is None:
        return None
    shown = await prompt_shown(callback_id)
    if shown is UNREAD:
        return Outcome.failed(NOT_KNOWN_YET, platform=source.platform)
    if shown is None or shown.source_id not in (None, source.id):
        return None
    return Outcome.delivered(
        source.platform,
        external_message_id=shown.external_message_id,
        reason=SHOWN_WHEN_PAUSED,
    )


__all__ = [
    "NOT_KNOWN_YET",
    "SHOWN_WHEN_PAUSED",
    "ShownPrompt",
    "UNREAD",
    "is_paused_question",
    "prompt_shown",
    "remember_envelope_prompt",
    "remember_prompt_asked_in_words",
    "remember_prompt_shown",
    "shown_when_paused",
]
