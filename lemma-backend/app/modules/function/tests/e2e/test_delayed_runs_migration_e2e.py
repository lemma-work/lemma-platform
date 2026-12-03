"""A run's ``scheduled_for`` comes and goes with its migration."""

import os
import subprocess
from pathlib import Path

import psycopg
import pytest

from app.core.test_utils import get_postgres_container, get_postgres_url

# Walking the Alembic chain from the base costs every one of these tests
# ten-odd seconds, so they run in the nightly protected lane. The pull-request
# lane keeps one round trip, `app/core/tests/e2e/test_work_migration_e2e.py`.
pytestmark = [pytest.mark.e2e, pytest.mark.slow]

BACKEND = Path(__file__).resolve().parents[5]
BEFORE = "0080_factory_gaps"
AFTER = "0081_factory_p0_gaps"


def test_delayed_runs_upgrade_and_roll_back_cleanly() -> None:
    with get_postgres_container() as postgres:
        database_url = get_postgres_url(postgres)
        environment = {**os.environ, "DATABASE_URL": database_url}
        plain_url = database_url.replace("postgresql+asyncpg", "postgresql")

        def migrate(direction: str, revision: str) -> None:
            result = subprocess.run(
                ["uv", "run", "--no-sync", "alembic", direction, revision],
                cwd=BACKEND,
                env=environment,
                capture_output=True,
                text=True,
                timeout=180,
            )
            assert result.returncode == 0, result.stdout + result.stderr

        def shape() -> tuple[object, ...]:
            with psycopg.connect(plain_url) as connection:
                row = connection.execute(
                    "SELECT "
                    "(SELECT count(*) FROM information_schema.columns "
                    " WHERE table_name = 'function_runs' "
                    " AND column_name = 'scheduled_for'), "
                    "to_regclass('ix_function_runs_delayed_pending') IS NOT NULL"
                ).fetchone()
                assert row is not None
                return tuple(row)

        migrate("upgrade", BEFORE)
        assert shape() == (0, False)

        migrate("upgrade", AFTER)
        assert shape() == (1, True)

        migrate("downgrade", BEFORE)
        assert shape() == (0, False)

        migrate("upgrade", "head")
        assert shape() == (1, True)
