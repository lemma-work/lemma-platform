"""Migration 0082 gives every schedule a kind, and says why the off ones are off.

Seeded at 0081. A schedule others can see becomes the team's and one only its
owner sees stays theirs; the reasons that only reached ``last_error`` or
``config`` become ``paused_reason``. Going back turns per-member schedules off:
the older code would run them as whoever edited them last.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
import pytest

from app.core.test_utils import get_postgres_container, get_postgres_url
from app.modules.test_support.e2e.waiters import eventually

# A chain walk on its own Postgres, like the other migration tests: the nightly
# protected lane.
pytestmark = [pytest.mark.e2e, pytest.mark.slow]

BACKEND = Path(__file__).resolve().parents[5]
BEFORE = "0081_github_installation_per_org"
REVISION = "0082_multiplayer"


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


def _people(connection: psycopg.Connection) -> tuple[UUID, UUID]:
    user, org, pod = uuid4(), uuid4(), uuid4()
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
    return user, pod


def _schedule(
    connection: psycopg.Connection,
    people: tuple[UUID, UUID],
    *,
    visibility: str = "POD",
    active: bool = True,
    internal: bool = False,
    stood_down: str | None = None,
    last_error: str | None = None,
) -> UUID:
    schedule_id = uuid4()
    connection.execute(
        "INSERT INTO schedules (id, user_id, pod_id, name, schedule_type, config, "
        "is_active, is_internal, visibility, last_error, created_at, updated_at) "
        "VALUES (%s, %s, %s, %s, 'WEBHOOK', %s, %s, %s, %s, %s, now(), now())",
        (
            schedule_id,
            *people,
            f"s_{schedule_id.hex}",
            json.dumps({"deactivated_reason": stood_down} if stood_down else {}),
            active,
            internal,
            visibility,
            last_error,
        ),
    )
    return schedule_id


def _run(
    connection: psycopg.Connection, schedule_id: UUID, user_id: UUID, *, attempts: int
) -> UUID:
    run_id = uuid4()
    connection.execute(
        "INSERT INTO schedule_runs (id, schedule_id, user_id, source_event_id, "
        "status, attempts, target_kind, payload, metadata, llm_output, created_at, "
        "updated_at) VALUES (%s, %s, %s, %s, 'PROCESSING', %s, 'AGENT', '{}', '{}', "
        "'{}', now(), now())",
        (run_id, schedule_id, user_id, f"cron:{run_id}", attempts),
    )
    return run_id


def _wait_until_it_tries_again(connection: psycopg.Connection) -> None:
    """Until the downgrade has found the tables busy and is between tries."""

    async def between_tries() -> bool:
        waiting = connection.execute(
            "SELECT 1 FROM pg_stat_activity WHERE wait_event = 'PgSleep' "
            "AND datname = current_database()"
        ).fetchone()
        connection.rollback()  # the activity view is fixed per transaction
        return waiting is not None

    asyncio.run(
        eventually(
            label="the downgrade to find the tables busy",
            probe=between_tries,
            done=bool,
            timeout_seconds=60,
            interval_seconds=0.05,
        )
    )


def _downgrade_amid_a_fire_and_a_start_that_gives_up(
    database_url: str, plain_url: str, schedule_id: UUID, user_id: UUID, run_id: UUID
) -> UUID:
    """Go back while each holds what the other order would want first.

    Neither may be cancelled: whichever takes its second lock while the
    downgrade is trying gets it, commits, and what it wrote is kept.
    """
    lock_schedule = "SELECT id FROM schedules WHERE id = %s FOR UPDATE"
    with (
        ThreadPoolExecutor(max_workers=1) as pool,
        psycopg.connect(plain_url) as watching,
        psycopg.connect(plain_url) as start,
        psycopg.connect(plain_url) as fire,
    ):
        for connection in (start, fire):
            connection.execute("SET lock_timeout = '10s'")
            connection.commit()
        start.execute(
            "SELECT id FROM schedule_runs WHERE id = %s FOR UPDATE", (run_id,)
        )
        downgrade = pool.submit(_migrate, database_url, "downgrade", BEFORE)
        _wait_until_it_tries_again(watching)
        start.execute(lock_schedule, (schedule_id,))
        start.execute(
            "UPDATE schedule_runs SET status = 'DEAD_LETTERED' WHERE id = %s", (run_id,)
        )
        # The fire queues behind the start for the schedule, as they do in life.
        waiting_fire = threading.Thread(
            target=fire.execute, args=(lock_schedule, (schedule_id,))
        )
        waiting_fire.start()
        time.sleep(0.2)
        start.commit()
        waiting_fire.join()
        _wait_until_it_tries_again(watching)
        fired = _run(fire, schedule_id, user_id, attempts=0)
        fire.commit()
        downgrade.result(timeout=120)
    return fired


def test_schedules_get_a_kind_and_the_reason_they_are_off() -> None:
    with get_postgres_container() as container:
        database_url = get_postgres_url(container)
        plain_url = database_url.replace("+asyncpg", "")
        _migrate(database_url, "upgrade", BEFORE)
        with psycopg.connect(plain_url) as connection:
            people = _people(connection)
            seen = _schedule(connection, people)
            private = _schedule(connection, people, visibility="PERSONAL")
            internal = _schedule(connection, people, internal=True)
            released = _schedule(
                connection,
                people,
                active=False,
                stood_down="github_installation_released",
            )
            uninstalled = _schedule(
                connection,
                people,
                active=False,
                stood_down="github_installation_deleted",
            )
            lapsed = _schedule(
                connection,
                people,
                active=False,
                last_error="Turned off: the server stopped accepting it.",
            )

        _migrate(database_url, "upgrade", REVISION)
        with psycopg.connect(plain_url) as connection:
            rows = {
                row[0]: row[1:]
                for row in connection.execute(
                    "SELECT id, kind, paused_reason FROM schedules"
                ).fetchall()
            }
            assert rows == {
                seen: ("TEAM", None),
                private: ("PERSONAL", None),
                internal: ("PERSONAL", None),
                released: ("TEAM", "ORG_STOOD_DOWN"),
                uninstalled: ("TEAM", "SOURCE_GONE"),
                lapsed: ("TEAM", "MCP_SUBSCRIPTION_LAPSED"),
            }
            connection.execute(
                "UPDATE schedules SET kind = 'PER_MEMBER' WHERE id = %s", (seen,)
            )
            enrol = (
                "INSERT INTO schedule_enrolments (id, schedule_id, user_id, pod_id) "
                "VALUES (%s, %s, %s, %s)"
            )
            connection.execute(enrol, (uuid4(), seen, *people))
            waiting = _run(connection, seen, people[0], attempts=0)
            started = _run(connection, seen, people[0], attempts=1)
            others = _run(connection, private, people[0], attempts=0)
            handed_over = _run(connection, seen, people[0], attempts=1)
            others_handed_over = _run(connection, private, people[0], attempts=1)
            for run_id in (handed_over, others_handed_over):
                connection.execute(
                    "INSERT INTO work_items (id, ns, class, kind, payload) "
                    "VALUES (%s, 'pod', 'events', 'workflow.start', %s)",
                    (uuid4(), json.dumps({"dispatches_schedule_run_id": str(run_id)})),
                )
            giving_up = _run(connection, seen, people[0], attempts=0)
            connection.commit()
            with pytest.raises(psycopg.errors.UniqueViolation):
                connection.execute(enrol, (uuid4(), seen, *people))
            connection.rollback()
            with pytest.raises(psycopg.errors.CheckViolation):
                connection.execute("UPDATE schedules SET kind = 'NOBODYS'")
            connection.rollback()

        fired = _downgrade_amid_a_fire_and_a_start_that_gives_up(
            database_url, plain_url, seen, people[0], giving_up
        )
        with psycopg.connect(plain_url) as connection:
            active = dict(
                connection.execute("SELECT id, is_active FROM schedules").fetchall()
            )
            assert active[seen] is False
            assert active[private] is True
            runs = dict(
                connection.execute("SELECT id, status FROM schedule_runs").fetchall()
            )
            assert runs == {
                waiting: "FILTERED",
                started: "PROCESSING",
                others: "PROCESSING",
                handed_over: "FILTERED",
                others_handed_over: "PROCESSING",
                giving_up: "DEAD_LETTERED",
                fired: "FILTERED",
            }
            left = connection.execute(
                "SELECT payload ->> 'dispatches_schedule_run_id' FROM work_items "
                "WHERE kind = 'workflow.start'"
            ).fetchall()
            assert left == [(str(others_handed_over),)]

        _migrate(database_url, "upgrade", REVISION)
        with psycopg.connect(plain_url) as connection:
            kinds = dict(
                connection.execute("SELECT id, kind FROM schedules").fetchall()
            )
            assert kinds[seen] == "TEAM"
            assert kinds[private] == "PERSONAL"
