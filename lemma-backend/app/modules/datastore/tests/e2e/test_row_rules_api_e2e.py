"""E2E: row rules through the record, query, agent and trigger paths.

The e2e database is connected to as a superuser, as Desktop, the self-hosted
stack and local development are. Such a login passes every row policy, so these
paths must read and write as a role that does not (``infrastructure/row_role``):
without it every caller asking for ``VISIBLE`` is handed the whole table.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import pytest
from fastapi import status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authorization.current import (
    reset_current_context,
    set_current_context,
)
from app.core.authorization.service import AuthorizationDataService
from app.core.infrastructure.db.session import async_session_maker
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.datastore.api.dependencies import (
    build_record_service,
    build_table_service,
)
from app.modules.datastore.contracts import RowAccess
from app.modules.datastore.infrastructure.row_role import row_role
from app.modules.datastore.infrastructure.session import get_datastore_engine
from app.modules.datastore.module import _row_role
from app.modules.datastore.services.table_context import TableContext
from app.modules.datastore.tests.e2e.change_log_support import (
    datastore_schedule,
    deliver_all,
    runs,
)
from app.modules.datastore.tests.e2e.harness import DatastoreApi

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio, pytest.mark.drives_work]

RULES = {
    "roles": {
        "POD_ADMIN": {"see": "ALL", "change": "ALL"},
        "POD_EDITOR": {"see": "ALL", "change": "OWN", "hidden_columns": ["margin"]},
        "POD_VIEWER": {"see": "NONE", "change": "NONE"},
    },
    "everyone": {"see": "OWN", "change": "OWN"},
}


@pytest.fixture
async def people(
    pod_api: DatastoreApi, async_client, member_users
) -> dict[str, DatastoreApi]:
    return {
        "admin": pod_api,
        **{
            name: DatastoreApi(async_client, pod_api.pod_id, user)
            for name, user in member_users.items()
        },
    }


@pytest.fixture
def pod_owner_id(fixed_test_user) -> str:
    return str(fixed_test_user["id"])


async def _table(admin: DatastoreApi, *, rules: dict | None = RULES) -> str:
    name = f"deals_{uuid4().hex[:8]}"
    await admin.create_table(
        {
            "name": name,
            "enable_rls": True,
            "columns": [
                {"name": "title", "type": "TEXT"},
                {"name": "margin", "type": "INTEGER"},
            ],
        }
    )
    if rules is not None:
        response = await admin.request(
            "PUT",
            f"/pods/{admin.pod_id}/datastore/tables/{name}/access",
            json=rules,
        )
        assert response.status_code == status.HTTP_200_OK, response.text
    return name


async def _titles(api: DatastoreApi, table: str, **params: str) -> set[str]:
    return {row["title"] for row in (await api.list_records(table, **params))["items"]}


async def test_the_role_rows_are_read_as_does_not_skip_policies(
    pod_api: DatastoreApi,
):
    # Setting a table's rules is what makes the role, in the same transaction.
    await _table(pod_api)
    async with AsyncSession(get_datastore_engine()) as session:
        role = await row_role(session)
    assert role.enforced
    async with _row_role(None):
        pass  # what startup does finds it there and leaves it
    async with get_datastore_engine().connect() as conn:
        login_skips = await conn.scalar(
            text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
        )
        assert login_skips, "this test proves nothing on a login that obeys policies"
        skips = await conn.scalar(
            text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = :r"),
            {"r": role.name},
        )
    assert skips is False


async def test_each_role_reads_and_changes_what_its_rule_says(
    people: dict[str, DatastoreApi],
):
    admin, editor, viewer = people["admin"], people["editor"], people["viewer"]
    table = await _table(admin)
    admins = await admin.create_record(table, {"title": "admins"})
    editors = await editor.create_record(table, {"title": "editors"})

    # A plain list is the caller's own rows, an admin's included.
    assert await _titles(admin, table) == {"admins"}
    assert await _titles(editor, table) == {"editors"}
    assert await _titles(viewer, table) == set()
    # Asking for all of what the rules allow.
    for mode in ("VISIBLE", "ADMIN"):
        assert await _titles(admin, table, mode=mode) == {"admins", "editors"}
        assert await _titles(editor, table, mode=mode) == {"admins", "editors"}
        assert await _titles(viewer, table, mode=mode) == set()
        rows = await viewer.query(f'SELECT title FROM "{table}"', mode=mode)
        assert rows["items"] == []

    # Seeing is not changing, and a row out of sight is a 404.
    path = f"/pods/{admin.pod_id}/datastore/tables/{table}/records"
    seen = await editor.request(
        "PATCH",
        f"{path}/{admins['id']}",
        params={"mode": "VISIBLE"},
        json={"data": {"title": "x"}},
    )
    assert seen.status_code in (403, 404), seen.text
    unseen = await viewer.request(
        "GET", f"{path}/{editors['id']}", params={"mode": "VISIBLE"}
    )
    assert unseen.status_code == 404, unseen.text
    refused = await viewer.request("POST", path, json={"data": {"title": "v"}})
    assert refused.status_code == 403, refused.text
    assert "security policy" not in refused.text
    assert await _titles(admin, table, mode="VISIBLE") == {"admins", "editors"}


@asynccontextmanager
async def _as(api: DatastoreApi, user_id: str) -> AsyncIterator[tuple]:
    async with async_session_maker() as session:
        uow = SqlAlchemyUnitOfWork(session)
        ctx = await AuthorizationDataService(session).build_user_context(
            user_id=UUID(user_id), pod_id=UUID(api.pod_id)
        )
        token = set_current_context(ctx)
        try:
            yield build_table_service(uow), build_record_service(uow), ctx
        finally:
            reset_current_context(token)


async def test_an_agent_reads_by_the_rules_and_own_rows_where_there_are_none(
    people: dict[str, DatastoreApi], pod_owner_id: str
):
    """What the agent's record tools pass: ``RowAccess.RULES``."""
    admin, editor = people["admin"], people["editor"]
    ruled, plain = await _table(admin), await _table(admin, rules=None)
    for table in (ruled, plain):
        await admin.create_record(table, {"title": "admins"})
        await editor.create_record(table, {"title": "editors"})

    async with _as(admin, pod_owner_id) as (tables, records, ctx):

        async def titles(name: str) -> set[str]:
            table = await tables.get_table(UUID(admin.pod_id), name, ctx)
            schema = tables.schema_manager.get_schema_name(UUID(admin.pod_id))
            found, _ = await records.list_records(
                TableContext.from_table_entity(table, schema),
                ctx.user_id,
                limit=50,
                offset=0,
                admin_mode=RowAccess.RULES,
            )
            queried, *_ = await records.execute_readonly_query(
                pod_id=UUID(admin.pod_id),
                query=f'SELECT title FROM "{name}"',
                user_id=ctx.user_id,
                table_service=tables,
                ctx=ctx,
                admin_mode=RowAccess.RULES,
            )
            listed = {row.data["title"] for row in found}
            assert {row["title"] for row in queried} == listed
            return listed

        assert await titles(ruled) == {"admins", "editors"}
        # An admin's assistant is not handed everybody's private rows because
        # nobody ever said who sees what.
        assert await titles(plain) == {"admins"}


