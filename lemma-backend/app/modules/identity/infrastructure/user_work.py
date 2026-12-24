"""Keep what a person says about themself on their own preferences.

One key is written at a time, merged in SQL like ``organization_home_seen``,
so an answer never rewrites -- or empties -- a default surface or a Home mark
stored beside it, however the writes interleave.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import Text, case, func, literal, update
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.domain.user_preferences import WorkAnswer
from app.modules.identity.infrastructure.models.user_models import User

_WORK = "work"
_MEMORY_IN_SHARED_CHATS = "memory_in_shared_chats"


async def record_work(
    session: AsyncSession, *, user_id: UUID, answer: WorkAnswer
) -> bool:
    """Store the answer, replacing any earlier one. False when there is no such user."""
    return await _set_key(
        session, user_id=user_id, key=_WORK, value=answer.model_dump(mode="json")
    )


async def record_memory_in_shared_chats(
    session: AsyncSession, *, user_id: UUID, allowed: bool
) -> bool:
    """Whether agents may use what they keep about this person in shared chats."""
    return await _set_key(
        session, user_id=user_id, key=_MEMORY_IN_SHARED_CHATS, value=allowed
    )


async def _set_key(
    session: AsyncSession, *, user_id: UUID, key: str, value: object
) -> bool:
    """Write one key of the blob. False when there is no such user.

    A missing or JSON-null blob starts empty; stored preferences that are not
    an object hold nothing another reader could use, and are replaced.
    """
    empty = literal({}, JSONB)
    base = case(
        (func.jsonb_typeof(User.preferences) == "object", User.preferences),
        else_=empty,
    )
    merged = func.jsonb_set(
        base,
        literal([key], ARRAY(Text)),
        literal(value, JSONB),
    )
    written = await session.execute(
        update(User)
        .where(User.id == user_id)
        .values(preferences=merged)
        .returning(User.id)
    )
    return written.scalar_one_or_none() is not None
