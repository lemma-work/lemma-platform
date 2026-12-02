"""PostgreSQL-authoritative pod-bundle job and checkpoint models."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid7

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.infrastructure.db.base import UUIDAuditBase, UUIDCreatedBase


class PodBundleJob(UUIDAuditBase):
    __tablename__ = "pod_bundle_jobs"

    # Override the shared base's legacy PK index; a primary-key btree already
    # supports every lookup by id.
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid7, index=False)
    job_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    pod_id: Mapped[UUID] = mapped_column(
        ForeignKey("pods.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancel_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    current_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    committed_steps: Mapped[list[int]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    error_type: Mapped[str | None] = mapped_column(String(200), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        Index(
            "ix_pod_bundle_jobs_active_recovery",
            "job_kind",
            "status",
            "heartbeat_at",
            postgresql_where=text(
                "status IN ('QUEUED', 'FETCHING', 'PLANNING', 'APPLYING', "
                "'CANCELLING', 'EXPORTING', 'PUBLISHING')"
            ),
        ),
        Index(
            "ix_pod_bundle_jobs_pod_history",
            "pod_id",
            text("created_at DESC"),
            text("id DESC"),
        ),
        Index(
            "ix_pod_bundle_jobs_completed_retention",
            "completed_at",
            postgresql_where=text("completed_at IS NOT NULL"),
        ),
    )


class PodBundleJobStep(UUIDAuditBase):
    __tablename__ = "pod_bundle_job_steps"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid7, index=False)
    job_id: Mapped[UUID] = mapped_column(
        ForeignKey("pod_bundle_jobs.id", ondelete="CASCADE"), nullable=False
    )
    step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    phase: Mapped[str] = mapped_column(String(32), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    error_type: Mapped[str | None] = mapped_column(String(200), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    committed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        Index("uq_pod_bundle_job_step", "job_id", "step_index", unique=True),
    )


class PodBundleInstall(UUIDAuditBase):
    """A bundle installed into a pod, by its key (``lemma_pod_bundle.installs``).

    What lets an upgrade or an uninstall tell the parts a bundle brought from
    the pod's own: the job state that knew it is deleted with the job.
    """

    __tablename__ = "pod_bundle_installs"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid7, index=False)
    pod_id: Mapped[UUID] = mapped_column(
        ForeignKey("pods.id", ondelete="CASCADE"), nullable=False
    )
    bundle_key: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    digest: Mapped[str | None] = mapped_column(String(128), nullable=True)
    installed_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        UniqueConstraint("pod_id", "bundle_key", name="uq_pod_bundle_installs_key"),
    )


class PodBundleInstallPart(UUIDCreatedBase):
    """One part an installed bundle brought: created by it, or adopted.

    ``pod_id`` repeats the install's so "does another install hold this part"
    is one indexed read. ``content_hash`` is the part's fingerprint when it was
    recorded, which an upgrade compares to tell an untouched part from one a
    person has since edited.
    """

    __tablename__ = "pod_bundle_install_parts"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid7, index=False)
    install_id: Mapped[UUID] = mapped_column(
        ForeignKey("pod_bundle_installs.id", ondelete="CASCADE"), nullable=False
    )
    pod_id: Mapped[UUID] = mapped_column(
        ForeignKey("pods.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    resource_id: Mapped[UUID | None] = mapped_column(nullable=True)
    origin: Mapped[str] = mapped_column(String(16), nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(80), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "install_id", "kind", "name", name="uq_pod_bundle_install_parts_part"
        ),
        CheckConstraint(
            "origin IN ('created', 'adopted')",
            name="ck_pod_bundle_install_parts_origin",
        ),
        Index("ix_pod_bundle_install_parts_pod_part", "pod_id", "kind", "name"),
    )
