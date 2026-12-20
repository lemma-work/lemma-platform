"""E2E: toggling row-level security on an existing table.

RLS can only be flipped while the table is empty. Enabling installs the
per-user isolation column + policy; disabling removes the policy and lets all
pod members read every row.

The e2e database connects as a superuser, which passes every row policy, so
the "only on an empty table" check always saw the real count here. A
deployment's role owns its tables under ``FORCE ROW LEVEL SECURITY`` and is no
superuser; the tests after ``_owning_role`` run the toggle as such a role.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from fastapi import status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from app.modules.datastore.domain.errors import DatastoreValidationError
from app.modules.datastore.infrastructure.pod_schema_migrations import (
    schema_name_for_pod,
)
from app.modules.datastore.infrastructure.schema_manager import SchemaManager
from app.modules.datastore.infrastructure.session import get_datastore_engine
from app.modules.datastore.tests.e2e.harness import DatastoreApi

pytestmark = pytest.mark.e2e


class TestRlsToggle:
    @pytest.mark.asyncio
    async def test_enable_rls_on_empty_shared_table(self, pod_api: DatastoreApi):
        name = f"toggle_on_{uuid4().hex[:8]}"
        await pod_api.create_table(
            {
                "name": name,
                "enable_rls": False,
                "columns": [{"name": "title", "type": "TEXT"}],
            }
        )
        updated = await pod_api.update_table(name, {"enable_rls": True})
        assert updated["enable_rls"] is True
        # The ownership column is now materialized.
        assert "user_id" in {c["name"] for c in updated["columns"]}

    @pytest.mark.asyncio
    async def test_disable_rls_on_empty_table(self, pod_api: DatastoreApi):
        name = f"toggle_off_{uuid4().hex[:8]}"
        await pod_api.create_table(
            {
                "name": name,
                "enable_rls": True,
                "columns": [{"name": "title", "type": "TEXT"}],
            }
        )
        updated = await pod_api.update_table(name, {"enable_rls": False})
        assert updated["enable_rls"] is False
        assert "user_id" not in {c["name"] for c in updated["columns"]}

    @pytest.mark.asyncio
    async def test_toggle_rls_rejected_on_non_empty_table(self, pod_api: DatastoreApi):
        name = f"toggle_full_{uuid4().hex[:8]}"
        await pod_api.create_table(
            {
                "name": name,
                "enable_rls": False,
                "columns": [{"name": "title", "type": "TEXT"}],
            }
        )
        await pod_api.create_record(name, {"title": "row"})
        result = await pod_api.update_table(
            name,
            {"enable_rls": True},
            expected_status=status.HTTP_400_BAD_REQUEST,
        )
        assert result["code"] == "DATASTORE_VALIDATION_ERROR"

    @pytest.mark.asyncio
    async def test_enable_rls_then_rows_are_user_scoped(
        self,
        pod_api: DatastoreApi,
        async_client,
        member_users,
    ):
        editor_api = DatastoreApi(async_client, pod_api.pod_id, member_users["editor"])
        name = f"scoped_{uuid4().hex[:8]}"
        await pod_api.create_table(
            {
                "name": name,
                "enable_rls": False,
                "columns": [{"name": "title", "type": "TEXT"}],
            }
        )
        await pod_api.update_table(name, {"enable_rls": True})
        # Owner writes a row; another member must not see it under RLS.
        await pod_api.create_record(name, {"title": "owner-only"})
        editor_rows = await editor_api.list_records(name)
        assert all(r.get("title") != "owner-only" for r in editor_rows["items"])


@asynccontextmanager
async def _owning_role(schema_name: str, table_name: str) -> AsyncIterator[AsyncEngine]:
    """An engine logged in as the table's owner, bound by its row policies."""
    role = f"lemma_table_owner_{secrets.token_hex(6)}"
    password = secrets.token_hex(16)
    admin = get_datastore_engine()
    async with admin.begin() as conn:
        await conn.execute(
            text(
                f"CREATE ROLE \"{role}\" LOGIN PASSWORD '{password}' "
                "NOSUPERUSER NOBYPASSRLS"
            )
        )
        await conn.execute(
            text(f'GRANT USAGE, CREATE ON SCHEMA "{schema_name}" TO "{role}"')
        )
        await conn.execute(
            text(f'ALTER TABLE "{schema_name}"."{table_name}" OWNER TO "{role}"')
        )
    engine = create_async_engine(
        admin.url.set(username=role, password=password),
        poolclass=NullPool,
        json_serializer=lambda value: json.dumps(value, default=str),
        connect_args={"statement_cache_size": 0, "prepared_statement_cache_size": 0},
    )
    try:
        yield engine
    finally:
        await engine.dispose()
        async with admin.begin() as conn:
            await conn.execute(text(f'REASSIGN OWNED BY "{role}" TO CURRENT_USER'))
            await conn.execute(text(f'DROP OWNED BY "{role}"'))
            await conn.execute(text(f'DROP ROLE "{role}"'))


async def _notes(pod_api: DatastoreApi) -> str:
    await pod_api.create_table(
        {
            "name": "notes",
            "enable_rls": True,
            "columns": [{"name": "body", "type": "TEXT", "required": True}],
        }
    )
    return "notes"


async def test_isolation_cannot_be_turned_off_on_a_populated_table(
    pod_api: DatastoreApi,
):
    table = await _notes(pod_api)
    await pod_api.create_record(table, {"body": "someone's private note"})
    schema_name = schema_name_for_pod(pod_api.pod_id)

    async with _owning_role(schema_name, table) as engine:
        with pytest.raises(DatastoreValidationError, match="empty table"):
            await SchemaManager(engine=engine).set_table_rls(
                pod_api.pod_id, table, False
            )

    listed = await pod_api.list_records(table)
    assert [row["body"] for row in listed["items"]] == ["someone's private note"]


async def test_isolation_still_turns_off_on_an_empty_table(pod_api: DatastoreApi):
    table = await _notes(pod_api)
    schema_name = schema_name_for_pod(pod_api.pod_id)

    async with _owning_role(schema_name, table) as engine:
        await SchemaManager(engine=engine).set_table_rls(pod_api.pod_id, table, False)

    async with get_datastore_engine().connect() as conn:
        forced = await conn.scalar(
            text(
                "SELECT relrowsecurity FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = :schema AND c.relname = :table"
            ),
            {"schema": schema_name, "table": table},
        )
    assert forced is False
