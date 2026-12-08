"""A member's email: one conversation per thread, not one per inbox.

Every other platform keeps a person to one conversation per agent in a
channel's place on it (``uq_agent_conversations_channel_person``, 0073). A
member's email no longer does: an email belongs to the conversation that sent
it, a reply continues that conversation, and a new email starts a new one
(``agent_surfaces/services/email_conversations``). So the index leaves out a
member's conversations on email -- platform ``RESEND``, no contact -- and
holds everything else as before. A contact's email is unchanged: one
conversation per contact on the inbox.

Nothing is backfilled. A member's existing email conversation stays, and a
reply in one of its threads still finds it by the thread.

The old index is dropped in one transaction, committed before the new one is
built, as 0073 did: the code of this release opens a second email
conversation for a member only once nothing refuses it. While the new index
builds, the per-person advisory lock keeps other opens from doubling up.
Every step reruns cleanly. Downgrade archives all but the most recently active
of a member's email conversations with an agent in a channel, then narrows the
index again.

Revision ID: 0082_email_thread_conversations
Revises: 0081_github_installation_per_org
"""

import sqlalchemy as sa
from alembic import op

revision = "0082_email_thread_conversations"
down_revision = "0081_github_installation_per_org"
branch_labels = None
depends_on = None


_INDEX = "uq_agent_conversations_channel_person"
_BUILDING = "uq_agent_conversations_channel_person_building"
_COLUMNS = (
    "(channel_id, coalesce(platform, ''), "
    "coalesce(agent_id, pod_id), coalesce(contact_id, user_id))"
)
_LIVE = "channel_id IS NOT NULL AND parent_id IS NULL AND NOT is_archived"
#: A member's email conversation: one per thread, so not held to one.
_MEMBER_EMAIL = "coalesce(platform, '') = 'RESEND' AND contact_id IS NULL"

# Downgrade: keep the most recently active of each member's email
# conversations with an agent in a channel; archive the rest.
_ARCHIVE_ALL_BUT_LATEST = f"""
UPDATE agent_conversations c SET is_archived = true
FROM (
    SELECT id, row_number() OVER (
        PARTITION BY channel_id, coalesce(agent_id, pod_id), user_id
        ORDER BY last_activity_at DESC, id DESC
    ) AS rank
    FROM agent_conversations
    WHERE {_LIVE} AND {_MEMBER_EMAIL}
) ranked
WHERE c.id = ranked.id AND ranked.rank > 1
"""


def _repair_invalid(name: str) -> None:
    """Drop a half-built index so `IF NOT EXISTS` stops mistaking it for done.

    An interrupted `CREATE INDEX CONCURRENTLY` leaves the index behind with
    `indisvalid = false`; checking first is what makes a rerun recover.
    """
    half_built = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
                "WHERE c.relname = :name AND NOT i.indisvalid"
            ),
            {"name": name},
        )
        .scalar()
    )
    if half_built:
        op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")


def _build(predicate: str) -> None:
    """Build the unique index the old one made way for, and give it its name.

    Concurrently: every inbound message reads and writes this table. Entering
    the autocommit block commits what came before -- the old index's drop --
    so the code of this release never meets an index that refuses it.
    """
    with op.get_context().autocommit_block():
        _repair_invalid(_BUILDING)
        op.execute(
            f"CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS {_BUILDING} "
            f"ON agent_conversations {_COLUMNS} WHERE {predicate}"
        )
        op.execute(f"ALTER INDEX {_BUILDING} RENAME TO {_INDEX}")


def upgrade() -> None:
    op.execute(f"DROP INDEX IF EXISTS {_INDEX}")
    _build(f"{_LIVE} AND NOT ({_MEMBER_EMAIL})")


def downgrade() -> None:
    op.execute(_ARCHIVE_ALL_BUT_LATEST)
    op.execute(f"DROP INDEX IF EXISTS {_INDEX}")
    _build(_LIVE)
