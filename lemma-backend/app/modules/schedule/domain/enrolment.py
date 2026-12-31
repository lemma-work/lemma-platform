"""A member's own instance of a PER_MEMBER schedule."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.schedule.domain.schedule import ScheduleEntity, authored_config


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
    #: A webhook schedule's: which of the member's own accounts it listens
    #: through, and the subscription made on it, which its deliveries name.
    pod_account_id: UUID | None = None
    provider_trigger_id: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


def as_member(schedule: ScheduleEntity, enrolment: EnrolmentEntity) -> ScheduleEntity:
    """``schedule`` as this member's own: run as them, listening on their account.

    What provisions, matches, fires and limits a schedule reads whose it is and
    what it listens through from the entity, so handed this one each does the
    right thing for the member. It is never written back.
    """
    config = authored_config(schedule.config)
    if enrolment.provider_trigger_id is not None:
        config["provider_trigger_id"] = enrolment.provider_trigger_id
    return schedule.model_copy(
        update={
            "user_id": enrolment.user_id,
            "member_id": enrolment.user_id,
            "pod_account_id": enrolment.pod_account_id,
            "config": config,
            "is_active": schedule.is_active and enrolment.is_active,
        }
    )
