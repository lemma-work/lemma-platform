"""What answers the last thing a person said in one conversation at a place.

A member's email place carries several conversations, one per thread, so
what answers one conversation's last email is that line's own reply target --
never the place's last word (``channel_sources.delivery_ref``), which may be
another conversation's thread. A line whose target was cleared (deleted) is
passed over for the one before it.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.channels.domain.entities import SenderKind
from app.modules.channels.infrastructure.models import ChannelMessageModel


async def heard_ref(
    session: AsyncSession, conversation_id: UUID, *, source_id: UUID
) -> dict[str, object] | None:
    """The reply target of the latest line a person said at ``source_id`` in
    this conversation that still has one; None if none has."""
    message = ChannelMessageModel
    found = await session.scalar(
        select(message.reply_ref)
        .where(
            message.conversation_id == conversation_id,
            message.source_id == source_id,
            message.sender_kind != SenderKind.AGENT.value,
            # JSON ``null`` too, which a line written without one stores.
            func.jsonb_typeof(message.reply_ref) == "object",
        )
        .order_by(message.seq.desc())
        .limit(1)
    )
    return dict(found) if isinstance(found, dict) and found else None


__all__ = ["heard_ref"]
