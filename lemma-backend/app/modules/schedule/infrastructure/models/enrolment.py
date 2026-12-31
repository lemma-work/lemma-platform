"""One member's subscription to a PER_MEMBER schedule (``domain/kinds.py``)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.infrastructure.db.base import UUIDAuditBase
from app.modules.schedule.domain.enrolment import EnrolmentEntity


class ScheduleEnrolment(UUIDAuditBase):
    """A member's own instance of a PER_MEMBER schedule: on or off, and why.

    Each fire of the definition runs once for every active enrolment, as its
    member. Its breaker is its own: one member's broken account pauses their
    enrolment, never the definition or anybody else's.
    """

    __tablename__ = "schedule_enrolments"

    schedule_id: Mapped[UUID] = mapped_column(
        ForeignKey("schedules.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    pod_id: Mapped[UUID] = mapped_column(
        ForeignKey("pods.id", ondelete="CASCADE"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    paused_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # When the member last turned it back on; their failure streak stops here.
    failures_reset_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    consecutive_failures: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )

    # A webhook schedule's: the member's own account it listens through, and
    # the subscription made on it -- the routing key its deliveries carry.
    pod_account_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("pod_accounts.id", ondelete="SET NULL"), nullable=True
    )
    provider_trigger_id: Mapped[str | None] = mapped_column(String(255), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "schedule_id", "user_id", name="uq_schedule_enrolments_schedule_user"
        ),
        Index("ix_schedule_enrolments_user_pod", "user_id", "pod_id"),
        Index(
            "ix_schedule_enrolments_active",
            "schedule_id",
            postgresql_where=text("is_active"),
        ),
        Index("ix_schedule_enrolments_pod_account", "pod_account_id"),
        Index("ix_schedule_enrolments_provider_trigger", "provider_trigger_id"),
    )

    def to_entity(self) -> EnrolmentEntity:
        return EnrolmentEntity.model_validate(self)
