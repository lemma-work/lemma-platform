"""Create and upgrade the embedded core's own schema, outside Alembic.

The core owns its storage the way SuperTokens Core owns its database: the
application's migrations never mention it (see `models.py`). This module is
the core's whole migration story:

* ``CURRENT_VERSION`` is the schema the code expects;
* the first use in a process takes a Postgres advisory lock, creates the
  schema and any missing table (``checkfirst``), and records the version;
* a later change adds a step to ``_UPGRADES`` keyed by the version it produces.

Under the lock, so the API and worker processes of one installation cannot race
each other; idempotent, so every process may run it.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from app.modules.identity.infrastructure.authcore.models import (
    SCHEMA,
    AuthCoreBase,
    AuthCoreSchemaVersion,
)

CURRENT_VERSION = 1

#: version -> the step that takes the schema from ``version - 1`` to it. Version
#: 1 is ``create_all`` itself, so the table starts empty.
_UPGRADES: dict[int, Callable[[AsyncConnection], Awaitable[None]]] = {}

#: "authcore" in ASCII: one advisory lock key, distinct from the application's.
_LOCK_KEY = 0x61757468636F7265


async def ensure_schema(session_maker: async_sessionmaker[AsyncSession]) -> None:
    async with session_maker() as db, db.begin():
        connection = await db.connection()
        await connection.execute(
            text("SELECT pg_advisory_xact_lock(:key)"), {"key": _LOCK_KEY}
        )
        await connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
        await connection.run_sync(AuthCoreBase.metadata.create_all, checkfirst=True)
        row = await db.scalar(select(AuthCoreSchemaVersion).with_for_update())
        if row is None:
            db.add(AuthCoreSchemaVersion(id=1, version=CURRENT_VERSION))
            return
        if row.version > CURRENT_VERSION:
            raise RuntimeError(
                f"The {SCHEMA} schema is at version {row.version}, newer than this "
                f"release's {CURRENT_VERSION}: install the newer Lemma"
            )
        for version in range(row.version + 1, CURRENT_VERSION + 1):
            await _UPGRADES[version](connection)
        row.version = CURRENT_VERSION
