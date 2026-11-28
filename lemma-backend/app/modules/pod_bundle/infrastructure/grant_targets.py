"""A bundled grant naming a resource that is neither in the bundle nor the pod.

The plan used to take every name it could not find for one the import would
create, and the apply learned otherwise at its very last step -- the grants --
failing with the pod already changed. Now the plan looks:

- a table is waited for: the grant is held in ``pending_resource_grants``
  under the table's name, and becomes an ordinary grant when a pod-wide table
  of that name is created (the datastore settles it). A bundle that grants on
  a table another bundle brings can be installed first.
- a function, agent or workflow is refused, while the pod is untouched, with
  the names that are missing.

A folder is not checked here: the apply makes some itself (an agent's
``/memory``), and a folder grant also covers what is under it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Protocol
from uuid import UUID

from lemma_pod_bundle import load_resource_payload
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authorization.context import Context, ResourceType
from app.modules.pod_bundle.domain.errors import BundleGrantTargetsMissingError
from app.modules.pod_bundle.domain.state import ImportPlan, PlanStep, StepKind
from app.modules.pod_bundle.infrastructure.grants import (
    GrantInput,
    apply_grants,
    grants_from_payload,
)

#: The resource types a grant may wait for, by the step kind that creates one.
WAITING_TYPES: Mapping[ResourceType, StepKind] = {
    ResourceType.DATASTORE_TABLE: StepKind.TABLE,
}

#: The resource types whose missing name refuses the plan.
CHECKED_TYPES: Mapping[ResourceType, StepKind] = {
    ResourceType.FUNCTION: StepKind.FUNCTION,
    ResourceType.AGENT: StepKind.AGENT,
    ResourceType.WORKFLOW: StepKind.WORKFLOW,
}

_HOLDERS = {
    StepKind.AGENT_GRANTS: "agents",
    StepKind.FUNCTION_GRANTS: "functions",
}


class GrantTargets(Protocol):
    """Whether the pod has a resource of this type and name, whoever can see it."""

    async def exists(self, resource_type: ResourceType, name: str) -> bool: ...


class EveryTargetExists:
    """Finds everything: the default where there is no pod to ask."""

    async def exists(self, resource_type: ResourceType, name: str) -> bool:
        del resource_type, name
        return True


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


async def plan_grant_targets(
    bundle_root: Path, steps: Sequence[PlanStep], targets: GrantTargets
) -> list[str]:
    """Mark each grants step naming a missing resource; the plan's warnings.

    A table it waits for is noted in ``detail["waiting"]``; anything else
    missing in ``detail["unresolved"]``, which refuses the apply
    (:func:`refuse_unresolved_grants`)."""
    bundled = {(step.kind, step.name) for step in steps}
    warnings: list[str] = []
    for step in steps:
        directory = _HOLDERS.get(step.kind)
        if directory is None:
            continue
        payload = load_resource_payload(
            bundle_root / directory / step.name, step.name, resource_type=directory
        )
        waiting: list[str] = []
        unresolved: list[str] = []
        for grant in grants_from_payload(payload):
            kind = WAITING_TYPES.get(grant.resource_type) or CHECKED_TYPES.get(
                grant.resource_type
            )
            if kind is None or (kind, grant.resource_name) in bundled:
                continue
            if await targets.exists(grant.resource_type, grant.resource_name):
                continue
            label = f"{grant.resource_type.value} '{grant.resource_name}'"
            if grant.resource_type in WAITING_TYPES:
                waiting.append(label)
            else:
                unresolved.append(label)
        holder = f"{step.kind.value.removesuffix('_GRANTS').lower()} '{step.name}'"
        if waiting:
            step.detail = {**step.detail, "waiting": waiting}
            warnings.append(
                f"The {holder} is granted access to {', '.join(waiting)}, which "
                "this pod does not have yet; the grant waits and applies when a "
                "pod-wide table of that name is created."
            )
        if unresolved:
            step.detail = {**step.detail, "unresolved": unresolved}
            warnings.append(
                f"The {holder} is granted access to {', '.join(unresolved)}, "
                "which is neither in this bundle nor in this pod. Applying this "
                "import is refused until it is."
            )
    return warnings


def unresolved_grants(plan: ImportPlan) -> list[str]:
    return [
        f"{step.kind.value.removesuffix('_GRANTS').lower()} '{step.name}': {item}"
        for step in plan.steps
        for item in step.detail.get("unresolved") or []
    ]


def refuse_unresolved_grants(plan: ImportPlan) -> None:
    """Refuse the apply while a grant names a resource nobody provides."""
    missing = unresolved_grants(plan)
    if missing:
        raise BundleGrantTargetsMissingError(missing)


async def split_waiting_grants(
    targets: GrantTargets, grants: Sequence[GrantInput]
) -> tuple[list[GrantInput], list[GrantInput]]:
    """``(grants to write now, grants on tables the pod does not have yet)``."""
    ready: list[GrantInput] = []
    waiting: list[GrantInput] = []
    for grant in grants:
        if grant.resource_type in WAITING_TYPES and not await targets.exists(
            grant.resource_type, grant.resource_name
        ):
            waiting.append(grant)
        else:
            ready.append(grant)
    return ready, waiting


async def hold_waiting_table_grants(
    session: AsyncSession,
    *,
    ctx: Context,
    pod_id: UUID,
    grantee_type: str,
    grantee_id: UUID,
    waiting: Sequence[GrantInput],
    created_by_user_id: UUID,
) -> None:
    """Hold the grants on tables the pod lacks, replacing what this grantee
    waited for on tables before: the bundle's list is the whole set."""
    from app.core.authorization.pending_grants import (
        PendingGrant,
        replace_grantee_pending_grants,
    )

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
                resource_key=grant.resource_name,
                permission_ids=tuple(grant.permission_ids),
            )
            for grant in waiting
        ],
        created_by_user_id=created_by_user_id,
        action=f"grant a bundled {grantee_type.lower()} what you could not use",
    )


async def apply_grants_holding_tables(
    session: AsyncSession,
    *,
    ctx: Context,
    pod_id: UUID,
    grantee_type: str,
    grantee_id: UUID,
    grants: list[GrantInput],
    created_by_user_id: UUID,
) -> None:
    """:func:`grants.apply_grants`, holding each grant on a table the pod does
    not have yet until one of that name is created, instead of failing."""
    ready, waiting = await split_waiting_grants(
        ServiceGrantTargets(session=session, pod_id=pod_id), grants
    )
    await apply_grants(
        session,
        ctx=ctx,
        pod_id=pod_id,
        grantee_type=grantee_type,
        grantee_id=grantee_id,
        grants=ready,
        created_by_user_id=created_by_user_id,
    )
    if waiting:
        await hold_waiting_table_grants(
            session,
            ctx=ctx,
            pod_id=pod_id,
            grantee_type=grantee_type,
            grantee_id=grantee_id,
            waiting=waiting,
            created_by_user_id=created_by_user_id,
        )


__all__ = [
    "apply_grants_holding_tables",
    "EveryTargetExists",
    "GrantTargets",
    "ServiceGrantTargets",
    "hold_waiting_table_grants",
    "plan_grant_targets",
    "refuse_unresolved_grants",
    "split_waiting_grants",
    "unresolved_grants",
]
