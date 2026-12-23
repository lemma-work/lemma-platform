from typing import List
from uuid import UUID
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession
from app.modules.datastore.infrastructure import pod_schema_memo
from app.core.bounded import BoundedSet
from app.modules.datastore.domain.datastore_entities import (
    ColumnSchema,
    DatastoreDataType,
    validate_computed_expression,
)
from app.modules.datastore.domain.errors import DatastoreValidationError
from app.modules.datastore.domain.numbered_columns import sequence_backed
from app.modules.datastore.infrastructure.session import (
    close_datastore_engine,
    get_datastore_engine,
    get_datastore_session_maker,
)
from app.modules.datastore.infrastructure.pod_schema_migrations import (
    migrate_pod_schema,
)
from app.modules.datastore.infrastructure.pod_schema_catalog import (
    bootstrap_pod_schema,
    drop_pod_schema,
    lock_schema_bootstrap,
)
from app.modules.datastore.domain.column_changes import ColumnChange
from app.modules.datastore.infrastructure.column_constraints import replace_column_check
from app.modules.datastore.infrastructure.query_role import QueryRoleGrants
from app.modules.datastore.infrastructure.record_indexes import (
    create_numbered_indexes,
    ensure_record_index,
    rebuild_record_index,
    record_index_sql,
)
from app.modules.datastore.infrastructure.sql_identifiers import (
    map_datastore_db_error,
    quote_sql_literal,
    sanitize_identifier,
)
from app.core.log.log import get_logger
from app.modules.datastore.domain.row_security import RowPrincipal
from app.modules.datastore.infrastructure.rls_context import apply_row_principal
from app.modules.datastore.infrastructure.row_role import row_role

logger = get_logger(__name__)


