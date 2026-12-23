"""The role record reads and writes run as when the app's own role skips policies.

Row policies bind the owner of a table (they are forced), but never a
superuser, nor a role with ``BYPASSRLS``. Desktop, ``lemma-stack`` and the
compose deployment all connect as ``postgres``, so on them a policy alone
decides nothing: every row a rule hides came back from the records API.

So a session on such a connection takes on a role of its own for the
transaction. It is granted *membership* in the connecting role, which is
exactly the difference wanted: privileges on objects are inherited, so it can
read and write whatever the app can, while ``SUPERUSER`` and ``BYPASSRLS`` are
attributes, which never are. Nothing is granted per pod or per table, so pods
that already exist need nothing.

A deployment whose role is bound by policies already -- production's -- has no
such role and pays one probe per process.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from app.core.infrastructure.db.transient_errors import raise_if_database_unavailable
from app.core.log.log import get_logger
from app.modules.datastore.infrastructure.query_role import query_role_name
from app.modules.datastore.infrastructure.sql_identifiers import (
    MAX_IDENTIFIER_BYTES,
    sanitize_identifier,
)

logger = get_logger(__name__)

_SUFFIX = "_rows"

_PROBE_SQL = text(
    "SELECT me.rolsuper OR me.rolbypassrls AS skips, "
    "EXISTS (SELECT 1 FROM pg_auth_members m "
    "JOIN pg_roles r ON r.oid = m.roleid AND r.rolname = session_user "
    "JOIN pg_roles g ON g.oid = m.member AND g.rolname = :role) AS ready "
    "FROM pg_roles me WHERE me.rolname = session_user"
)


@dataclass(frozen=True, slots=True)
class RowRole:
    """What a session must do for policies to hold."""

    #: The role to take on; ``None`` when the connection's own is bound.
    name: str | None
    #: Whether policies decide at all here.
    enforced: bool


#: Per database server and login, once the role is there. Not a data cache:
#: whether a login skips policies is a property of the deployment, and the role
#: is never dropped.
_known: dict[str, RowRole] = {}  # memory: bounded one entry per datastore login


def row_role_name() -> str:
    room = MAX_IDENTIFIER_BYTES - len(_SUFFIX)
    base = query_role_name().encode("utf-8")[:room].decode("utf-8", "ignore")
    return sanitize_identifier(f"{base}{_SUFFIX}")


async def row_role(conn: AsyncSession | AsyncConnection) -> RowRole:
    """The role this connection's row-scoped transactions run as.

    Only looked up. Where the login skips policies and the role is not there,
    no table has rules yet (``ensure_row_role`` makes it with the first), and
    per-user tables filter in SQL as they always did.
    """
    key = _server_and_login(conn)
    known = _known.get(key)
    if known is not None:
        return known
    name = row_role_name()
    skips, ready = (await conn.execute(_PROBE_SQL, {"role": name})).one()
    if skips and not ready:
        return RowRole(name=None, enforced=False)
    found = RowRole(name=name if skips else None, enforced=True)
    _known[key] = found
    return found


async def ensure_row_role(conn: AsyncConnection) -> bool:
    """Make the role in ``conn``'s transaction if this login needs one; whether
    policies hold here once it commits.

    Called where a table is given rules, so none is ever stored without the
    role that keeps it, and at startup, for a database restored without its
    roles.
    """
    if (await row_role(conn)).enforced:
        return True
    name = row_role_name()
    try:
        async with conn.begin_nested():
            # Several processes start at once; the loser finds it made.
            await conn.execute(
                text("SELECT pg_advisory_xact_lock(hashtext('lemma.row_role'))")
            )
            exists = await conn.scalar(
                text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": name}
            )
            if exists is None:
                await conn.execute(
                    text(f'CREATE ROLE "{name}" NOLOGIN NOSUPERUSER NOBYPASSRLS')
                )
            # Its own name, quoted: a login may be called anything.
            login = await conn.scalar(text("SELECT quote_ident(current_user)"))
            await conn.execute(text(f'GRANT {login} TO "{name}"'))
    except DBAPIError as exc:
        raise_if_database_unavailable(exc)
        logger.error("datastore.row_role.provision.failed", exc_info=True)
        return False
    return True


def _server_and_login(conn: AsyncSession | AsyncConnection) -> str:
    bind = conn.get_bind() if isinstance(conn, AsyncSession) else conn.engine
    url = bind.url
    return f"{url.username}@{url.host}:{url.port}/{url.query}"


__all__ = ["RowRole", "ensure_row_role", "row_role", "row_role_name"]
