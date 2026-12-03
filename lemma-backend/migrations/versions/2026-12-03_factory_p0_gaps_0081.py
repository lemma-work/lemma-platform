"""Factory P0 gaps: one-off delayed function runs.

One additive section, documented in its helper's docstring.

Revision ID: 0081_factory_p0_gaps
Revises: 0080_factory_gaps
Create Date: 2026-12-03
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0081_factory_p0_gaps"
down_revision = "0080_factory_gaps"
branch_labels = None
depends_on = None


def upgrade() -> None:
    _upgrade_function_run_scheduled_for()


def downgrade() -> None:
    _downgrade_function_run_scheduled_for()


def _upgrade_function_run_scheduled_for() -> None:
    """When a delayed run (``run_at``) was asked to start.

    Nullable, and ``NULL`` on every run before this: they all started at once.
    The partial index holds only delayed runs still waiting, which is what the
    per-pod cap counts at every new one, so it stays as small as the cap.
    """
    op.add_column(
        "function_runs",
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_function_runs_delayed_pending",
        "function_runs",
        ["function_id"],
        postgresql_where=sa.text("status = 'PENDING' AND scheduled_for IS NOT NULL"),
    )


def _downgrade_function_run_scheduled_for() -> None:
    op.drop_index("ix_function_runs_delayed_pending", table_name="function_runs")
    op.drop_column("function_runs", "scheduled_for")
