from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from uuid import UUID

from app.modules.datastore.domain.datastore_entities import (
    ColumnSchema,
    DatastoreDataType,
    DatastoreTableEntity,
)
from app.modules.datastore.domain.errors import DatastoreValidationError
from app.modules.datastore.domain.row_rules import RowRuleSet, table_rules
from app.modules.datastore.domain.row_security import RowPrincipal, row_role_keys
from app.modules.datastore.services.value_converter import ValueConverter


@dataclass(frozen=True, slots=True)
class TableHydration:
    """The two fields authorization would otherwise re-read the table for.

    ``_hydrate_resource`` short-circuits once a ``ResourceRef`` carries its
    visibility, so a caller that has just selected the table row can hand these
    over and skip a second read of it. They travel as a pair because hydration
    fills them as a pair — see ``ResourceRef.hydrated_table``.
    """

    visibility: str | None
    owner_user_id: UUID | None

    @classmethod
    def of(cls, table: DatastoreTableEntity) -> "TableHydration":
        return cls(visibility=table.visibility, owner_user_id=table.user_id)


@dataclass
class TableContext:
    """Resolved schema + operation flags for a single table's record ops.

    A lean data holder: table identity, the column schema, and the
    ``events_enabled`` flag. Authorization flows through the central ambient
    context (`get_current_context()`), never through this object. Record
    validation lives in ``RecordValidator``; value conversion in
    ``ValueConverter``.
    """

    pod_id: UUID
    table_id: UUID
    table_name: str
    schema_name: str
    columns: List[ColumnSchema]
    primary_key_column: str
    enable_rls: bool
    events_enabled: bool = False
    contact_owned: bool = False
    #: Who outside the pod is writing, when somebody is -- ``visitor:{session}``
    #: or ``contact:{id}``. The write still runs as the member who opened the
    #: table, or as the function a contact called; this is what its events say
    #: instead of naming either.
    outside_actor: str | None = None
    #: The contact a write to a contact-owned table is made for -- by a
    #: function they called -- so the row policy reads the session as them.
    for_contact: UUID | None = None
    #: Which rows each role sees and changes, and whether the table stores
    #: its own (``row_rules``) or keeps the defaults ``enable_rls`` implies.
    rules: RowRuleSet | None = None
    has_rules: bool = False
    owner_user_id: UUID | None = None
    _column_map: Dict[str, ColumnSchema] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        self._column_map = {col.name: col for col in self.columns}

    @classmethod
    def from_table_entity(
        cls,
        table: DatastoreTableEntity,
        schema_name: str,
        events_enabled: bool = False,
        outside_actor: str | None = None,
    ) -> "TableContext":
        return cls(
            pod_id=table.pod_id,
            table_id=table.id,
            table_name=table.table_name,
            schema_name=schema_name,
            columns=table.columns,
            primary_key_column=table.primary_key_column,
            enable_rls=table.enable_rls,
            events_enabled=events_enabled,
            contact_owned=table.contact_owned,
            outside_actor=outside_actor,
            rules=table_rules(table),
            has_rules=table.access is not None,
            owner_user_id=table.user_id,
        )

    @property
    def row_rules(self) -> RowRuleSet:
        return self.rules or RowRuleSet.default(enable_rls=self.enable_rls)

    def own_rows_sql(self, alias: str = "") -> str:
        """The rows a person reads as theirs in ``OWN`` mode: those they own,
        and those a people column names them in. Binds ``:current_user_id``."""
        prefix = f"{alias}." if alias else ""
        names = ["user_id", *self.row_rules.people_columns]
        return (
            "("
            + " OR ".join(f'{prefix}"{name}" = :current_user_id' for name in names)
            + ")"
        )

    def row_principal(
        self, user_id: UUID | None, *, is_pod_admin: bool = False
    ) -> RowPrincipal | None:
        """Who a record read or write names to this table's row policy, if any.

        Both policies are forced on the table's owner and fail closed, so a
        session that names nobody is refused every write and matches no row.
        A per-user table names the member and whether they administer the pod.
        A contact-owned one names the contact the work is for, or else the
        member, whose audience sees every contact's rows.
        """
        roles = ambient_role_keys()
        if self.enable_rls:
            return RowPrincipal.for_user(
                user_id, is_pod_admin=is_pod_admin, role_keys=roles
            )
        if not self.contact_owned:
            return None
        if self.for_contact is not None:
            return RowPrincipal.contact(self.for_contact)
        return RowPrincipal.for_user(
            user_id, is_pod_admin=is_pod_admin, role_keys=roles
        )

    def get_column(self, name: str) -> Optional[ColumnSchema]:
        return self._column_map.get(name)

    def get_primary_key_schema(self) -> ColumnSchema:
        col = self._column_map.get(self.primary_key_column)
        if col:
            return col

        if self.primary_key_column == "id":
            return ColumnSchema(
                name="id",
                type=DatastoreDataType.UUID,
                required=True,
                unique=True,
                auto=True,
                default="gen_random_uuid()",
            )

        raise DatastoreValidationError(
            f"Primary key column '{self.primary_key_column}' not found in schema"
        )

    def parse_primary_key(self, value: Any) -> int | str | UUID:
        pk_col = self.get_primary_key_schema()
        try:
            return ValueConverter.parse_primary_key(value, pk_col)
        except ValueError as exc:
            raise DatastoreValidationError(str(exc)) from exc


def ambient_role_keys() -> tuple[str, ...]:
    """The caller's roles, for a table with row rules. Authorization travels
    in the ambient context, not in this object."""
    from app.core.authorization.current import get_current_context

    ctx = get_current_context()
    return row_role_keys(ctx) if ctx is not None else ()
