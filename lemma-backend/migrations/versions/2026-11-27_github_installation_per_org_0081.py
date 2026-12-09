"""A GitHub App installation may be bound to several organizations, one row each.

GitHub allows one installation of an App per GitHub account. A GitHub
organization worked on from two Lemma organizations has one installation, and
``UNIQUE (connector_id, external_id)`` let only one of them hold it. The rule
becomes one row per (installation, organization): each row is still earned on
its own claim, with GitHub's proof that the claimant controls the installation
(``services/auth/github_bindings.py``).

Every row is now also kept only while somebody in its organization still backs
it, which a daily check confirms (``github_binding_backing``).
``backing_checked_at`` is when it last looked; NULL, as every existing row
starts, means "look next".

The constraint's leading columns still serve the lookups by installation that
the old one did. The downgrade keeps the oldest binding of each installation
and deletes the others; the accounts on those keep naming it and mint nothing
for it, as any account on an installation its organization does not hold.

Revision ID: 0081_github_installation_per_org
Revises: 0080_factory_gaps
Create Date: 2026-11-27
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0081_github_installation_per_org"
down_revision = "0080_factory_gaps"
branch_labels = None
depends_on = None

_TABLE = "connector_installations"
_OLD = "uq_connector_installations_connector_external"
_NEW = "uq_connector_installations_connector_external_org"


def upgrade() -> None:
    op.drop_constraint(_OLD, _TABLE, type_="unique")
    op.create_unique_constraint(
        _NEW, _TABLE, ["connector_id", "external_id", "organization_id"]
    )
    op.add_column(
        _TABLE,
        sa.Column("backing_checked_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column(_TABLE, "backing_checked_at")
    op.execute(
        f"""
        DELETE FROM {_TABLE} later
        USING {_TABLE} earlier
        WHERE later.connector_id = earlier.connector_id
          AND later.external_id = earlier.external_id
          AND (later.created_at, later.id) > (earlier.created_at, earlier.id)
        """
    )
    op.drop_constraint(_NEW, _TABLE, type_="unique")
    op.create_unique_constraint(_OLD, _TABLE, ["connector_id", "external_id"])
