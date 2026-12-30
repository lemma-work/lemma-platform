"""Saying why a one-shot schedule's only run started nothing."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.schedule.infrastructure.models.schedule import Schedule


async def explain_spent_one_shot(
    session: AsyncSession, schedule_id: UUID, *, reason: str
) -> bool:
    """Record ``reason`` on a one-shot that already fired. False if one is there.

    Firing turned it off, so ``pause`` finds nothing to do and would leave it
    looking like it ran. Callers hold the schedule row lock.
    """
    explained = await session.scalar(
        update(Schedule)
        .where(
            Schedule.id == schedule_id,
            Schedule.is_active.is_(False),
            Schedule.paused_reason.is_(None),
        )
        .values(paused_reason=reason)
        .returning(Schedule.id)
    )
    return explained is not None
