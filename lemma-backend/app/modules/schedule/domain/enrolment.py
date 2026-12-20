"""A member's own instance of a PER_MEMBER schedule."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class EnrolmentEntity(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    schedule_id: UUID
    user_id: UUID
    pod_id: UUID
    is_active: bool = True
    #: ``PauseReason`` when the platform paused it; ``None`` when it runs or
    #: the member turned it off.
    paused_reason: str | None = None
    failures_reset_at: datetime | None = None
    consecutive_failures: int = 0
    created_at: datetime | None = None
    updated_at: datetime | None = None
