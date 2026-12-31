"""Sends that are over, and what may still become of them.

One kept for its asker's OK (``services/drafts``) is released or dropped; one
that went is taken back when its line is deleted. Beside ``deliveries``, which
sends them.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.channels.domain.deliveries import (
    Delivery,
    DeliveryReasonCode,
    DeliveryStatus,
)
from app.modules.channels.infrastructure.delivery_models import (
    ChannelMessageDeliveryModel,
)
from app.modules.channels.infrastructure.revisions import touch_line
from app.modules.channels.infrastructure.rows import delivery_entity

_D = ChannelMessageDeliveryModel


class SettledDeliveries:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def release_held(self, message_id: UUID) -> list[Delivery]:
        """The line's sends that waited for an OK are due now."""
        return await self._held(
            message_id,
            status=DeliveryStatus.PENDING.value,
            reason_code=None,
            reason=None,
            next_attempt_at=func.now(),
        )

    async def drop_held(
        self, message_id: UUID, *, code: DeliveryReasonCode, reason: str
    ) -> list[Delivery]:
        """The line's sends that waited for an OK will not go."""
        return await self._held(message_id, reason_code=code.value, reason=reason)

    async def _held(self, message_id: UUID, **values: object) -> list[Delivery]:
        await touch_line(self.session, message_id)
        rows = await self.session.scalars(
            update(_D)
            .where(
                _D.message_id == message_id,
                _D.status == DeliveryStatus.SKIPPED.value,
                _D.reason_code == DeliveryReasonCode.AWAITING_OK.value,
            )
            .values(updated_at=func.now(), **values)
            .returning(_D)
        )
        return [delivery_entity(row) for row in rows]

    async def remember_parts(self, delivery_id: UUID, ids: Sequence[str]) -> None:
        """Every message the platform made of the line, when a long one went
        as several: what taking it back has to delete."""
        await self.session.execute(
            update(_D).where(_D.id == delivery_id).values(part_message_ids=list(ids))
        )

    async def at_places(self, message_id: UUID) -> list[Delivery]:
        """The line's sends that put something at a place outside Lemma."""
        rows = await self.session.scalars(
            select(_D).where(
                _D.message_id == message_id,
                _D.source_id.is_not(None),
                or_(
                    _D.status == DeliveryStatus.SENT.value,
                    _D.part_message_ids.is_not(None),
                ),
            )
        )
        return [delivery_entity(row) for row in rows]

    async def taken_back(self, delivery_id: UUID, *, reason: str) -> None:
        """What became of taking it back, for a member to read on the line."""
        message_id = await self.session.scalar(
            update(_D)
            .where(_D.id == delivery_id)
            .values(reason=reason, updated_at=func.now())
            .returning(_D.message_id)
        )
        if message_id is not None:
            await touch_line(self.session, message_id)


__all__ = ["SettledDeliveries"]
