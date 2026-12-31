"""Ad-hoc read-only SQL against one pod schema, as that pod's own query role.

The role (``query_role.pod_query_role_name``) holds privileges on this pod's
schema and on no other, so a query that reaches for another pod's tables is
refused by the database whatever the SQL parser made of it.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.modules.datastore.config import datastore_settings
from app.modules.datastore.domain.errors import DatastoreDomainError
from app.modules.datastore.domain.ports import DatastoreSchemaPort
from app.modules.datastore.domain.row_security import RowPrincipal
from app.modules.datastore.infrastructure.query_role import pod_query_role_name
from app.modules.datastore.infrastructure.record_query_cost import guard_query_plan
from app.modules.datastore.infrastructure.rls_context import verify_rls_context
from app.modules.datastore.infrastructure.sql_identifiers import stream_verbatim

#: What the query role sees on a pod schema it was never given: a qualified
#: name is refused (42501) and an unqualified one, looked up on a search_path
#: whose only schema it may not use, simply does not exist (42P01).
_ACCESS_SQLSTATES = frozenset({"42501", "42P01"})

QueryRows = tuple[list[dict[str, object]], int, bool]


def _is_access_error(exc: BaseException) -> bool:
    """Whether the database refused the role access, however it was wrapped.

    Planning maps its driver errors to domain errors before they get here, so
    the SQLSTATE is on the ``__cause__``, not on what was raised.
    """
    driver_error = exc if isinstance(exc, DBAPIError) else exc.__cause__
    if not isinstance(driver_error, DBAPIError):
        return False
    sqlstate = getattr(getattr(driver_error, "orig", None), "sqlstate", None)
    return sqlstate in _ACCESS_SQLSTATES


async def execute_readonly_query(
    schema_manager: DatastoreSchemaPort,
    pod_id: UUID,
    query: str,
    principal: RowPrincipal,
) -> QueryRows:
    """Run a pre-validated query; repair a legacy pod schema's access once.

    The role is ensured lazily rather than at boot, and a pod schema created
    before access was granted by construction is healed the first time a query
    finds it unreadable -- then the query runs again, exactly once. The heal is
    outside the failed transaction, which is already aborted, and only happens
    when the catalog confirms the role really lacks access, so a query naming a
    table that does not exist costs a catalog read, not a grant.
    """
    schema_name = schema_manager.get_schema_name(pod_id)
    await schema_manager.ensure_query_role(schema_name)
    try:
        return await _run(schema_manager, schema_name, query, principal)
    except (DBAPIError, DatastoreDomainError) as exc:
        if not _is_access_error(exc):
            raise
        if not await schema_manager.heal_query_role_access(schema_name):
            raise
    return await _run(schema_manager, schema_name, query, principal)


async def _run(
    schema_manager: DatastoreSchemaPort,
    schema_name: str,
    query: str,
    principal: RowPrincipal,
) -> QueryRows:
    max_rows = datastore_settings.datastore_query_max_rows
    query_role = pod_query_role_name(schema_name)
    async with schema_manager.session_factory() as session:
        await session.execute(text("SET TRANSACTION READ ONLY"))
        await session.execute(
            text("SELECT set_config('statement_timeout', :ms, true)"),
            {"ms": str(datastore_settings.datastore_query_statement_timeout_ms)},
        )
        # All SETs are transaction-local so nothing leaks back to the pool.
        await session.execute(text(f'SET LOCAL search_path TO "{schema_name}"'))

        # Always, and in full: both row policies fail closed, so a session
        # that named nobody would see no contact-owned row even as a member.
        await schema_manager.set_rls_context(session, principal)

        # Run the user's SQL as this pod's non-superuser, NOBYPASSRLS role, so
        # it holds no privilege of the app's own role, which owns the tables,
        # and no other pod's schema is reachable at all. Row policies bind
        # both roles (they are forced on the owner); only a superuser, such as
        # the e2e database's, passes them. Set after the RLS-context GUCs
        # above, which the policies read.
        await session.execute(text(f'SET LOCAL ROLE "{query_role}"'))

        await guard_query_plan(session, query, schema_name=schema_name)

        # Stream via a server-side cursor and pull at most max_rows + 1 so a
        # runaway result set never fully materializes in memory; the extra
        # row only tells us the result was truncated.
        result = await stream_verbatim(await session.connection(), query)
        rows: list[dict[str, object]] = []
        async for row in result:
            rows.append(dict(row._mapping))
            if len(rows) > max_rows:
                break
        await result.close()
        # The extra row is the only evidence the result was cut, and it
        # used to be dropped here -- so a caller was handed exactly
        # `max_rows` rows and a count equal to them, which reads as a
        # complete result. An agent then reports "you have 1000 orders"
        # to someone with forty thousand.
        truncated = len(rows) > max_rows
        if truncated:
            rows = rows[:max_rows]
        await verify_rls_context(session, principal)
        return rows, len(rows), truncated
