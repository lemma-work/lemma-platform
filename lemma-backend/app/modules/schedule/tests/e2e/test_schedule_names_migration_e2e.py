"""Migration 0082 names every schedule of a pod, since the API addresses it so.

Seeded at 0081: a schedule from before names were given by default, one that has
a name, and one the platform made for itself. After it the first has a name
that is its own, the others are as they were, and the database refuses a pod's
schedule without one.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest

from app.core.test_utils import get_postgres_container, get_postgres_url

# A chain walk on its own Postgres, like the other migration tests: the nightly
# protected lane.
pytestmark = [pytest.mark.e2e, pytest.mark.slow]

BACKEND = Path(__file__).resolve().parents[5]


def _migrate(database_url: str, direction: str, revision: str) -> None:
    result = subprocess.run(
        ["uv", "run", "--no-sync", "alembic", direction, revision],
        cwd=BACKEND,
        env={**os.environ, "DATABASE_URL": database_url},
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]


def _schedule(
    connection, *, user: UUID, pod: UUID, name: str | None, internal: bool = False
) -> UUID:
    schedule_id = uuid4()
    connection.execute(
        "INSERT INTO schedules (id, user_id, pod_id, name, schedule_type, config, "
        "is_active, is_internal, visibility, created_at, updated_at) VALUES "
        "(%s, %s, %s, %s, 'TIME', '{}', true, %s, 'POD', now(), now())",
        (schedule_id, user, pod, name, internal),
    )
    return schedule_id


def test_a_pods_schedule_without_a_name_is_given_one() -> None:
    user, org, pod = uuid4(), uuid4(), uuid4()
    with get_postgres_container() as container:
        database_url = get_postgres_url(container)
        plain_url = database_url.replace("+asyncpg", "")
        _migrate(database_url, "upgrade", "0081_github_installation_per_org")
        with psycopg.connect(plain_url) as connection:
            connection.execute(
                "INSERT INTO organizations (id, name, slug, join_policy, created_at, "
                "updated_at) VALUES (%s, 'Org', 'org', 'INVITE_ONLY', now(), now())",
                (org,),
            )
            connection.execute(
                "INSERT INTO users (id, email, is_verified, is_active, is_superuser, "
                "is_deleted, created_at, updated_at) VALUES "
                "(%s, 'a@example.com', true, true, false, false, now(), now())",
                (user,),
            )
            connection.execute(
                "INSERT INTO pods (id, user_id, organization_id, name, config, "
                "is_deleted, created_at, updated_at) "
                "VALUES (%s, %s, %s, 'pod', '{}', false, now(), now())",
                (pod, user, org),
            )
            unnamed = _schedule(connection, user=user, pod=pod, name=None)
            named = _schedule(connection, user=user, pod=pod, name="digest")
            internal = _schedule(
                connection, user=user, pod=pod, name=None, internal=True
            )

        for _ in range(2):
            _migrate(database_url, "upgrade", "0082_multiplayer")
            with psycopg.connect(plain_url) as connection:
                names = dict(
                    connection.execute("SELECT id, name FROM schedules").fetchall()
                )
                assert names == {
                    unnamed: f"time_schedule_{unnamed.hex}",
                    named: "digest",
                    internal: None,
                }
                with pytest.raises(psycopg.errors.CheckViolation):
                    _schedule(connection, user=user, pod=pod, name=None)
            _migrate(database_url, "downgrade", "0081_github_installation_per_org")
