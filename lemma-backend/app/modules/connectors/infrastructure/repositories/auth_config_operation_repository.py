"""Storage for operations discovered against one install.

Re-discovery is an upsert followed by a scoped delete, in one transaction. The
obvious alternative -- delete everything for the install, then insert the new
set -- loses the entire operation list the moment one insert fails, because the
delete has already happened. That is not hypothetical: two tools whose names
normalize to the same slug collide on the unique index, and the install is left
with nothing.
"""

from __future__ import annotations

import re
from typing import Any, Sequence
from uuid import UUID, uuid7

from sqlalchemy import case, delete, desc, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from app.modules.connectors.domain.connector_operation import InstallOperationEntity
from app.modules.connectors.domain.operation_access import classify_operation_access
from app.modules.connectors.infrastructure.models.auth_config_operation import (
    AuthConfigOperation,
)
from app.modules.connectors.infrastructure.models.connector_operation import (
    ConnectorOperation,
)


def _query_words(query: str | None) -> list[str]:
    """A search query as the words it is matched by: identifiers split on
    ``_ - /``, lowercased, one-letter words dropped.

    A query made only of one-letter words (``%``, ``a``) is still a query: it
    is matched as itself rather than dropped, which would list everything.
    """
    if not query or not query.strip():
        return []
    words = re.sub(r"[-_/\\]+", " ", query).lower().split()
    kept = list(dict.fromkeys(word for word in words if len(word) >= 2))
    return kept or [query.strip().lower()]


