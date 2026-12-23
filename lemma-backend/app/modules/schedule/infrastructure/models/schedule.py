from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.dialects.postgresql import JSONB

from app.core.authorization.delegation import (
    POD_DEFAULT_AGENT_SELECTOR,
    is_pod_default_agent,
)
from app.core.infrastructure.db.base import UUIDAuditBase
from app.modules.schedule.domain.schedule import (
    ScheduleEntity,
    ScheduleFireStatus,
    ScheduleType,
)


class Schedule(UUIDAuditBase):
    """Unified schedule model for time, webhook, and datastore event sources."""

    __tablename__ = "schedules"

    # Owner
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    pod_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("pods.id", ondelete="CASCADE"), nullable=True, index=True
    )
    name: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)

    # Schedule source type and config
    schedule_type: Mapped[ScheduleType] = mapped_column(
        "schedule_type",
        SQLEnum(ScheduleType, native_enum=False, length=50),
        index=True,
    )
    # SET NULL, not CASCADE: deleting the workflow or agent a schedule starts
    # must not delete the schedule, nor its firing history through the cascade
    # on `schedule_runs.schedule_id`. Deleting and recreating a workflow is the
    # normal way to restructure one, and it used to take every schedule
    # attached to it silently. A schedule with no target survives as something
    # a person can see and repoint, and the fire path records the firing as
    # failed saying the target is missing. See migration 0028.
    workflow_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("workflow_flows.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    agent_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # For WEBHOOK schedules that listen through a connector: the pod
    # connector, by its slug. Never an account: which account a fire, a
    # subscription or a delivery means is the connector's decision, re-read on
    # every use (`connectors/contracts/pod_connectors.py`), so withdrawing a
    # shared account or leaving the pod stops the schedule at once. No foreign
    # key: slugs are immutable, and a connector removed from the pod must leave
    # a reference that fails typed (POD_CONNECTOR_NOT_FOUND) rather than a NULL
    # that reads as "listens through nothing".
    pod_connector_slug: Mapped[str | None] = mapped_column(String(63), nullable=True)
    # On a PER_MEMBER connector, the owner's pod account it pinned: a second
    # account (bot B) stays the one it listens through. Resolution uses it
    # while it is still the owner's, and falls back to their default.
    pod_account_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("pod_accounts.id", ondelete="SET NULL"), nullable=True
    )
    connector_trigger_id: Mapped[str | None] = mapped_column(
        ForeignKey("connector_triggers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # Type-specific config (JSON) - GIN indexed for querying
    config: Mapped[dict] = mapped_column(JSONB, default=dict)
    # What the target should do when this fires. `filter_instruction` below
    # decides whether to fire at all; this directs the work afterwards.
    instruction: Mapped[str | None] = mapped_column(Text, nullable=True)
    filter_instruction: Mapped[str | None] = mapped_column(Text, nullable=True)
    filter_output_schema: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # DATASTORE only: fire on rows people outside the pod added, too.
    include_outside_rows: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    visibility: Mapped[str] = mapped_column(String(30), default="POD", nullable=False)
    # ``ScheduleKind`` (``domain/kinds.py``): PERSONAL, TEAM or PER_MEMBER.
    kind: Mapped[str] = mapped_column(
        String(16), default="PERSONAL", server_default="PERSONAL", nullable=False
    )
    # Active status
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)

    # Internal schedules are created by flow execution (for waits/timeouts)
    is_internal: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    # The poller's cursor: the next instant this schedule is due. Claimed with
    # FOR UPDATE SKIP LOCKED and advanced in the same transaction, so exactly
    # one replica fires a given occurrence no matter how many are running.
    next_fire_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Fire telemetry — last attempt outcome, for debuggability
    last_fired_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_run_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_fire_status: Mapped[ScheduleFireStatus | None] = mapped_column(
        SQLEnum(ScheduleFireStatus, native_enum=False, length=20), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    # Why the platform turned it off; NULL while active or when a person did.
    paused_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # Who paused it, when a person did; NULL when the platform did or it runs.
    paused_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # When a person last reactivated it. The breaker's streak is counted back
    # from the run ledger and stops here, so failures from before a resume
    # cannot switch it off again on the next one.
    failures_reset_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # The agent that created it -- a named agent's id, or the pod's id for its
    # default assistant; NULL when a person did. That agent may delete it again
    # for the same owner without the destructive-action approval. No foreign
    # key: the pod default assistant is named by the pod's id.
    created_by_workload_id: Mapped[UUID | None] = mapped_column(nullable=True)

    # Relationships
    user: Mapped[Any] = relationship("User", foreign_keys=[user_id])
    pod: Mapped[Any] = relationship("Pod", foreign_keys=[pod_id])
    workflow: Mapped[Any] = relationship("WorkflowModel", foreign_keys=[workflow_id])
    agent: Mapped[Any] = relationship("AgentModel", foreign_keys=[agent_id])

    __table_args__ = (
        # A schedule starts exactly one thing. The service says so too, but
        # "agent_id set *and* workflow_id set" is the kind of state that only
        # shows up months later as a schedule that fires twice.
        CheckConstraint(
            "(agent_id IS NOT NULL)::int + (workflow_id IS NOT NULL)::int <= 1",
            name="ck_schedules_single_target",
        ),
        CheckConstraint(
            "kind IN ('PERSONAL', 'TEAM', 'PER_MEMBER')", name="ck_schedules_kind"
        ),
        CheckConstraint(
            "name IS NOT NULL OR pod_id IS NULL OR is_internal",
            name="ck_schedules_pod_name",
        ),
        Index("ix_schedules_user_pod", "user_id", "pod_id"),
        Index("ix_schedules_pod_connector", "pod_id", "pod_connector_slug"),
        Index("ix_schedules_pod_account", "pod_account_id"),
        Index("ix_schedules_connector_trigger", "connector_trigger_id"),
        Index("ix_schedules_type_active", "schedule_type", "is_active"),
        Index("ix_schedules_workflow", "workflow_id"),
        Index("ix_schedules_agent", "agent_id"),
        Index("ix_schedules_config_gin", "config", postgresql_using="gin"),
        Index(
            "uq_schedules_pod_name",
            "pod_id",
            "name",
            unique=True,
            postgresql_where=text(
                "pod_id IS NOT NULL AND name IS NOT NULL AND is_internal = false"
            ),
        ),
    )

    def to_entity(self) -> ScheduleEntity:
        workflow = self.__dict__.get("workflow")
        agent = self.__dict__.get("agent")
        # The assistant is echoed back as the wire selector rather than as its
        # row's name. `POD_DEFAULT` is what the API takes, what the CLI passes
        # and what every exported bundle already contains, and `pod_default` is
        # an internal name nobody has ever had to type.
        if agent is not None and is_pod_default_agent(agent.id, pod_id=self.pod_id):
            agent_name = POD_DEFAULT_AGENT_SELECTOR
        else:
            agent_name = agent.name if agent else None
        return ScheduleEntity.model_validate(self).model_copy(
            update={
                "workflow_name": workflow.name if workflow else None,
                "agent_name": agent_name,
            }
        )

    def __repr__(self) -> str:
        return f"<Schedule(id={self.id}, name={self.name}, type={self.schedule_type}, active={self.is_active})>"
