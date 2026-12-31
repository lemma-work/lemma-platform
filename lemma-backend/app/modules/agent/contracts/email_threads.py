"""What a member's email -- one conversation per thread -- asks of conversations.

A member's email is not held to one conversation per platform
(``uq_agent_conversations_channel_person`` leaves it out, migration 0082), so
opening one is serialised on its thread, not on the person alone, and the
thread is recorded on the conversation as it opens; and a push that opened a
conversation for a line finds it again when it is retried
(``agent_surfaces/services/email_conversations``).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TypeVar
from uuid import UUID

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.agent.infrastructure.db.channel_conversations import (
    EMAIL_THREAD_KEY,
    ChannelConversations,
    Held,
)

T = TypeVar("T")


def thread_metadata(thread: str | None) -> dict[str, object]:
    """What a conversation opened for an email thread records of it."""
    return {EMAIL_THREAD_KEY: thread} if thread else {}


async def conversation_opened_for_line(
    uow: SqlAlchemyUnitOfWork, *, pod_id: UUID, user_id: UUID, line_id: UUID
) -> UUID | None:
    """The conversation a push of this line opened for this member, if one
    did: a retry continues it rather than opening a second."""
    return await ChannelConversations(uow).opened_for_line(
        pod_id=pod_id, user_id=user_id, line_id=line_id
    )


async def conversation_opened_for_thread(
    uow: SqlAlchemyUnitOfWork,
    *,
    channel_id: UUID,
    pod_id: UUID,
    agent_id: UUID | None,
    user_id: UUID,
    thread: str,
) -> UUID | None:
    """The member's conversation with this agent opened for this email
    thread, found from the moment it opens -- before the email that opened it
    is a line -- so a second email racing the first continues it."""
    return await ChannelConversations(uow).opened_for_thread(
        channel_id=channel_id,
        pod_id=pod_id,
        agent_id=agent_id,
        user_id=user_id,
        thread=thread,
    )


async def opened_or_held(
    uow: SqlAlchemyUnitOfWork,
    opening: Callable[[], Awaitable[T]],
    *,
    channel_id: UUID,
    pod_id: UUID,
    agent_id: UUID | None,
    user_id: UUID,
) -> T | Held:
    """Open a member's email conversation -- or, where the schema is still the
    one before migration 0082, which holds their email to one conversation per
    agent, continue the one they have (``ChannelConversations.opened_or_held``).

    A release runs this code against the old schema for a few minutes
    (CONTRIBUTING, expand then contract): there a second email conversation
    is refused by the old unique index, and the email would be lost. Remove
    once 0082 is everywhere.
    """
    return await ChannelConversations(uow).opened_or_held(
        opening,
        channel_id=channel_id,
        pod_id=pod_id,
        agent_id=agent_id,
        user_id=user_id,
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
    one conversation. No unique index holds a member's email, so this lock --
    and the thread recorded on the conversation it opens -- is all that does."""
    await ChannelConversations(uow).lock_person(
        channel_id=channel_id,
        pod_id=pod_id,
        agent_id=agent_id,
        person_id=person_id,
        platform=platform,
        thread=thread,
    )


__all__ = [
    "Held",
    "conversation_opened_for_line",
    "conversation_opened_for_thread",
    "lock_person_in_thread",
    "opened_or_held",
    "thread_metadata",
]
