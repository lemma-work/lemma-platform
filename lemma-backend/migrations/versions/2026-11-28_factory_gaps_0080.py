"""Factory gaps: read-only connector operations and bundle installs.

Two additive sections, each documented in its own helper's docstring.
Numbered columns need no change here: their counters live in each pod's own
schema and are created on first use.

Revision ID: 0080_factory_gaps
Revises: 0079_datastore_hooks
Create Date: 2026-11-28
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0080_factory_gaps"
down_revision = "0079_datastore_hooks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    _upgrade_connector_operation_access()
    _upgrade_bundle_installs()


def downgrade() -> None:
    _downgrade_bundle_installs()
    _downgrade_connector_operation_access()


_ACCESS_TABLES = ("connector_operations", "auth_config_operations")


def _upgrade_connector_operation_access() -> None:
    """Label each connector operation ``read``, ``write`` or ``unknown``.

    ``connector.read`` runs only the operations labelled ``read``; the others
    need ``connector.use``, so a missing label fails closed. The backfill sets
    what the stored descriptor already says, as ``classify_operation_access``
    does on every later write: a raw passthrough is ``write`` (its caller
    shapes the request), a curated ``execution.access`` wins otherwise, an
    OpenAPI method (GET/HEAD/OPTIONS read, other methods write), and SQL's
    built-in catalog reads (``list_tables``, ``describe_table``) read while a
    free-form ``query`` is ``write`` (a function it calls can change things).
    MCP tools stay ``unknown``: their own read-only hints are untrusted.
    """
    for table in _ACCESS_TABLES:
        op.add_column(
            table,
            sa.Column(
                "access",
                sa.String(16),
                nullable=False,
                server_default=sa.text("'unknown'"),
            ),
        )
        op.create_check_constraint(
            f"ck_{table}_access",
            table,
            "access IN ('read', 'write', 'unknown')",
        )
    kind = {
        "connector_operations": "COALESCE(execution->>'kind', kind)",
        "auth_config_operations": "execution->>'kind'",
    }
    for table in _ACCESS_TABLES:
        op.execute(
            f"""
            UPDATE {table} SET access = CASE
                WHEN execution->>'mode' = 'raw' THEN 'write'
                WHEN lower(execution->>'access') IN ('read', 'write')
                    THEN lower(execution->>'access')
                WHEN {kind[table]} = 'sql'
                    AND execution->>'op' IN ('list_tables', 'describe_table')
                    THEN 'read'
                WHEN {kind[table]} = 'sql' THEN 'write'
                WHEN {kind[table]} = 'http'
                    AND upper(execution->>'method') IN ('GET', 'HEAD', 'OPTIONS')
                    THEN 'read'
                WHEN {kind[table]} = 'http'
                    AND COALESCE(execution->>'method', '') <> ''
                    THEN 'write'
                ELSE 'unknown'
            END
            WHERE execution IS NOT NULL
            """
        )


def _downgrade_connector_operation_access() -> None:
    """Drop the labels; ``connector.read`` grants then reach nothing."""
    for table in _ACCESS_TABLES:
        op.drop_constraint(f"ck_{table}_access", table, type_="check")
        op.drop_column(table, "access")


def _upgrade_bundle_installs() -> None:
    """Record which bundles a pod has installed, and the parts each brought.

    ``pod_bundle_installs`` holds one row per (pod, bundle key);
    ``pod_bundle_install_parts`` one row per part the bundle created or found
    already there (``origin``), with the part's content fingerprint when it
    was recorded. Upgrade and uninstall read them to remove only what a bundle
    made and nobody has changed since. New tables only; pods installed before
    this have no rows, and nothing is backfilled.
    """
    op.create_table(
        "pod_bundle_installs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "pod_id",
            sa.Uuid(),
            sa.ForeignKey("pods.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("bundle_key", sa.String(100), nullable=False),
        sa.Column("version", sa.String(64), nullable=True),
        sa.Column("digest", sa.String(128), nullable=True),
        sa.Column(
            "installed_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("pod_id", "bundle_key", name="uq_pod_bundle_installs_key"),
    )
    op.create_table(
        "pod_bundle_install_parts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "install_id",
            sa.Uuid(),
            sa.ForeignKey("pod_bundle_installs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "pod_id",
            sa.Uuid(),
            sa.ForeignKey("pods.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("resource_id", sa.Uuid(), nullable=True),
        sa.Column("origin", sa.String(16), nullable=False),
        sa.Column("content_hash", sa.String(80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "install_id", "kind", "name", name="uq_pod_bundle_install_parts_part"
        ),
        sa.CheckConstraint(
            "origin IN ('created', 'adopted')",
            name="ck_pod_bundle_install_parts_origin",
        ),
    )
    op.create_index(
        "ix_pod_bundle_install_parts_pod_part",
        "pod_bundle_install_parts",
        ["pod_id", "kind", "name"],
    )


def _downgrade_bundle_installs() -> None:
    """Drop the install records; the parts themselves stay in their pods."""
    op.drop_index(
        "ix_pod_bundle_install_parts_pod_part", table_name="pod_bundle_install_parts"
    )
    op.drop_table("pod_bundle_install_parts")
    op.drop_table("pod_bundle_installs")
