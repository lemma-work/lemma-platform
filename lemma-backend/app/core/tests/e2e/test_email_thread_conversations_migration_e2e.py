"""Migration 0082: a member's email is one conversation per thread.

Seeded before it: a member's DIRECT channel and their email conversation with
an agent there. After it, the agent can open a second email conversation with
them in that channel -- a new thread -- while their WhatsApp stays one
conversation. The lookup that finds a person's one conversation on a platform
still has the index answer it: its predicate is spelled into the query. The
downgrade keeps the most recently active email conversation and archives the
rest; upgrading again succeeds.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest
from sqlalchemy.dialects import postgresql

from app.core.test_utils import get_postgres_container, get_postgres_url
from app.modules.agent.infrastructure.db.channel_conversations import in_channel_query

# What a conversation's relationships name, so the lookup's statement compiles.
from app.modules.identity.infrastructure import models as identity_models  # noqa: F401
from app.modules.pod.infrastructure import models as pod_models  # noqa: F401

# A chain walk on its own Postgres, like the other migration tests: the nightly
# protected lane.
pytestmark = [pytest.mark.e2e, pytest.mark.slow]

BACKEND = Path(__file__).resolve().parents[4]
BEFORE = "0081_github_installation_per_org"
REVISION = "0082_email_thread_conversations"
INDEX = "uq_agent_conversations_channel_person"


def _migrate(
    database_url: str, direction: str, revision: str, *, succeeds: bool = True
) -> None:
    result = subprocess.run(
        ["uv", "run", "--no-sync", "alembic", direction, revision],
        cwd=BACKEND,
        env={**os.environ, "DATABASE_URL": database_url},
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert (result.returncode == 0) == succeeds, (
        result.stdout[-3000:] + result.stderr[-3000:]
    )


def _seed(plain_url: str) -> dict[str, UUID]:
    """A member with a direct channel to an agent, and their email
    conversation there (``email``)."""
    ids = {name: uuid4() for name in ("org", "user", "pod", "channel", "agent")}
    with psycopg.connect(plain_url) as connection:
        run = connection.execute
        run(
            "INSERT INTO organizations (id, name, slug, join_policy, created_at, "
            "updated_at) VALUES (%s, 'Org', %s, 'INVITE_ONLY', now(), now())",
            (ids["org"], f"org-{ids['org'].hex[:8]}"),
        )
        run(
            "INSERT INTO users (id, email, is_verified, is_active, is_superuser, "
            "is_deleted, created_at, updated_at) VALUES "
            "(%s, %s, true, true, false, false, now(), now())",
            (ids["user"], f"{ids['user'].hex[:8]}@example.com"),
        )
        run(
            "INSERT INTO pods (id, user_id, organization_id, name, config, "
            "is_deleted, created_at, updated_at) "
            "VALUES (%s, %s, %s, 'Pod', '{}', false, now(), now())",
            (ids["pod"], ids["user"], ids["org"]),
        )
        run(
            "INSERT INTO agents (id, pod_id, user_id, name, kind, visibility, "
            "instruction, toolsets, created_at, updated_at) VALUES "
            "(%s, %s, %s, 'agent', 'USER', 'POD', 'Help.', '[]', now(), now())",
            (ids["agent"], ids["pod"], ids["user"]),
        )
        run(
            "INSERT INTO channels (id, pod_id, kind, visibility, member_user_id, "
            "created_at, updated_at) VALUES "
            "(%s, %s, 'DIRECT', 'PRIVATE', %s, now(), now())",
            (ids["channel"], ids["pod"], ids["user"]),
        )
    ids["email"] = _open(plain_url, ids, "RESEND", hours=0)
    return ids


def _open(plain_url: str, ids: dict[str, UUID], platform: str, *, hours: int) -> UUID:
    """Open the member's conversation on ``platform`` in their channel,
    active ``hours`` after now."""
    conversation = uuid4()
    with psycopg.connect(plain_url) as connection:
        connection.execute(
            "INSERT INTO agent_conversations (id, user_id, pod_id, agent_id, "
            "channel_id, platform, conversation_type, created_at, updated_at, "
            "last_activity_at) VALUES (%s, %s, %s, %s, %s, %s, 'CHAT', "
            "now(), now(), now() + make_interval(hours => %s))",
            (
                conversation,
                ids["user"],
                ids["pod"],
                ids["agent"],
                ids["channel"],
                platform,
                hours,
            ),
        )
    return conversation


def _lookup_plan(plain_url: str, ids: dict[str, UUID]) -> str:
    """How Postgres runs the seat lookup the code sends, with every row a
    sequential scan could have found made expensive to reach that way."""
    statement = in_channel_query(
        channel_id=ids["channel"],
        pod_id=ids["pod"],
        agent_id=ids["agent"],
        person_id=ids["user"],
        platform="WHATSAPP",
    )
    sql = str(
        statement.compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )
    with psycopg.connect(plain_url) as connection:
        connection.execute("SET enable_seqscan = off")
        rows = connection.execute(f"EXPLAIN {sql}").fetchall()
    return "\n".join(row[0] for row in rows)


def test_a_member_gets_an_email_conversation_per_thread() -> None:
    with get_postgres_container() as postgres:
        database_url = get_postgres_url(postgres)
        plain_url = database_url.replace("postgresql+asyncpg", "postgresql")
        _migrate(database_url, "upgrade", BEFORE)
        ids = _seed(plain_url)
        # Before it: one email conversation per member and agent.
        with pytest.raises(psycopg.errors.UniqueViolation):
            _open(plain_url, ids, "RESEND", hours=1)

        _migrate(database_url, "upgrade", REVISION)

        second = _open(plain_url, ids, "RESEND", hours=1)
        third = _open(plain_url, ids, "RESEND", hours=2)
        # Every other platform is still one conversation.
        _open(plain_url, ids, "WHATSAPP", hours=0)
        with pytest.raises(psycopg.errors.UniqueViolation):
            _open(plain_url, ids, "WHATSAPP", hours=1)
        # And the lookup for it is still answered by the index.
        assert INDEX in _lookup_plan(plain_url, ids)

        _migrate(database_url, "downgrade", BEFORE)

        with psycopg.connect(plain_url) as connection:
            archived = dict(
                connection.execute(
                    "SELECT id, is_archived FROM agent_conversations "
                    "WHERE id = ANY(%s)",
                    ([ids["email"], second, third],),
                ).fetchall()
            )
        # The most recently active email conversation keeps the seat.
        assert archived == {ids["email"]: True, second: True, third: False}

        _migrate(database_url, "upgrade", REVISION)
