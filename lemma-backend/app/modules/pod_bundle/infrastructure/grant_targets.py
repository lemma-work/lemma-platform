"""A bundled grant naming a resource that is neither in the bundle nor the pod.

The plan used to take every name it could not find for one the import would
create, and the apply learned otherwise at its very last step -- the grants --
failing with the pod already changed. Now the plan looks, and a table,
function, agent or workflow that is missing refuses the import while the pod
is untouched, with the names that are missing. A grant on a table another
bundle brings needs that bundle installed first: a grant is never held for a
table that might take the name later.

A connector is not checked here: a bundle may name one the organization has
not installed, and its grant waits for it (``connector_grants``). A folder is
not checked either: the apply makes some itself (an agent's ``/memory``), and
a folder grant also covers what is under it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Protocol
from uuid import UUID

from lemma_pod_bundle import load_resource_payload
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authorization.context import ResourceType
from app.modules.pod_bundle.domain.errors import BundleGrantTargetsMissingError
from app.modules.pod_bundle.domain.state import ImportPlan, PlanStep, StepKind
from app.modules.pod_bundle.infrastructure.grants import grants_from_payload

#: The resource types whose missing name refuses the plan, by the step kind
#: that creates one.
CHECKED_TYPES: Mapping[ResourceType, StepKind] = {
    ResourceType.DATASTORE_TABLE: StepKind.TABLE,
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
    """Mark each grants step naming a missing resource in
    ``detail["unresolved"]``, which refuses the apply
    (:func:`refuse_unresolved_grants`); the plan's warnings."""
    bundled = {(step.kind, step.name) for step in steps}
    warnings: list[str] = []
    for step in steps:
        directory = _HOLDERS.get(step.kind)
        if directory is None:
            continue
        payload = load_resource_payload(
            bundle_root / directory / step.name, step.name, resource_type=directory
        )
        unresolved: list[str] = []
        for grant in grants_from_payload(payload):
            kind = CHECKED_TYPES.get(grant.resource_type)
            if kind is None or (kind, grant.resource_name) in bundled:
                continue
            if await targets.exists(grant.resource_type, grant.resource_name):
                continue
            unresolved.append(f"{grant.resource_type.value} '{grant.resource_name}'")
        if unresolved:
            holder = f"{step.kind.value.removesuffix('_GRANTS').lower()} '{step.name}'"
            step.detail = {**step.detail, "unresolved": unresolved}
            warnings.append(
                f"The {holder} is granted access to {', '.join(unresolved)}, "
                "which is neither in this bundle nor in this pod. Applying this "
                "import is refused until it is: create it, or install the "
                "bundle that brings it first."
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


__all__ = [
    "EveryTargetExists",
    "GrantTargets",
    "ServiceGrantTargets",
    "plan_grant_targets",
    "refuse_unresolved_grants",
    "unresolved_grants",
]