async def test_a_run_made_as_the_rows_owner_carries_nothing_they_may_not_read(
    people: dict[str, DatastoreApi], pod_owner_id: str
):
    admin, editor = people["admin"], people["editor"]
    table = await _table(admin)
    row = await editor.create_record(table, {"title": "editors"})
    schedule = await datastore_schedule(
        UUID(admin.pod_id), UUID(pod_owner_id), table=table, operations=["UPDATE"]
    )
    await deliver_all()  # from here on the log keeps this table's rows
    response = await admin.request(
        "PATCH",
        f"/pods/{admin.pod_id}/datastore/tables/{table}/records/{row['id']}",
        params={"mode": "VISIBLE"},
        json={"data": {"title": "changed", "margin": 4321}},
    )
    assert response.status_code == 200, response.text
    await deliver_all()

    [run] = await runs(schedule.id)
    assert run["metadata"]["changed"] == ["title"]
    async with async_session_maker() as session:
        found = (
            await session.execute(
                text(
                    "SELECT user_id::text, payload::text, metadata::text "
                    "FROM schedule_runs WHERE schedule_id = :id"
                ),
                {"id": str(schedule.id)},
            )
        ).one()
    assert found.user_id != pod_owner_id
    assert "changed" in found.payload
    assert "margin" not in found.payload + found.metadata
