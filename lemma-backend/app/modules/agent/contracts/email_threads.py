"""What a member's email -- one conversation per thread -- asks of conversations.

A member's email is not held to one conversation per platform
(``uq_agent_conversations_channel_person`` leaves it out, migration 0081), so
opening one is serialised on its thread, not on the person alone; and a push
that opened a conversation for a line finds it again when it is retried
(``agent_surfaces/services/email_conversations``).
"""

from __future__ import annotations

from uuid import UUID

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.agent.infrastructure.db.channel_conversations import (
    ChannelConversations,
)


async def conversation_opened_for_line(
    uow: SqlAlchemyUnitOfWork, *, pod_id: UUID, user_id: UUID, line_id: UUID
) -> UUID | None:
    """The conversation a push of this line opened for this member, if one
    did: a retry continues it rather than opening a second."""
    return await ChannelConversations(uow).opened_for_line(
        pod_id=pod_id, user_id=user_id, line_id=line_id
    )


async def lock_person_in_thread(
    uow: SqlAlchemyUnitOfWork,
    *,
    channel_id: UUID,
    pod_id: UUID,
    agent_id: UUID | None,
    person_id: UUID,
    platform: str | None,
    thread: str,
) -> None:
    """Serialise finding-or-opening one person's conversation in one thread of
    a platform until this transaction ends: two emails starting one thread open
    one conversation. No unique index holds a member's email, so this lock is
    all that does."""
    await ChannelConversations(uow).lock_person(
        channel_id=channel_id,
        pod_id=pod_id,
        agent_id=agent_id,
        person_id=person_id,
        platform=platform,
        thread=thread,
    )


__all__ = ["conversation_opened_for_line", "lock_person_in_thread"]
