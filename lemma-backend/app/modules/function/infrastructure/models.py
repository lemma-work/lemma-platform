"""Function database models."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.infrastructure.db.base import UUIDAuditBase, UUIDCreatedBase
from app.modules.function.domain.types import JsonObject
from app.modules.function.domain.entities import (
    FunctionEntity,
    FunctionRevisionEntity,
    FunctionRunEntity,
    FunctionStatus,
    FunctionRunStatus,
    FunctionType,
)


class FunctionModel(UUIDAuditBase):
    """Database model for functions."""

    __tablename__ = "functions"
    #: In an agent's runtime brief: a change replaces the pod's inventory
    #: token (`core/infrastructure/db/pod_inventory`).
    __pod_inventory__ = "pod_id"
    __table_args__ = (
        UniqueConstraint("pod_id", "name", name="uq_function_pod_name"),
        Index("ix_function_name", "name"),
        Index("ix_function_pod_name", "pod_id", "name"),
    )

    pod_id: Mapped[UUID] = mapped_column(ForeignKey("pods.id", ondelete="CASCADE"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    icon_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    input_schema: Mapped[dict] = mapped_column(JSONB, default=dict)
    output_schema: Mapped[dict] = mapped_column(JSONB, default=dict)
    config_schema: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    code_path: Mapped[str | None] = mapped_column(String, nullable=True)
    revision_hash: Mapped[str | None] = mapped_column(String(71), nullable=True)
    config: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    type: Mapped[FunctionType] = mapped_column(String, default=FunctionType.API)
    status: Mapped[FunctionStatus] = mapped_column(String, default=FunctionStatus.DRAFT)
    visibility: Mapped[str] = mapped_column(String(30), default="POD", nullable=False)
    #: Callable from a contact's run (see docs/design/contacts.md).
    contacts_invoke: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    #: Offered to the Lemma's assistant and runnable by it. False keeps a
    #: function to the flows that call it: apps, workflows, schedules and other
    #: functions (``services/assistant_access``).
    assistant_invoke: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )

    def __str__(self) -> str:
        return self.name or str(self.id)

    # Relationships. Deliberately lazy: `selectin` here meant that loading any
    # single run eagerly loaded every run that function had ever had -- payloads
    # and logs included -- on the once-a-minute reconcile cron and on every
    # terminal write. `passive_deletes` keeps delete-orphan from re-introducing
    # that load: the FK's ON DELETE CASCADE already removes the rows, and
    # without this the cascade would emit a lazy load inside an async session.
    # No `delete-orphan`: the FK is `ON DELETE SET NULL`, so a run detached
    # from its function is kept, not deleted. `passive_deletes` still stands so
    # nothing lazy-loads the run history inside an async session.
    runs: Mapped[list["FunctionRunModel"]] = relationship(
        "FunctionRunModel",
        back_populates="function",
        passive_deletes=True,
    )

    def to_entity(self) -> FunctionEntity:
        entity_data = self.__dict__.copy()
        return FunctionEntity.model_validate(entity_data)


class FunctionRevisionModel(UUIDCreatedBase):
    """One built, executable revision of a function.

    The artifact and source bytes are content-addressed and were always kept;
    this row is what makes them findable. The schemas are snapshotted because
    they live on the ``functions`` row -- promoting an old revision has to
    restore the contract its code actually implements.
    """

    __tablename__ = "function_revisions"
    __table_args__ = (
        Index(
            "uq_function_revision_active_hash",
            "function_id",
            "revision_hash",
            unique=True,
            postgresql_where=text("pruned_at IS NULL"),
        ),
        UniqueConstraint(
            "function_id", "revision_number", name="uq_function_revision_number"
        ),
        # Ref resolution has to see pruned rows, so the partial unique index
        # above cannot serve it; `text_pattern_ops` is what makes the prefix
        # comparison index-driven.
        Index(
            "ix_function_revision_function_hash_prefix",
            "function_id",
            "revision_hash",
            postgresql_ops={"revision_hash": "text_pattern_ops"},
        ),
        # The keyset the history endpoint pages on; see the apps twin for why
        # the `created` index below cannot serve it.
        Index("ix_function_revision_function_id_desc", "function_id", text("id DESC")),
        Index(
            "ix_function_revision_function_created",
            "function_id",
            text("created_at DESC"),
        ),
    )

    function_id: Mapped[UUID] = mapped_column(
        ForeignKey("functions.id", ondelete="CASCADE")
    )
    revision_number: Mapped[int] = mapped_column(nullable=False)
    revision_hash: Mapped[str] = mapped_column(String(71), nullable=False)
    code_path: Mapped[str] = mapped_column(String, nullable=False)
    input_schema: Mapped[JsonObject] = mapped_column(JSONB, default=dict)
    output_schema: Mapped[JsonObject] = mapped_column(JSONB, default=dict)
    config_schema: Mapped[JsonObject | None] = mapped_column(JSONB, nullable=True)
    created_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    label: Mapped[str | None] = mapped_column(String, nullable=True)
    # Set when retention removed this revision's artifact and source. The row
    # stays so old runs still resolve the revision they executed.
    pruned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    purged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    generation: Mapped[UUID | None] = mapped_column(nullable=True)

    def to_entity(self) -> FunctionRevisionEntity:
        return FunctionRevisionEntity.model_validate(self)


class FunctionRunModel(UUIDAuditBase):
    """Database model for function runs."""

    __tablename__ = "function_runs"

    # SET NULL, not CASCADE: a function's runs are the record of what it did,
    # and deleting the definition used to delete inputs, outputs, logs and
    # errors along with it -- including runs still executing, which stranded
    # whatever was waiting on the result. The run survives its function; the
    # delete path refuses while any run is still in flight. See migration 0028.
    function_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("functions.id", ondelete="SET NULL"),
        nullable=True,
    )
    revision_hash: Mapped[str | None] = mapped_column(String(71), nullable=True)
    # Nullable for a run started for a contact: it acts for no member, and
    # ``contact_id`` names who it served instead.
    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    # References ``contacts.id`` ON DELETE CASCADE, like the contact's handles:
    # a run's input names the person it served, so forgetting a contact forgets
    # the runs made for them too. Declared in migration 0044 only. The table
    # belongs to the contacts module, and a process that never imports its
    # models could not resolve the reference on flush.
    contact_id: Mapped[UUID | None] = mapped_column(nullable=True)
    input_data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    output_data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    status: Mapped[FunctionRunStatus] = mapped_column(
        String, default=FunctionRunStatus.PENDING
    )
    user_email: Mapped[str | None] = mapped_column(Text, nullable=True)
    job_id: Mapped[str | None] = mapped_column(String, nullable=True)
    deadline_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    #: When a delayed run was asked to start (``run_at``); ``None`` for a run
    #: started at once. Its ``function.run`` item waits until then.
    scheduled_for: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    logs: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Relationships. Lazy for the same reason as ``FunctionModel.runs``: eager
    # loading here walked back up to the function and then down into its whole
    # run history. Every caller that needs both already joins explicitly --
    # see ``FunctionRunExecutionRepository._run_and_function``.
    function: Mapped["FunctionModel"] = relationship(
        "FunctionModel", back_populates="runs"
    )

    __table_args__ = (
        # The FK has no index of its own -- Postgres does not create one -- so
        # both the run listing and the functions ON DELETE CASCADE scanned the
        # whole table. Descending id matches ``list_runs_by_function``'s order.
        Index(
            "ix_function_runs_function_id",
            "function_id",
            text("id DESC"),
        ),
        # The per-pod gate counts a pod's RUNNING runs at every start. Partial:
        # only runs holding a slot are in it, so the count never touches the
        # terminal history that is most of the table.
        Index(
            "ix_function_runs_running",
            "function_id",
            postgresql_where=text("status = 'RUNNING'"),
        ),
        # The contact's delete cascades through this FK; without an index it
        # would scan every run. Partial: member runs never carry one.
        Index(
            "ix_function_runs_contact_id",
            "contact_id",
            postgresql_where=text("contact_id IS NOT NULL"),
        ),
        # A pod's delayed runs still waiting, counted against its cap at every
        # new one. Partial: only those runs are in it.
        Index(
            "ix_function_runs_delayed_pending",
            "function_id",
            postgresql_where=text("status = 'PENDING' AND scheduled_for IS NOT NULL"),
        ),
    )

    def to_entity(self) -> FunctionRunEntity:
        return FunctionRunEntity.model_validate(self)
