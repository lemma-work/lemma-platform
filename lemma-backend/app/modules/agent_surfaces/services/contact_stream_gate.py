"""Whether an answer may be shown while it is written.

A contact's rules may refuse it, and a member's may wait for their OK where
people outside the pod read the place (``answer_waits_for_ok``).

An answer to a contact goes out as a delivery, which holds it to their rules
(``channel_deliveries``). What the run shows while it works -- a live stream,
a progress message, a typing bubble -- reaches them before any delivery
exists, so it is held to the same rules when the run starts: somebody who
sent STOP, or whose WhatsApp window has closed, is shown nothing.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from uuid import UUID

from app.core.infrastructure.db.uow_factory import UnitOfWorkFactory
from app.modules.agent.contracts.channel_replies import run_asked_at
from app.modules.agent.contracts.channels import channel_of_conversation
from app.modules.agent_surfaces.services.contact_reach import reach_for
from app.modules.channels.contracts import ChannelKind, channel_by_id
from app.modules.channels.contracts.places import (
    confirms_answers_at,
    reply_address,
)
from app.modules.contacts.contracts.outreach import OutreachKind, may_send

#: Whether a conversation's contact refuses its answer now.
type ContactGate = Callable[[UUID], Awaitable[bool]]
#: Whether a run's answer, in a conversation, waits for its asker's OK.
type OkGate = Callable[[UUID, UUID | None], Awaitable[bool]]


async def contact_refuses_answers(
    uow_factory: UnitOfWorkFactory, conversation_id: UUID
) -> bool:
    """True when the conversation answers a contact at a place their rules
    do not let the agent write to now."""
    async with uow_factory() as uow:
        address = await reply_address(uow, conversation_id)
        if address is None:
            return False
        source = address.source
        channel = await channel_by_id(uow, source.channel_id)
        if (
            channel is None
            or channel.kind is not ChannelKind.CONTACT
            or channel.contact_id is None
        ):
            return False
        reach = reach_for(
            source.platform,
            address=source.external_user_id,
            last_inbound_at=source.last_inbound_at,
        )
        if reach is None:
            return False
        to, window = reach
        verdict = await may_send(
            uow,
            pod_id=channel.pod_id,
            contact_id=channel.contact_id,
            to=to,
            kind=OutreachKind.AGENT_ANSWER,
            at=datetime.now(timezone.utc),
            window=window,
        )
    return not verdict.allowed


async def answer_waits_for_ok(
    uow_factory: UnitOfWorkFactory, conversation_id: UUID, run_id: UUID | None
) -> bool:
    """True when a member's answer will wait for their OK before it is posted
    where this run was asked: nothing of it may be shown there meanwhile."""
    async with uow_factory() as uow:
        channel_id = await channel_of_conversation(uow, conversation_id)
        channel = await channel_by_id(uow, channel_id) if channel_id else None
        if channel is None or channel.kind is not ChannelKind.GROUP:
            return False
        asked_at = await run_asked_at(uow, run_id) if run_id is not None else None
        address = await reply_address(uow, conversation_id, at_source_id=asked_at)
        return address is not None and await confirms_answers_at(uow, address.source)


__all__ = ["ContactGate", "OkGate", "answer_waits_for_ok", "contact_refuses_answers"]
