"""A workload's grant on a table the pod does not have yet: held, not refused.

A grant row names its table by id, so a grant on a table nobody has made yet
cannot be written. A bundle meets that whenever it grants a function or agent
access to a table another bundle brings, or one the person makes later. Both
import paths -- the server's import job and the CLI's, which writes through
the function and agent permission endpoints -- hold such a grant in
``pending_resource_grants`` under the table's name instead
(:mod:`app.core.authorization.pending_grants`). The datastore settles it into
an ordinary grant when a pod-wide table of that name is created.

Only tables wait. A grant on a function, agent or workflow that is not there
is a mistake in the bundle, and is refused with the names that are missing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol, TypeVar
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authorization.context import Context, ResourceType
from app.core.authorization.grants import ResourceGrantInputProtocol

__all__ = [
    "GrantTargets",
    "ServiceGrantTargets",
    "WAITING_TYPES",
    "hold_waiting_table_grants",
    "merged_by_table",
    "replace_workload_grants",
    "split_waiting_grants",
]

#: The resource types a grant may wait for.
WAITING_TYPES: frozenset[ResourceType] = frozenset({ResourceType.DATASTORE_TABLE})

_Grant = TypeVar("_Grant", bound=ResourceGrantInputProtocol)


class GrantTargets(Protocol):
    """Whether the pod has a resource of this type and name, whoever can see it."""

    async def exists(self, resource_type: ResourceType, name: str) -> bool: ...


class ServiceGrantTargets:
    """Production :class:`GrantTargets`: by name, blind to visibility, as the
    grant write itself resolves names."""

    def __init__(self, *, session: AsyncSession, pod_id: UUID):
        self._session = session
        self._pod_id = pod_id

    async def exists(self, resource_type: ResourceType, name: str) -> bool:
        from app.core.authorization.resource_names import resolve_resource_id_by_name

        found = await resolve_resource_id_by_name(
            self._session,
            pod_id=self._pod_id,
            resource_type=resource_type,
            resource_name=name,
        )
        return found is not None


async def split_waiting_grants(
    targets: GrantTargets, grants: Sequence[_Grant]
) -> tuple[list[_Grant], list[_Grant]]:
    """``(grants to write now, grants on tables the pod does not have yet)``."""
    ready: list[_Grant] = []
    waiting: list[_Grant] = []
    for grant in grants:
        if grant.resource_type in WAITING_TYPES and not await targets.exists(
            grant.resource_type, grant.resource_name
        ):
            waiting.append(grant)
        else:
            ready.append(grant)
    return ready, waiting


def merged_by_table(
    grants: Sequence[ResourceGrantInputProtocol],
) -> dict[str, list[str]]:
    """Each waited-for table's permissions, one entry per table, in order."""
    merged: dict[str, list[str]] = {}
    for grant in grants:
        held = merged.setdefault(grant.resource_name, [])
        held.extend(p for p in grant.permission_ids if p not in held)
    return merged


async def hold_waiting_table_grants(
    session: AsyncSession,
    *,
    ctx: Context,
    pod_id: UUID,
    grantee_type: str,
    grantee_id: UUID,
    waiting: Sequence[ResourceGrantInputProtocol],
    created_by_user_id: UUID,
    action: str,
) -> Mapping[str, list[str]]:
    """Hold the grants on tables the pod lacks, replacing whatever this grantee
    waited for on tables before -- the caller's list is the whole set, so an
    empty one stops every wait. Bounded like any grant write: the writer must
    hold each permission themselves. What is now held, by table."""
    from app.core.authorization.pending_grants import (
        PendingGrant,
        replace_grantee_pending_grants,
    )

    held = merged_by_table(waiting)
    await replace_grantee_pending_grants(
        session,
        ctx=ctx,
        pod_id=pod_id,
        grantee_type=grantee_type,
        grantee_id=grantee_id,
        resource_type=ResourceType.DATASTORE_TABLE,
        grants=[
            PendingGrant(
                resource_type=ResourceType.DATASTORE_TABLE,
                resource_key=name,
                permission_ids=tuple(permission_ids),
            )
            for name, permission_ids in held.items()
        ],
        created_by_user_id=created_by_user_id,
        action=action,
    )
    return held


async def replace_workload_grants(
    session: AsyncSession,
    *,
    ctx: Context,
    pod_id: UUID,
    grantee_type: str,
    grantee_id: UUID,
    grants: Sequence[ResourceGrantInputProtocol],
    hold_missing_tables: bool,
    created_by_user_id: UUID,
    action: str,
) -> Mapping[str, list[str]]:
    """Replace everything a function or agent holds with ``grants``; what is
    held for tables the pod does not have yet, by table.

    Without ``hold_missing_tables`` a grant on a missing table is refused with
    the rest of the unknown names, as it always was. With it, those grants are
    held instead and the rest are written -- and the holds are replaced even
    when none are left, so a replace that no longer names a table stops
    waiting for it."""
    from app.core.authorization.grants import (
        normalize_pod_resource_grants,
        replace_grantee_resource_grants,
    )

    ready: Sequence[ResourceGrantInputProtocol] = grants
    waiting: Sequence[ResourceGrantInputProtocol] = ()
    if hold_missing_tables:
        ready, waiting = await split_waiting_grants(
            ServiceGrantTargets(session=session, pod_id=pod_id), grants
        )
    normalized = await normalize_pod_resource_grants(
        session, pod_id=pod_id, grants=ready
    )
    await replace_grantee_resource_grants(
        session,
        ctx=ctx,
        pod_id=pod_id,
        grantee_type=grantee_type,
        grantee_id=grantee_id,
        grants=normalized,
        created_by_user_id=created_by_user_id,
        action=action,
    )
    if not hold_missing_tables:
        return {}
    return await hold_waiting_table_grants(
        session,
        ctx=ctx,
        pod_id=pod_id,
        grantee_type=grantee_type,
        grantee_id=grantee_id,
        waiting=waiting,
        created_by_user_id=created_by_user_id,
        action=action,
    )
