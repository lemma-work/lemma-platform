"""E2E: row rules, compiled to policies, read through a role that obeys them.

The e2e database connects as a superuser, which passes every row policy, so
the record API alone proves only the Python half. Here the rows are read and
written through a ``NOBYPASSRLS`` role with the session settings
``RowPrincipal`` sets, as a deployment's query role reads them -- and every
answer is held to ``RowRuleSet.sees``, the half the live feed and table
triggers use. The two compile from one rule set and must not drift.
"""

from __future__ import annotations

import itertools
import json
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import pytest
from fastapi import status
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from app.modules.datastore.domain.row_rules import ReadMode, RowRuleSet, Viewer
from app.modules.datastore.domain.row_security import RowAudience, RowPrincipal
from app.modules.datastore.infrastructure.pod_schema_migrations import (
    schema_name_for_pod,
)
from app.modules.datastore.infrastructure.rls_context import apply_row_principal
from app.modules.datastore.infrastructure.session import get_datastore_engine
from app.modules.datastore.tests.e2e.harness import DatastoreApi

pytestmark = pytest.mark.e2e

ALICE = UUID("00000000-0000-0000-0000-00000000a11c")
BOB = UUID("00000000-0000-0000-0000-000000000b0b")
CAROL = UUID("00000000-0000-0000-0000-0000000ca201")

#: Reps see and change their own deals and pick up unassigned ones; Leads see
#: and change every deal and hand them on; anyone else sees what names them.
RULES = {
    "roles": {
        "POD_EDITOR": {"see": "ALL", "change": "ALL", "reassign": True},
        "POD_USER": {"see": "OWN", "change": "OWN", "unassigned": True},
    },
    "everyone": {"see": "OWN", "change": "NONE"},
    "people_columns": ["assignee"],
}

#: id -> (owner, assignee)
ROWS: dict[str, tuple[UUID | None, UUID | None]] = {
    "alices": (ALICE, None),
    "bobs": (BOB, None),
    "nobodys": (None, None),
    "bobs_for_alice": (BOB, ALICE),
}


async def _deals(pod_api: DatastoreApi) -> str:
    name = f"deals_{uuid4().hex[:8]}"
    await pod_api.create_table(
        {
            "name": name,
            "enable_rls": True,
            "columns": [
                {"name": "title", "type": "TEXT"},
                {"name": "assignee", "type": "USER"},
            ],
        }
    )
    response = await pod_api.request(
        "PUT",
        f"/pods/{pod_api.pod_id}/datastore/tables/{name}/access",
        json=RULES,
    )
    assert response.status_code == status.HTTP_200_OK, response.text
    assert response.json()["access"]["people_columns"] == ["assignee"]
    schema = schema_name_for_pod(pod_api.pod_id)
    async with get_datastore_engine().begin() as conn:
        for title, (owner, assignee) in ROWS.items():
            await conn.execute(
                text(
                    f'INSERT INTO "{schema}"."{name}" (title, user_id, assignee) '
                    "VALUES (:title, :owner, :assignee)"
                ),
                {"title": title, "owner": owner, "assignee": assignee},
            )
    return name