class SchemaManager:
    """Manages physical database operations for datastores with RLS support."""

    def __init__(self, engine=None, session_factory=None):
        self._owns_engine = engine is not None
        self._engine = engine or get_datastore_engine()
        self.session_factory = session_factory or get_datastore_session_maker()
        self._query_role = QueryRoleGrants(self._engine)
        # Bounded: this manager is a process-wide singleton, so an unbounded
        # memo holds one entry per (pod schema, table) ever touched. Re-ensuring
        # an index is idempotent, so an evicted entry costs a round trip.
        self._ensured_record_indexes: BoundedSet[tuple[str, str]] = BoundedSet(
            4096, name="datastore.ensured_record_indexes"
        )

    async def ensure_query_role(self, schema_name: str) -> bool:
        """The pod's own query role; best-effort, see ``QueryRoleGrants``."""
        return await self._query_role.try_ensure_role(schema_name)

    async def heal_query_role_access(self, schema_name: str) -> bool:
        """Grant a legacy pod schema's missing access if it is missing.

        Two catalog reads when nothing is missing, which is the common answer:
        the query that led here usually named a table that does not exist.
        """
        if not await self._query_role.missing_access(schema_name):
            return False
        return await self._query_role.heal_schema(schema_name)

    def _get_schema_name(self, pod_id: UUID) -> str:
        return f"pod_{str(pod_id).replace('-', '_')}"

    def get_schema_name(self, pod_id: UUID) -> str:
        return self._get_schema_name(pod_id)

    def _sanitize_identifier(self, identifier: str) -> str:
        return sanitize_identifier(identifier)

    def _get_postgres_type(self, column: ColumnSchema) -> str:
        if column.computed:
            raise DatastoreValidationError(
                "Computed columns do not have a direct PostgreSQL type"
            )

        type_mapping = {
            DatastoreDataType.TEXT: "TEXT"
            if not column.max_length
            else f"VARCHAR({column.max_length})",
            DatastoreDataType.FILE_PATH: "TEXT"
            if not column.max_length
            else f"VARCHAR({column.max_length})",
            DatastoreDataType.INTEGER: "INTEGER",
            DatastoreDataType.FLOAT: "NUMERIC",
            DatastoreDataType.BOOLEAN: "BOOLEAN",
            DatastoreDataType.DATE: "DATE",
            DatastoreDataType.DATETIME: "TIMESTAMP WITH TIME ZONE",
            DatastoreDataType.JSON: "JSONB",
            DatastoreDataType.UUID: "UUID",
            DatastoreDataType.USER: "UUID",
            DatastoreDataType.SERIAL: "SERIAL",
            DatastoreDataType.ENUM: "TEXT",
            DatastoreDataType.VECTOR: "TEXT",
        }
        pg_type = type_mapping.get(column.type)
        if pg_type is None:
            raise DatastoreValidationError(f"Unsupported column type: {column.type}")
        return pg_type

    def _get_postgres_type_for_computed(self, column: ColumnSchema) -> str:
        type_mapping = {
            DatastoreDataType.TEXT: "TEXT",
            DatastoreDataType.FILE_PATH: "TEXT",
            DatastoreDataType.INTEGER: "INTEGER",
            DatastoreDataType.FLOAT: "NUMERIC",
            DatastoreDataType.BOOLEAN: "BOOLEAN",
            DatastoreDataType.DATE: "DATE",
            DatastoreDataType.DATETIME: "TIMESTAMP WITH TIME ZONE",
            DatastoreDataType.JSON: "JSONB",
            DatastoreDataType.UUID: "UUID",
            DatastoreDataType.USER: "UUID",
        }
        return type_mapping.get(column.type, "TEXT")

    def _enum_check_clause(self, column: ColumnSchema) -> str:
        """Build a CHECK constraint enforcing ENUM options at the DB level."""
        if column.type != DatastoreDataType.ENUM or not column.options:
            return ""
        options_sql = ", ".join(quote_sql_literal(option) for option in column.options)
        return f' CHECK ("{column.name}" IN ({options_sql}))'

    def _column_definition(self, schema_name: str, column: ColumnSchema) -> str:
        """One stored column's DDL, the same for a new table and an added column.

        A sequence-backed column is bare ``SERIAL``: PostgreSQL makes it NOT
        NULL with its own DEFAULT, so a NULL clause contradicts it and a
        DEFAULT would replace the sequence.
        """
        if sequence_backed(column):
            col_def = f'"{column.name}" SERIAL'
        elif column.auto and column.type in {
            DatastoreDataType.UUID,
            DatastoreDataType.USER,
        }:
            col_def = f'"{column.name}" UUID NOT NULL DEFAULT gen_random_uuid()'
        else:
            col_def = f'"{column.name}" {self._get_postgres_type(column)}'
            col_def += " NOT NULL" if column.required else " NULL"
            if column.default is not None:
                col_def += f" DEFAULT {quote_sql_literal(column.default)}"
        if column.unique:
            col_def += " UNIQUE"
        col_def += self._enum_check_clause(column)
        return col_def + self._build_foreign_key_clause(schema_name, column)

    def _build_foreign_key_clause(self, schema_name: str, column: ColumnSchema) -> str:
        if column.foreign_key is None:
            return ""

        reference = column.foreign_key.references.strip()
        parts = reference.split(".")
        if len(parts) != 2:
            raise DatastoreValidationError(
                "Foreign key references must use the format 'table.column'"
            )

        referenced_table, referenced_column = parts
        self._sanitize_identifier(referenced_table)
        self._sanitize_identifier(referenced_column)
        return (
            f' REFERENCES "{schema_name}"."{referenced_table}"("{referenced_column}")'
        )

    def _map_db_error(
        self,
        *,
        operation: str,
        exc: Exception,
        table_name: str | None = None,
        column_name: str | None = None,
        columns: list | None = None,
    ) -> Exception:
        return map_datastore_db_error(
            operation=operation,
            exc=exc,
            table_name=table_name,
            column_name=column_name,
            columns=columns,
        )

    @staticmethod
    async def _lock_schema_bootstrap(conn, schema_name: str) -> None:
        """Kept on the class: the record indexes take their lock from here,
        and the search service's own copy of the key is tested against it."""
        await lock_schema_bootstrap(conn, schema_name)

    async def create_datastore_schema(self, pod_id: UUID) -> None:
        schema_name = self._get_schema_name(pod_id)
        async with self._engine.begin() as conn:
            await bootstrap_pod_schema(conn, schema_name, grant=True)

    async def migrate_search_tables(self, pod_id: UUID) -> int:
        """Bring the pod's search tables to the latest version; see ``pod_schema_migrations``."""
        return await migrate_pod_schema(self._engine, self._get_schema_name(pod_id))

    async def datastore_schema_exists(self, pod_id: UUID) -> bool:
        schema_name = self._get_schema_name(pod_id)
        async with self._engine.connect() as conn:
            result = await conn.scalar(
                text(
                    "SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = :name)"
                ),
                {"name": schema_name},
            )
        return bool(result)

    async def drop_datastore_schema(self, pod_id: UUID) -> None:
        schema_name = self._get_schema_name(pod_id)
        async with self._engine.begin() as conn:
            await drop_pod_schema(conn, schema_name)
        logger.debug(
            "datastore.schema_manager.dropped_schema_pod.observed", pod_id=pod_id
        )
        pod_schema_memo.forget(schema_name)

    async def create_table(
        self,
        pod_id: UUID,
        table_name: str,
        primary_key_column: str,
        columns: List[ColumnSchema],
        enable_rls: bool = True,
    ) -> None:
        schema_name = self._get_schema_name(pod_id)
        self._sanitize_identifier(table_name)
        self._sanitize_identifier(primary_key_column)

        column_defs = []
        pk_col = next((c for c in columns if c.name == primary_key_column), None)

        if pk_col:
            self._sanitize_identifier(pk_col.name)
            col_type = (
                "SERIAL" if sequence_backed(pk_col) else self._get_postgres_type(pk_col)
            )

            col_def = f'"{pk_col.name}" {col_type} PRIMARY KEY'
            if pk_col.type in {DatastoreDataType.UUID, DatastoreDataType.USER}:
                col_def += " DEFAULT gen_random_uuid()"
            col_def += self._build_foreign_key_clause(schema_name, pk_col)
            column_defs.append(col_def)
        elif primary_key_column == "id":
            column_defs.append(
                f'"{primary_key_column}" UUID PRIMARY KEY DEFAULT gen_random_uuid()'
            )
        else:
            raise DatastoreValidationError(
                f"Primary key column '{primary_key_column}' not found"
            )

        auto_columns = ["created_at", "updated_at"]
        if enable_rls:
            auto_columns.append("user_id")

        added_columns = {primary_key_column}
        for auto_col in auto_columns:
            if auto_col in added_columns:
                continue
            if auto_col in ["created_at", "updated_at"]:
                column_defs.append(
                    f'"{auto_col}" TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP'
                )
            else:
                column_defs.append(f'"{auto_col}" UUID')
            added_columns.add(auto_col)

        computed_columns = []
        for col in columns:
            if col.name == primary_key_column or col.name in auto_columns:
                continue
            if col.computed:
                computed_columns.append(col)
                continue

            self._sanitize_identifier(col.name)
            column_defs.append(self._column_definition(schema_name, col))

        create_table_sql = (
            f'CREATE TABLE "{schema_name}"."{table_name}" ({", ".join(column_defs)})'
        )

        try:
            async with self._engine.begin() as conn:
                await bootstrap_pod_schema(conn, schema_name, grant=True)
                await conn.execute(text(create_table_sql))

                if enable_rls:
                    await conn.execute(
                        text(
                            f'ALTER TABLE "{schema_name}"."{table_name}" ENABLE ROW LEVEL SECURITY'
                        )
                    )
                    await conn.execute(
                        text(
                            f'ALTER TABLE "{schema_name}"."{table_name}" FORCE ROW LEVEL SECURITY'
                        )
                    )
                    await conn.execute(
                        text(self._user_isolation_policy_sql(schema_name, table_name))
                    )

                index_sql = record_index_sql(
                    schema_name,
                    table_name,
                    primary_key_column=primary_key_column,
                    has_created_at="created_at" in added_columns,
                    enable_rls=enable_rls,
                )
                if index_sql:
                    await conn.execute(text(index_sql))
                await create_numbered_indexes(conn, schema_name, table_name, columns)

                known_column_names = {c.name for c in columns}
                known_column_names.update(added_columns)
                for col in computed_columns:
                    self._sanitize_identifier(col.name)
                    validate_computed_expression(col.expression, known_column_names)
                    col_type = self._get_postgres_type_for_computed(col)
                    await conn.execute(
                        text(
                            f'ALTER TABLE "{schema_name}"."{table_name}" ADD COLUMN "{col.name}" {col_type} GENERATED ALWAYS AS ({col.expression}) STORED'
                        )
                    )
        except DBAPIError as exc:
            raise self._map_db_error(
                operation=f"create table '{table_name}'",
                exc=exc,
                table_name=table_name,
            ) from exc

    async def drop_table(self, pod_id: UUID, table_name: str) -> None:
        schema_name = self._get_schema_name(pod_id)
        self._sanitize_identifier(table_name)
        try:
            async with self._engine.begin() as conn:
                await conn.execute(
                    text(f'DROP TABLE IF EXISTS "{schema_name}"."{table_name}" CASCADE')
                )
        except DBAPIError as exc:
            raise self._map_db_error(
                operation=f"drop table '{table_name}'",
                exc=exc,
                table_name=table_name,
            ) from exc

    async def add_column(
        self,
        pod_id: UUID,
        table_name: str,
        column: ColumnSchema,
        known_columns: set[str] | None = None,
    ) -> None:
        schema_name = self._get_schema_name(pod_id)
        self._sanitize_identifier(table_name)
        self._sanitize_identifier(column.name)

        if column.computed:
            # The new column may reference its siblings; include itself too.
            allowed = set(known_columns or set())
            allowed.add(column.name)
            validate_computed_expression(column.expression, allowed)
            col_type = self._get_postgres_type_for_computed(column)
            col_def = f'"{column.name}" {col_type} GENERATED ALWAYS AS ({column.expression}) STORED'
        else:
            col_def = self._column_definition(schema_name, column)

        try:
            async with self._engine.begin() as conn:
                await conn.execute(
                    text(
                        f'ALTER TABLE "{schema_name}"."{table_name}" ADD COLUMN {col_def}'
                    )
                )
                await create_numbered_indexes(conn, schema_name, table_name, [column])
        except DBAPIError as exc:
            raise self._map_db_error(
                operation=f"add column '{column.name}'",
                exc=exc,
                table_name=table_name,
                column_name=column.name,
                columns=[column],
            ) from exc

    async def drop_column(
        self, pod_id: UUID, table_name: str, column_name: str
    ) -> None:
        schema_name = self._get_schema_name(pod_id)
        self._sanitize_identifier(table_name)
        self._sanitize_identifier(column_name)
        try:
            async with self._engine.begin() as conn:
                # IF EXISTS so the metadata stays authoritative: the column is
                # already gone from the declared schema by the time this runs,
                # and `TableService.remove_column` refuses a column the
                # metadata does not list — so the only way here with no
                # physical column is a table whose metadata over-reports, which
                # is exactly the state this call has to be able to clear.
                await conn.execute(
                    text(
                        f'ALTER TABLE "{schema_name}"."{table_name}" '
                        f'DROP COLUMN IF EXISTS "{column_name}"'
                    )
                )
        except DBAPIError as exc:
            raise self._map_db_error(
                operation=f"drop column '{column_name}'",
                exc=exc,
                table_name=table_name,
                column_name=column_name,
            ) from exc

    async def change_column_constraints(
        self, pod_id: UUID, table_name: str, change: ColumnChange
    ) -> None:
        """Make the database enforce ``change``; see ``column_constraints``."""
        column = change.column
        self._sanitize_identifier(table_name)
        self._sanitize_identifier(column.name)
        relation = f'"{self._get_schema_name(pod_id)}"."{table_name}"'
        check = self._enum_check_clause(column) if change.options_widened else None
        try:
            await replace_column_check(
                self._engine,
                relation,
                column,
                check,
                drop_foreign_key=change.foreign_key_dropped,
            )
        except DBAPIError as exc:
            raise self._map_db_error(
                operation=f"change the options of column '{column.name}'",
                exc=exc,
                table_name=table_name,
                column_name=column.name,
                columns=[column],
            ) from exc

    def _user_isolation_policy_sql(self, schema_name: str, table_name: str) -> str:
        """The per-user row-isolation policy shared by table create and the RLS
        toggle: a row is visible/writable to pod admins or to its ``user_id``
        owner, both read off the session-local RLS context."""
        policy_name = f"{table_name}_user_isolation"
        return (
            f'CREATE POLICY "{policy_name}" ON "{schema_name}"."{table_name}" '
            "USING ("
            "NULLIF(current_setting('app.current_user_is_pod_admin', TRUE), '')::BOOLEAN "
            "OR user_id = NULLIF(current_setting('app.current_user_id', TRUE), '')::UUID"
            ") "
            "WITH CHECK ("
            "NULLIF(current_setting('app.current_user_is_pod_admin', TRUE), '')::BOOLEAN "
            "OR user_id = NULLIF(current_setting('app.current_user_id', TRUE), '')::UUID"
            ")"
        )

    async def set_table_rls(
        self,
        pod_id: UUID,
        table_name: str,
        enable: bool,
    ) -> None:
        """Enable or disable per-user row-level security on an existing table.

        Only permitted on an empty table: enabling RLS makes every row require a
        ``user_id`` owner, so existing rows would have ambiguous ownership.
        Enabling materializes the ``user_id`` column (if absent) and installs the
        isolation policy; disabling drops the policy and turns RLS off, leaving
        the now-unused ``user_id`` column in place.
        """
        schema_name = self._get_schema_name(pod_id)
        self._sanitize_identifier(table_name)
        policy_name = f"{table_name}_user_isolation"
        try:
            async with self._engine.begin() as conn:
                # Counted as a reader that passes every row policy. A deployment's
                # role owns the table under FORCE row security, so a count that
                # names no principal matches nothing, and disabling isolation
                # would pass the emptiness check on a table full of rows.
                await apply_row_principal(conn, RowPrincipal.every_row())
                count = await conn.execute(
                    text(f'SELECT COUNT(*) FROM "{schema_name}"."{table_name}"')
                )
                if (count.scalar() or 0) > 0:
                    raise DatastoreValidationError(
                        "Row-level security can only be toggled on an empty table. "
                        "Export and clear the table's rows first."
                    )
                if enable:
                    await conn.execute(
                        text(
                            f'ALTER TABLE "{schema_name}"."{table_name}" '
                            'ADD COLUMN IF NOT EXISTS "user_id" UUID'
                        )
                    )
                    await conn.execute(
                        text(
                            f'ALTER TABLE "{schema_name}"."{table_name}" ENABLE ROW LEVEL SECURITY'
                        )
                    )
                    await conn.execute(
                        text(
                            f'ALTER TABLE "{schema_name}"."{table_name}" FORCE ROW LEVEL SECURITY'
                        )
                    )
                    await conn.execute(
                        text(
                            f'DROP POLICY IF EXISTS "{policy_name}" '
                            f'ON "{schema_name}"."{table_name}"'
                        )
                    )
                    await conn.execute(
                        text(self._user_isolation_policy_sql(schema_name, table_name))
                    )
                else:
                    await conn.execute(
                        text(
                            f'DROP POLICY IF EXISTS "{policy_name}" '
                            f'ON "{schema_name}"."{table_name}"'
                        )
                    )
                    await conn.execute(
                        text(
                            f'ALTER TABLE "{schema_name}"."{table_name}" NO FORCE ROW LEVEL SECURITY'
                        )
                    )
                    await conn.execute(
                        text(
                            f'ALTER TABLE "{schema_name}"."{table_name}" DISABLE ROW LEVEL SECURITY'
                        )
                    )
                await rebuild_record_index(
                    conn, schema_name, table_name, enable_rls=enable
                )
        except DBAPIError as exc:
            raise self._map_db_error(
                operation=f"toggle RLS on table '{table_name}'",
                exc=exc,
                table_name=table_name,
            ) from exc

    async def ensure_record_index(
        self,
        schema_name: str,
        table_name: str,
        *,
        primary_key_column: str,
        has_created_at: bool,
        enable_rls: bool,
    ) -> None:
        """Create the listing index for a table that predates it."""
        await ensure_record_index(
            self._engine,
            schema_name,
            table_name,
            primary_key_column=primary_key_column,
            has_created_at=has_created_at,
            enable_rls=enable_rls,
            lock=self._lock_schema_bootstrap,
            memo=self._ensured_record_indexes,
        )

    async def apply_row_rules(self, pod_id: UUID, table_name: str, rules, owner):
        """Put ``rules`` in force on a table; see ``row_rules_apply``."""
        from app.modules.datastore.infrastructure.row_rules_apply import apply_row_rules

        self._sanitize_identifier(table_name)
        schema = self._get_schema_name(pod_id)
        await apply_row_rules(self._engine, schema, table_name, rules, owner=owner)

    async def set_rls_context(
        self, session: AsyncSession, principal: RowPrincipal
    ) -> None:
        """Name who this session reads as, under a role the policies bind."""
        role = await row_role(session)
        await apply_row_principal(session, principal, as_role=role.name)

    async def close(self) -> None:
        if self._owns_engine:
            await self._engine.dispose()
            return
        await close_datastore_engine()
