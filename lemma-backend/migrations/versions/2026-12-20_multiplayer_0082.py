"""Multiplayer: automations that belong to the team or to each member.

The one migration of the multiplayer effort; every later section of that
effort adds to this file rather than a new revision. Each section is its own
helper, documented there.

Revision ID: 0082_multiplayer
Revises: 0081_github_installation_per_org
Create Date: 2026-12-20
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0082_multiplayer"
down_revision = "0081_github_installation_per_org"
branch_labels = None
depends_on = None


def upgrade() -> None:
    _upgrade_schedule_kinds()
    _upgrade_schedule_names()
    _upgrade_row_rules()
    _upgrade_role_asks()
    _upgrade_answers_that_wait()


def downgrade() -> None:
    _downgrade_answers_that_wait()
    _downgrade_role_asks()
    _downgrade_row_rules()
    _hold_the_schedules()
    op.drop_constraint("ck_schedules_pod_name", "schedules", type_="check")
    _downgrade_schedule_kinds()


def _upgrade_row_rules() -> None:
    """Which rows of a table each role sees and changes (``row_rules``).

    Null for every existing table: it keeps the rules it always had, derived
    from ``enable_rls``. Only a table someone gives rules to stores them, and
    its pod-database policies are rewritten then, not here.
    """
    op.add_column(
        "datastore_tables",
        sa.Column("access", sa.dialects.postgresql.JSONB(), nullable=True),
    )


def _downgrade_row_rules() -> None:
    op.drop_column("datastore_tables", "access")


def _upgrade_role_asks() -> None:
    """A question put to everybody who holds a role.

    ``channel_questions.group_ref`` ties the lines it was asked in, one per
    person: the first answer closes the others. ``workflow_run_waits`` names
    the role a form waits on, instead of a member.
    """
    op.add_column("channel_questions", sa.Column("group_ref", sa.Text(), nullable=True))
    op.create_index(
        "ix_channel_questions_group",
        "channel_questions",
        ["pod_id", "group_ref"],
        postgresql_where=sa.text("group_ref IS NOT NULL"),
    )
    op.add_column(
        "workflow_run_waits", sa.Column("assigned_role", sa.String(255), nullable=True)
    )
    op.create_index(
        "ix_workflow_run_waits_role_active",
        "workflow_run_waits",
        ["pod_id", "assigned_role"],
        postgresql_where=sa.text("status = 'ACTIVE' AND assigned_role IS NOT NULL"),
    )


def _downgrade_role_asks() -> None:
    op.drop_index("ix_workflow_run_waits_role_active", table_name="workflow_run_waits")
    op.drop_column("workflow_run_waits", "assigned_role")
    op.drop_index("ix_channel_questions_group", table_name="channel_questions")
    op.drop_column("channel_questions", "group_ref")


#: ``channel_message_deliveries.reason_code``, as 0058 left it.
_REASONS_BEFORE = (
    "LINE_GONE",
    "MEMBERS_ONLY",
    "PLACE_GONE",
    "NOTHING_TO_SEND",
    "CANNOT_WRITE_FIRST",
    "SUPPRESSED",
    "NO_HANDLE",
    "OUTSIDE_WINDOW",
    "RATE_LIMITED",
    "FORGOTTEN",
    "UNREACHABLE",
    "IN_APP",
    "FOLDED",
    "TRANSIENT",
    "TIMED_OUT",
    "PARTIAL",
    "MAY_HAVE_ARRIVED",
    "REFUSED",
    "INTERRUPTED",
    "UNDELIVERED",
)
_REASONS_ADDED = ("AWAITING_OK", "NOT_POSTED")


def _reason_codes_are(codes: tuple[str, ...]) -> None:
    listed = ", ".join(f"'{code}'" for code in codes)
    _check_is(
        "channel_message_deliveries",
        "ck_channel_message_deliveries_reason_code",
        f"reason_code IS NULL OR reason_code IN ({listed})",
    )


def _askers_are(codes: tuple[str, ...]) -> None:
    listed = ", ".join(f"'{code}'" for code in codes)
    _check_is("channel_questions", "ck_channel_questions_asker", f"asker IN ({listed})")


def _check_is(table: str, name: str, condition: str) -> None:
    """Replace a CHECK without reading the table while it is locked: added
    unvalidated, then validated under a lock that lets writes through."""
    op.drop_constraint(name, table, type_="check")
    op.execute(
        f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({condition}) NOT VALID"
    )
    op.execute(f"ALTER TABLE {table} VALIDATE CONSTRAINT {name}")


def _upgrade_answers_that_wait() -> None:
    """An agent's answer that waits for its asker's OK, and taking one back.

    ``channel_sources.confirm_answers``: whether answers wait at this place.
    Null, for every place there is: when people outside the pod are known to
    be in it. The question put to the asker has an asker of its own (``DRAFT``)
    and its send two reasons. ``part_message_ids`` is every message a send
    became on its platform, so a deleted line can be deleted there; a send
    from before this names only its first.
    """
    op.add_column(
        "channel_sources", sa.Column("confirm_answers", sa.Boolean(), nullable=True)
    )
    op.add_column(
        "channel_message_deliveries",
        sa.Column("part_message_ids", sa.dialects.postgresql.JSONB(), nullable=True),
    )
    _askers_are(("TOOL", "WORKFLOW", "MESSAGE", "DRAFT"))
    _reason_codes_are(_REASONS_BEFORE + _REASONS_ADDED)


def _downgrade_answers_that_wait() -> None:
    # An answer still waiting stays unsent, and nobody is asked about it.
    op.execute("DELETE FROM channel_questions WHERE asker = 'DRAFT'")
    op.execute(
        "UPDATE channel_message_deliveries SET reason_code = 'NOTHING_TO_SEND' "
        "WHERE reason_code IN ('AWAITING_OK', 'NOT_POSTED')"
    )
    _reason_codes_are(_REASONS_BEFORE)
    _askers_are(("TOOL", "WORKFLOW", "MESSAGE"))
    op.drop_column("channel_message_deliveries", "part_message_ids")
    op.drop_column("channel_sources", "confirm_answers")


_KINDS = ("PERSONAL", "TEAM", "PER_MEMBER")


def _upgrade_schedule_kinds() -> None:
    """Who a schedule belongs to, and the people it runs for.

    ``kind``:

    - ``PERSONAL``: one member's. It runs as them, and only they change what it
      does.
    - ``TEAM``: the pod's. It runs as its steward (``user_id``), and whoever
      changes what it does becomes the steward, saying so.
    - ``PER_MEMBER``: one definition, which each member turns on for
      themselves (``schedule_enrolments``). Every fire runs once per enrolled
      member, as that member.

    The backfill keeps every schedule doing what it did:

    - a schedule nobody else could see (PERSONAL visibility), or an internal
      one, is ``PERSONAL``;
    - every other schedule is ``TEAM``, whose editing rule (the editor becomes
      the owner) is what all of them already had.

    ``paused_reason`` is widened, so the reasons that only ever reached
    ``last_error`` or ``config.deactivated_reason`` fit in it. Those reasons are
    copied in for schedules that are off today. ``paused_by_user_id`` is who
    paused it, when a person did.
    """
    op.add_column(
        "schedules",
        sa.Column(
            "kind",
            sa.String(16),
            nullable=False,
            server_default=sa.text("'PERSONAL'"),
        ),
    )
    op.create_check_constraint(
        "ck_schedules_kind",
        "schedules",
        "kind IN (" + ", ".join(f"'{kind}'" for kind in _KINDS) + ")",
    )
    op.execute(
        """
        UPDATE schedules SET kind = 'TEAM'
        WHERE is_internal = false AND visibility <> 'PERSONAL'
        """
    )
    op.add_column(
        "schedules",
        sa.Column(
            "paused_by_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.alter_column(
        "schedules",
        "paused_reason",
        type_=sa.String(40),
        existing_type=sa.String(32),
        existing_nullable=True,
    )
    op.execute(
        """
        UPDATE schedules SET paused_reason = CASE
            WHEN last_error LIKE 'Turned off: the person whose account%'
                THEN 'MCP_AUTHOR_LEFT_POD'
            WHEN last_error LIKE 'Turned off: the server stopped accepting%'
                THEN 'MCP_SUBSCRIPTION_LAPSED'
            WHEN last_error LIKE 'Turned off: the connector it listens%'
                THEN 'MCP_CONNECTOR_UNRESOLVED'
            WHEN config ->> 'deactivated_reason' IN (
                'github_installation_released',
                'github_installation_lapsed',
                'github_installation_revoked'
            ) THEN 'ORG_STOOD_DOWN'
            WHEN config ? 'deactivated_reason' THEN 'SOURCE_GONE'
        END
        WHERE is_active = false AND paused_reason IS NULL
          AND (last_error LIKE 'Turned off:%' OR config ? 'deactivated_reason')
        """
    )

    op.create_table(
        "schedule_enrolments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "schedule_id",
            sa.Uuid(),
            sa.ForeignKey("schedules.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "pod_id",
            sa.Uuid(),
            sa.ForeignKey("pods.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("paused_reason", sa.String(40), nullable=True),
        sa.Column("failures_reset_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "consecutive_failures",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "pod_account_id",
            sa.Uuid(),
            sa.ForeignKey("pod_accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("provider_trigger_id", sa.String(255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "schedule_id", "user_id", name="uq_schedule_enrolments_schedule_user"
        ),
    )
    op.create_index(
        "ix_schedule_enrolments_user_pod", "schedule_enrolments", ["user_id", "pod_id"]
    )
    op.create_index(
        "ix_schedule_enrolments_active",
        "schedule_enrolments",
        ["schedule_id"],
        postgresql_where=sa.text("is_active"),
    )
    op.create_index(
        "ix_schedule_enrolments_pod_account", "schedule_enrolments", ["pod_account_id"]
    )
    op.create_index(
        "ix_schedule_enrolments_provider_trigger",
        "schedule_enrolments",
        ["provider_trigger_id"],
    )


def _hold_the_schedules() -> None:
    """Take every table the schedule sections change, never waiting with one held.

    A fire locks its schedule and then writes runs; a start that gives up locks
    its run and then its schedule. Waiting for either while holding the other
    deadlocks with one of them, and a start cancelled that way loses the record
    of its failure. So all of them are taken at once or none, tried again for a
    minute, and then the downgrade fails with nothing changed: run it again.
    """
    op.execute(
        """
        DO $$
        BEGIN
            FOR attempt IN 1..1200 LOOP
                BEGIN
                    LOCK TABLE schedules, schedule_runs, schedule_enrolments
                        IN ACCESS EXCLUSIVE MODE NOWAIT;
                    RETURN;
                EXCEPTION WHEN lock_not_available THEN
                    PERFORM pg_sleep(0.05);
                END;
            END LOOP;
            RAISE EXCEPTION 'the schedule tables stayed busy; run it again'
                USING ERRCODE = 'lock_not_available';
        END
        $$
        """
    )


def _downgrade_schedule_kinds() -> None:
    """Back to one kind; who had turned a per-member schedule on is lost.

    The older code would run a ``PER_MEMBER`` definition as whoever last edited
    it, who may have theirs off, so each is turned off first. A run reserved
    for a member and not started yet is skipped as well: the older code starts
    a one-shot's even when its schedule is off, without asking whether that
    member still has it on. So is one handed to the workflow queue whose
    workflow has not begun, along with its queued start; one locked is beginning
    now and is left to. ``_hold_the_schedules`` has run, so no fire or start is
    under way.
    """
    op.execute(
        "UPDATE schedules SET is_active = false, next_fire_at = NULL "
        "WHERE kind = 'PER_MEMBER'"
    )
    op.execute(
        """
        WITH handed_over AS (
            DELETE FROM work_items WHERE id IN (
                SELECT item.id FROM work_items AS item
                JOIN schedule_runs AS run ON run.id =
                    CAST(item.payload ->> 'dispatches_schedule_run_id' AS uuid)
                JOIN schedules ON schedules.id = run.schedule_id
                WHERE item.kind = 'workflow.start'
                  AND item.state IN ('queued', 'running')
                  AND schedules.kind = 'PER_MEMBER' AND run.status = 'PROCESSING'
                FOR UPDATE OF item SKIP LOCKED
            )
            RETURNING CAST(payload ->> 'dispatches_schedule_run_id' AS uuid) AS run_id
        )
        UPDATE schedule_runs AS run
        SET status = 'FILTERED', completed_at = now(), payload = '{}',
            metadata = run.metadata || '{"skipped_because": "inactive"}'
        FROM schedules
        WHERE schedules.id = run.schedule_id AND schedules.kind = 'PER_MEMBER'
          AND run.status IN ('FILTERING', 'PROCESSING')
          AND run.target_outcome IS NULL
          AND (run.attempts = 0 OR run.id IN (SELECT run_id FROM handed_over))
        """
    )
    op.drop_index("ix_schedule_enrolments_active", table_name="schedule_enrolments")
    op.drop_index("ix_schedule_enrolments_user_pod", table_name="schedule_enrolments")
    op.drop_table("schedule_enrolments")
    # A reason longer than the old column is one the old code never wrote.
    op.execute(
        "UPDATE schedules SET paused_reason = NULL WHERE length(paused_reason) > 32"
    )
    op.alter_column(
        "schedules",
        "paused_reason",
        type_=sa.String(32),
        existing_type=sa.String(40),
        existing_nullable=True,
    )
    op.drop_column("schedules", "paused_by_user_id")
    op.drop_constraint("ck_schedules_kind", "schedules", type_="check")
    op.drop_column("schedules", "kind")


def _upgrade_schedule_names() -> None:
    """Every schedule of a pod has a name, which is how the API addresses it.

    Naming one has been the default for a while, so only old rows lack it. They
    get their type and their id. The
    names stay on a downgrade; the old code reads them the same way.
    """
    op.execute(
        """
        UPDATE schedules
        SET name = lower(schedule_type) || '_schedule_' || replace(id::text, '-', '')
        WHERE name IS NULL AND pod_id IS NOT NULL AND is_internal = false
        """
    )
    op.create_check_constraint(
        "ck_schedules_pod_name",
        "schedules",
        "name IS NOT NULL OR pod_id IS NULL OR is_internal",
    )