@asynccontextmanager
async def _obeying_role(schema: str, table: str) -> AsyncIterator[AsyncEngine]:
    """An engine whose role is bound by the table's row policies."""
    role = f"lemma_rules_{secrets.token_hex(6)}"
    password = secrets.token_hex(16)
    admin = get_datastore_engine()
    async with admin.begin() as conn:
        await conn.execute(
            text(
                f"CREATE ROLE \"{role}\" LOGIN PASSWORD '{password}' "
                "NOSUPERUSER NOBYPASSRLS"
            )
        )
        await conn.execute(text(f'GRANT USAGE ON SCHEMA "{schema}" TO "{role}"'))
        await conn.execute(
            text(
                f'GRANT SELECT, INSERT, UPDATE, DELETE ON "{schema}"."{table}" '
                f'TO "{role}"'
            )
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
            await conn.execute(text(f'DROP OWNED BY "{role}"'))
            await conn.execute(text(f'DROP ROLE "{role}"'))


def _principal(user: UUID, roles: tuple[str, ...], mode: ReadMode) -> RowPrincipal:
    return RowPrincipal(
        audience=RowAudience.MEMBER,
        user_id=user,
        role_keys=roles,
        read_mode=mode,
    )


async def _visible(
    engine: AsyncEngine, schema: str, table: str, principal: RowPrincipal
) -> set[str]:
    async with engine.begin() as conn:
        await apply_row_principal(conn, principal)
        rows = await conn.execute(text(f'SELECT title FROM "{schema}"."{table}"'))
        return {row[0] for row in rows}


async def test_the_policies_and_the_python_rules_agree_on_every_row(
    pod_api: DatastoreApi,
):
    table = await _deals(pod_api)
    schema = schema_name_for_pod(pod_api.pod_id)
    rules = RowRuleSet.from_json(RULES)
    role_sets = [(), ("POD_USER",), ("POD_EDITOR",), ("POD_USER", "POD_EDITOR")]
    async with _obeying_role(schema, table) as engine:
        for user, roles, mode in itertools.product(
            (ALICE, BOB, CAROL), role_sets, (ReadMode.OWN, ReadMode.VISIBLE)
        ):
            seen = await _visible(engine, schema, table, _principal(user, roles, mode))
            viewer = Viewer(user_id=user, role_keys=frozenset(roles), owns_table=False)
            expected = {
                title
                for title, (owner, assignee) in ROWS.items()
                if rules.sees(viewer, owner_id=owner, people=[assignee], mode=mode)
            }
            assert seen == expected, (user, roles, mode)


async def test_each_role_sees_what_its_rule_says(pod_api: DatastoreApi):
    table = await _deals(pod_api)
    schema = schema_name_for_pod(pod_api.pod_id)
    visible = ReadMode.VISIBLE
    async with _obeying_role(schema, table) as engine:
        rep = await _visible(
            engine, schema, table, _principal(ALICE, ("POD_USER",), visible)
        )
        lead = await _visible(
            engine, schema, table, _principal(CAROL, ("POD_EDITOR",), visible)
        )
        viewer = await _visible(engine, schema, table, _principal(ALICE, (), visible))
        lead_own = await _visible(
            engine, schema, table, _principal(CAROL, ("POD_EDITOR",), ReadMode.OWN)
        )
        platform = await _visible(engine, schema, table, RowPrincipal.every_row())
    assert rep == {"alices", "nobodys", "bobs_for_alice"}
    assert lead == set(ROWS)
    assert viewer == {"alices", "bobs_for_alice"}
    # Rules are a ceiling: an app reading "my rows" stays that way for a Lead.
    assert lead_own == set()
    assert platform == set(ROWS)


async def test_a_contact_session_reaches_no_member_row(pod_api: DatastoreApi):
    table = await _deals(pod_api)
    schema = schema_name_for_pod(pod_api.pod_id)
    contact = RowPrincipal(
        audience=RowAudience.CONTACT,
        user_id=ALICE,
        role_keys=("POD_EDITOR",),
        read_mode=ReadMode.VISIBLE,
    )
    async with _obeying_role(schema, table) as engine:
        assert await _visible(engine, schema, table, contact) == set()


async def test_writes_follow_the_change_scope(pod_api: DatastoreApi):
    table = await _deals(pod_api)
    schema = schema_name_for_pod(pod_api.pod_id)
    relation = f'"{schema}"."{table}"'
    rep = _principal(ALICE, ("POD_USER",), ReadMode.VISIBLE)
    async with _obeying_role(schema, table) as engine:
        async with engine.begin() as conn:
            await apply_row_principal(conn, rep)
            edited = await conn.execute(
                text(f"UPDATE {relation} SET title = title || '!' RETURNING title")
            )
            # Their own, the one naming them, and the unassigned one.
            assert {row[0] for row in edited} == {
                "alices!",
                "bobs_for_alice!",
                "nobodys!",
            }
            claimed = await conn.execute(
                text(
                    f"UPDATE {relation} SET user_id = :me "
                    "WHERE title = 'nobodys!' RETURNING title"
                ),
                {"me": ALICE},
            )
            assert claimed.rowcount == 1
        # A Rep may not give a row of their own away: reassign is a Lead's.
        with pytest.raises(DBAPIError, match="row-level security"):
            async with engine.begin() as conn:
                await apply_row_principal(conn, rep)
                await conn.execute(
                    text(
                        f"UPDATE {relation} SET user_id = :bob WHERE title = 'alices!'"
                    ),
                    {"bob": BOB},
                )
        # Nor write a row for someone else.
        with pytest.raises(DBAPIError, match="row-level security"):
            async with engine.begin() as conn:
                await apply_row_principal(conn, rep)
                await conn.execute(
                    text(f"INSERT INTO {relation} (title, user_id) VALUES ('x', :bob)"),
                    {"bob": BOB},
                )
        # Someone the rules let only see changes nothing.
        async with engine.begin() as conn:
            await apply_row_principal(conn, _principal(ALICE, (), ReadMode.VISIBLE))
            deleted = await conn.execute(text(f"DELETE FROM {relation}"))
            assert deleted.rowcount == 0
        lead = _principal(CAROL, ("POD_EDITOR",), ReadMode.VISIBLE)
        async with engine.begin() as conn:
            await apply_row_principal(conn, lead)
            handed = await conn.execute(
                text(f"UPDATE {relation} SET user_id = :bob WHERE title = 'alices!'"),
                {"bob": BOB},
            )
            assert handed.rowcount == 1


class TestTableAccessApi:
    async def test_an_unknown_role_is_refused(self, pod_api: DatastoreApi):
        name = f"deals_{uuid4().hex[:8]}"
        await pod_api.create_table(
            {
                "name": name,
                "enable_rls": True,
                "columns": [{"name": "t", "type": "TEXT"}],
            }
        )
        response = await pod_api.request(
            "PUT",
            f"/pods/{pod_api.pod_id}/datastore/tables/{name}/access",
            json={"roles": {"SALES_REP": {"see": "OWN", "change": "OWN"}}},
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST, response.text
        assert "SALES_REP" in response.text

    async def test_a_people_column_must_be_a_user_column(self, pod_api: DatastoreApi):
        name = f"deals_{uuid4().hex[:8]}"
        await pod_api.create_table(
            {
                "name": name,
                "enable_rls": True,
                "columns": [{"name": "t", "type": "TEXT"}],
            }
        )
        response = await pod_api.request(
            "PUT",
            f"/pods/{pod_api.pod_id}/datastore/tables/{name}/access",
            json={"people_columns": ["t"]},
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST, response.text

    async def test_someone_who_sees_only_their_rows_cannot_set_rules(
        self, pod_api: DatastoreApi, async_client, member_users
    ):
        # An editor holds table.update, but on a per-user table sees only their
        # own rows: they cannot say who sees which.
        name = f"deals_{uuid4().hex[:8]}"
        await pod_api.create_table(
            {
                "name": name,
                "enable_rls": True,
                "columns": [{"name": "t", "type": "TEXT"}],
            }
        )
        editor = DatastoreApi(async_client, pod_api.pod_id, member_users["editor"])
        response = await editor.request(
            "PUT",
            f"/pods/{pod_api.pod_id}/datastore/tables/{name}/access",
            json=RULES,
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN, response.text

    async def test_the_on_off_switch_refuses_a_table_with_rules(
        self, pod_api: DatastoreApi
    ):
        table = await _deals(pod_api)
        result = await pod_api.update_table(
            table,
            {"enable_rls": False},
            expected_status=status.HTTP_400_BAD_REQUEST,
        )
        assert "row rules" in result["message"]

    async def test_a_shared_table_takes_rules_and_becomes_per_user(
        self, pod_api: DatastoreApi
    ):
        name = f"shared_{uuid4().hex[:8]}"
        await pod_api.create_table(
            {
                "name": name,
                "enable_rls": False,
                "columns": [{"name": "t", "type": "TEXT"}],
            }
        )
        response = await pod_api.request(
            "PUT",
            f"/pods/{pod_api.pod_id}/datastore/tables/{name}/access",
            json={"everyone": {"see": "ALL", "change": "OWN"}},
        )
        assert response.status_code == status.HTTP_200_OK, response.text
        body = response.json()
        assert body["enable_rls"] is True
        assert "user_id" in {column["name"] for column in body["columns"]}

    async def test_only_a_role_with_reassign_hands_a_row_on(
        self, pod_api: DatastoreApi, async_client, member_users
    ):
        table = await _deals(pod_api)
        editor = member_users["editor"]
        viewer = member_users["viewer"]
        mine = await pod_api.create_record(table, {"title": "admin's"})
        path = f"/pods/{pod_api.pod_id}/datastore/tables/{table}/records/{mine['id']}/owner"
        # The pod's admin owns the table and keeps every ability on it.
        handed = await pod_api.request("POST", path, json={"user_id": editor["id"]})
        assert handed.status_code == status.HTTP_200_OK, handed.text
        assert handed.json()["user_id"] == editor["id"]
        # An editor is a Lead here: they may hand it on again...
        lead = DatastoreApi(async_client, pod_api.pod_id, editor)
        back = await lead.request("POST", path, json={"user_id": viewer["id"]})
        assert back.status_code == status.HTTP_200_OK, back.text
        # ...but not to someone outside the space.
        outside = await lead.request("POST", path, json={"user_id": str(uuid4())})
        assert outside.status_code == status.HTTP_400_BAD_REQUEST, outside.text
