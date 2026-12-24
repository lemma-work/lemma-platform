"""Whether a conversation is a shared chat, and what its person allows there."""

from __future__ import annotations

from uuid import UUID

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.agent.domain.entities import Conversation
from app.modules.agent.domain.personal_memory import (
    PersonalMemory,
    personal_memory_for,
)
from app.modules.agent.services.surface_context import surface_kind


async def personal_memory_of(
    uow: SqlAlchemyUnitOfWork, conversation: Conversation, *, user_id: UUID
) -> PersonalMemory:
    """How far a run of ``conversation`` may use ``user_id``'s own memory."""
    if not await _is_shared(uow, conversation):
        return PersonalMemory.FULL
    # Imported here: identity's contracts reach this package back.
    from app.modules.identity.contracts.surfaces import user_preferences

    preferences = await user_preferences(uow, user_id)
    return personal_memory_for(
        shared=True, allowed_in_shared=preferences.memory_in_shared_chats
    )


async def _is_shared(uow: SqlAlchemyUnitOfWork, conversation: Conversation) -> bool:
    """Whether other people read what a run here answers: a group channel in
    Lemma, or a group, Slack channel or Teams channel outside it."""
    if conversation.channel_id is not None:
        from app.modules.channels.contracts import ChannelKind, channel_by_id

        channel = await channel_by_id(uow, conversation.channel_id)
        if channel is not None and channel.kind is ChannelKind.GROUP:
            return True
    return await surface_kind(uow, conversation.id) == "CHANNEL"


__all__ = ["personal_memory_of"]