class AuthConfigOperationRepository:
    def __init__(self, session):
        self.session = session

    async def list_by_auth_config(
        self,
        auth_config_id: UUID,
        *,
        search_query: str | None = None,
        limit: int | None = None,
    ) -> Sequence[InstallOperationEntity]:
        """The install's operations; with a query, those matching any of its
        words, best first.

        The query used to be matched as one substring, so only a phrase that
        appeared verbatim in a name or description found anything. An agent
        asks in words ("credit card accounts for a user"), not in the
        server's identifiers (``get_credit_card_accounts_by_user``), and got
        an empty list for most of what it asked -- while the catalog twin,
        searching Composio and package operations, matched word by word.
        Ranking is in SQL so `limit` keeps the best matches, not the first
        names alphabetically.
        """
        stmt = select(AuthConfigOperation).where(
            AuthConfigOperation.auth_config_id == auth_config_id
        )
        words = _query_words(search_query)
        if words:
            name_text = func.replace(
                func.lower(
                    func.concat_ws(
                        " ",
                        AuthConfigOperation.name,
                        AuthConfigOperation.provider_operation_name,
                        AuthConfigOperation.display_name,
                    )
                ),
                "_",
                " ",
            )
            body_text = func.lower(
                func.concat_ws(
                    " ",
                    AuthConfigOperation.description,
                    AuthConfigOperation.search_document,
                )
            )
            in_name = [name_text.contains(word, autoescape=True) for word in words]
            in_body = [body_text.contains(word, autoescape=True) for word in words]
            score = sum(
                (
                    case((hit, weight), else_=0)
                    for hits, weight in ((in_name, 2), (in_body, 1))
                    for hit in hits
                ),
                start=case(
                    (name_text.contains(" ".join(words), autoescape=True), 4), else_=0
                ),
            )
            stmt = stmt.where(or_(*in_name, *in_body)).order_by(
                desc(score), AuthConfigOperation.name.asc()
            )
        else:
            stmt = stmt.order_by(AuthConfigOperation.name.asc())
        if limit is not None:
            stmt = stmt.limit(limit)
        result = await self.session.execute(stmt)
        return [row.to_entity() for row in result.scalars().all()]

    async def list_by_auth_config_and_names(
        self,
        auth_config_id: UUID,
        names: Sequence[str],
    ) -> list[InstallOperationEntity]:
        """The named operations this install discovered; see the catalog twin."""
        normalized = {name.strip().lower() for name in names if name and name.strip()}
        if not normalized:
            return []
        result = await self.session.execute(
            select(AuthConfigOperation).where(
                AuthConfigOperation.auth_config_id == auth_config_id,
                or_(
                    func.lower(AuthConfigOperation.name).in_(normalized),
                    func.lower(
                        func.coalesce(AuthConfigOperation.provider_operation_name, "")
                    ).in_(normalized),
                ),
            )
        )
        return [row.to_entity() for row in result.scalars().all()]

    async def count_with_catalog_overlap(
        self,
        auth_config_id: UUID,
        *,
        connector_id: str,
        kind: str | None = None,
    ) -> tuple[int, int]:
        """How many operations this install discovered, and how many the catalog also has.

        Returns ``(discovered, shadowed)``. The caller adds the first and
        subtracts the second, because an install's own operation and a catalog
        one of the same name are the same operation listed once.

        Both numbers used to be arrived at by listing: the install's rows to
        take a ``len()``, and the *whole catalog* for the connector to lowercase
        its names into a set. Two full reads of the two largest tables in this
        module, JSONB request and response schemas included, to produce two
        integers -- on the path the agent's cross-install search fans out over
        every install in the organization.

        One statement, because the second number is a property of the two sets
        together and asking for it separately is what made it expensive. The
        ``lower()`` on both sides is the comparison the Python did, kept
        verbatim rather than swapped for a case-sensitive join that would report
        a different overlap.
        """
        shadowing_names = select(func.lower(ConnectorOperation.name)).where(
            ConnectorOperation.connector_id == connector_id
        )
        if kind is not None:
            shadowing_names = shadowing_names.where(ConnectorOperation.kind == kind)
        statement = select(
            func.count(),
            func.count().filter(
                func.lower(AuthConfigOperation.name).in_(shadowing_names)
            ),
        ).where(AuthConfigOperation.auth_config_id == auth_config_id)
        discovered, shadowed = (await self.session.execute(statement)).one()
        return int(discovered), int(shadowed)

    async def get_by_auth_config_and_name(
        self, auth_config_id: UUID, name: str
    ) -> InstallOperationEntity | None:
        stmt = select(AuthConfigOperation).where(
            AuthConfigOperation.auth_config_id == auth_config_id,
            func.lower(AuthConfigOperation.name) == name.strip().lower(),
        )
        result = await self.session.execute(stmt)
        row = result.scalars().first()
        return row.to_entity() if row else None

    async def replace_for_auth_config(
        self,
        *,
        auth_config_id: UUID,
        organization_id: UUID,
        operations: list[dict[str, Any]],
    ) -> int:
        """Make the stored set match ``operations`` exactly, atomically.

        Upsert first, then delete whatever is no longer present. Ordered that
        way on purpose: if anything fails, the transaction rolls back and the
        install keeps the operation set it had, rather than being left empty.
        """
        if operations:
            rows = [
                {
                    "id": uuid7(),
                    "auth_config_id": auth_config_id,
                    "organization_id": organization_id,
                    "name": op["name"],
                    "provider_operation_name": op.get("provider_operation_name"),
                    "display_name": op.get("display_name"),
                    "description": op.get("description"),
                    "search_document": op.get("search_document"),
                    "input_schema": op.get("input_schema"),
                    "output_schema": op.get("output_schema"),
                    "execution": op["execution"],
                    "access": op.get("access")
                    or classify_operation_access(None, op["execution"]),
                    "created_at": func.now(),
                    "updated_at": func.now(),
                }
                for op in operations
            ]
            statement = insert(AuthConfigOperation).values(rows)
            await self.session.execute(
                statement.on_conflict_do_update(
                    index_elements=["auth_config_id", "name"],
                    set_={
                        "provider_operation_name": statement.excluded.provider_operation_name,
                        "display_name": statement.excluded.display_name,
                        "description": statement.excluded.description,
                        "search_document": statement.excluded.search_document,
                        "input_schema": statement.excluded.input_schema,
                        "output_schema": statement.excluded.output_schema,
                        "execution": statement.excluded.execution,
                        "access": statement.excluded.access,
                        "updated_at": func.now(),
                    },
                )
            )

        keep = [op["name"] for op in operations]
        removal = delete(AuthConfigOperation).where(
            AuthConfigOperation.auth_config_id == auth_config_id
        )
        if keep:
            removal = removal.where(AuthConfigOperation.name.not_in(keep))
        await self.session.execute(removal)
        return len(operations)

    async def delete_by_auth_config(self, auth_config_id: UUID) -> int:
        result = await self.session.execute(
            delete(AuthConfigOperation).where(
                AuthConfigOperation.auth_config_id == auth_config_id
            )
        )
        return int(result.rowcount or 0)
