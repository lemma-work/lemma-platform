"""Running SQL that holds text we did not write, exactly as it was written.

That is a person's own query, and the DDL carrying a column's default, options
or expression, none of which can be bind parameters.

``text()`` is for our own statements. It looks for placeholders everywhere in
the string, inside literals too: ``' :word'`` and ``'%(word)s'`` fail for want of
a value, and a backslash before a colon is dropped. Escaping the colons answers
only the first and the last, and the middle one has no escape. So these hand
the string to the driver without SQLAlchemy reading it at all.
"""

from __future__ import annotations

from sqlalchemy import Connection, CursorResult
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncResult

type Row = tuple[object, ...]


async def execute_verbatim(conn: AsyncConnection, sql: str) -> CursorResult[Row]:
    return await conn.exec_driver_sql(sql)


async def stream_verbatim(conn: AsyncConnection, sql: str) -> AsyncResult[Row]:
    """The same, over a server-side cursor, so rows are fetched as they are read.

    ``AsyncConnection.stream`` takes only a compiled statement and its
    ``exec_driver_sql`` refuses a server-side cursor, so this does what
    ``stream`` does inside: run it on the sync connection and wrap the result.
    """

    def _open_cursor(sync_conn: Connection) -> CursorResult[Row]:
        return sync_conn.exec_driver_sql(
            sql, execution_options={"stream_results": True}
        )

    return AsyncResult(await conn.run_sync(_open_cursor))
