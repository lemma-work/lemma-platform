"""Planning an upgrade: an import of a bundle the pod already has installed.

A plain import keeps every part the pod has (``kept_parts``). An upgrade knows
more: the install recorded which parts it made, and their fingerprints then
(``domain.install_parts``). So a function or agent the install made and nobody
has changed since is rewritten from the new bundle -- its code included --
instead of kept, and a part the new bundle no longer names is removed when it
was the install's own, unchanged, and no other installed bundle records it.
Everything else stays, and the plan says why.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID

from app.core.authorization.context import Context
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.pod_bundle.domain.install_parts import (
    OWNED_KINDS,
    PartOrigin,
    PlannedRemoval,
    RecordedPart,
    RemovalAction,
    UpgradeDisposition,
    plan_removal,
    removal_order,
    still_as_recorded,
    upgrade_disposition,
)
from app.modules.pod_bundle.domain.state import (
    PlanStep,
    StepAction,
    StepKind,
    StepStatus,
    part_key,
    record_name,
)
from app.modules.pod_bundle.infrastructure.install_store import InstallStore
from app.modules.pod_bundle.infrastructure.part_fingerprints import (
    Fingerprint,
    ServicePartFingerprints,
)

EDITED_KEPT = (
    "changed after the bundle installed it, so it is kept as it is and not updated"
)

#: On an UPDATE step (a table gaining the bundle's new columns) whose part the
#: install made and somebody changed since: the record keeps the fingerprint
#: the bundle installed, so the change still reads as an edit afterwards.
EDITED_SINCE_INSTALL = "edited_since_install"


class InstallLookup(Protocol):
    """What the plan needs to know about the pod's installs."""

    async def recorded(self, bundle_key: str) -> list[RecordedPart] | None: ...

    async def current(self, kind: StepKind, name: str) -> Fingerprint | None: ...

    async def held_elsewhere(
        self, bundle_key: str, kind: StepKind, name: str
    ) -> list[str]: ...


class NoInstalls:
    """Nothing installed: every import is a plain one (unit tests' default)."""

    async def recorded(self, bundle_key: str) -> list[RecordedPart] | None:
        del bundle_key
        return None

    async def current(self, kind: StepKind, name: str) -> Fingerprint | None:
        del kind, name
        return None

    async def held_elsewhere(
        self, bundle_key: str, kind: StepKind, name: str
    ) -> list[str]:
        del bundle_key, kind, name
        return []


class ServiceInstallLookup:
    """Production :class:`InstallLookup`, on the plan job's short unit of work."""

    def __init__(
        self, *, uow: SqlAlchemyUnitOfWork, ctx: Context, pod_id: UUID, user_id: UUID
    ):
        self._store = InstallStore(uow.session, pod_id)
        self._fingerprints = ServicePartFingerprints(
            uow=uow, ctx=ctx, pod_id=pod_id, user_id=user_id
        )

    async def recorded(self, bundle_key: str) -> list[RecordedPart] | None:
        return await self._store.recorded(bundle_key)

    async def current(self, kind: StepKind, name: str) -> Fingerprint | None:
        return await self._fingerprints.current(kind, name)

    async def held_elsewhere(
        self, bundle_key: str, kind: StepKind, name: str
    ) -> list[str]:
        return await self._store.held_elsewhere(bundle_key, kind, name)


@dataclass
class UpgradePlan:
    """What an upgrade adds to the plan."""

    upgrade: bool = False
    #: DELETE steps for dropped parts, in removal order.
    removals: list[PlanStep] = field(default_factory=list)
    #: ``KIND:name`` of dropped parts that stay in the pod.
    released: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _rewrite(step: PlanStep) -> None:
    """Turn a kept step for an owned, unchanged part into an UPDATE."""
    step.action = StepAction.UPDATE
    step.status = StepStatus.PENDING
    step.error = None
    step.detail = {**step.detail, "owned": True}


async def plan_upgrade(
    bundle_key: str | None, steps: Sequence[PlanStep], lookup: InstallLookup
) -> UpgradePlan:
    """Change ``steps`` in place for an upgrade, and return what it adds."""
    recorded = await lookup.recorded(bundle_key) if bundle_key else None
    if bundle_key is None or recorded is None:
        return UpgradePlan()
    result = UpgradePlan(upgrade=True)
    await _rewrite_owned(recorded, steps, lookup, result)
    bundled = {
        (step.kind, record_name(step)) for step in steps if step.kind in OWNED_KINDS
    }
    dropped = [part for part in recorded if part.key not in bundled]
    removals = await _plan_dropped(bundle_key, dropped, lookup, result)
    result.removals = [_delete_step(removal) for removal in removal_order(removals)]
    if any(step.kind is StepKind.TABLE for step in result.removals):
        result.warnings.append(
            "Tables this bundle no longer has are kept with their rows and "
            "detached from it, unless the import is applied with "
            "confirm_destructive=true, which deletes them and their rows."
        )
    return result


async def _rewrite_owned(
    recorded: Sequence[RecordedPart],
    steps: Sequence[PlanStep],
    lookup: InstallLookup,
    result: UpgradePlan,
) -> None:
    """Rewrite each kept step whose part the install owns, unchanged; mark
    each UPDATE of an owned part somebody edited since."""
    by_key = {part.key: part for part in recorded}
    for step in steps:
        part = by_key.get((step.kind, record_name(step)))
        if part is None or part.origin is not PartOrigin.CREATED:
            continue
        if step.action is StepAction.UPDATE:
            current = await lookup.current(step.kind, part.name)
            if current is None or not still_as_recorded(
                content_hash=part.content_hash,
                resource_id=part.resource_id,
                current_hash=current.content_hash,
                current_resource_id=current.resource_id,
            ):
                step.detail = {**step.detail, EDITED_SINCE_INSTALL: True}
            continue
        if step.action is not StepAction.SKIP:
            continue
        current = await lookup.current(step.kind, part.name)
        disposition = upgrade_disposition(
            part,
            current.content_hash if current else None,
            current.resource_id if current else None,
        )
        if disposition is UpgradeDisposition.UPDATE:
            _rewrite(step)
        elif disposition is UpgradeDisposition.KEEP_EDITED:
            step.error = EDITED_KEPT
            result.warnings.append(
                f"{step.kind.value.capitalize()} '{step.name}' was {EDITED_KEPT}."
            )


async def _plan_dropped(
    bundle_key: str,
    dropped: Sequence[RecordedPart],
    lookup: InstallLookup,
    result: UpgradePlan,
) -> list[PlannedRemoval]:
    """The removals of parts the new bundle dropped; the rest are released."""
    removals: list[PlannedRemoval] = []
    for part in dropped:
        current = await lookup.current(part.kind, part.name)
        removal = plan_removal(
            part,
            current_hash=current.content_hash if current else None,
            present=current is not None,
            held_by=await lookup.held_elsewhere(bundle_key, part.kind, part.name),
            # A table's rows go only if the apply confirms it (``applier``).
            drop_data=True,
            current_resource_id=current.resource_id if current else None,
        )
        if removal.action is RemovalAction.DELETE:
            removals.append(removal)
            continue
        result.released.append(part_key(part.kind, part.name))
        if current is not None:
            result.warnings.append(
                f"{part.kind.value.capitalize()} '{part.name}' is no longer in "
                f"this bundle and stays in the pod: {removal.reason}."
            )
    return removals


def _delete_step(removal: PlannedRemoval) -> PlanStep:
    # What the install recorded, for the apply to check once more right before
    # it removes the part (``install_record.apply_removal``).
    detail: dict[str, object] = {
        "reason": removal.reason,
        "content_hash": removal.content_hash,
        "resource_id": str(removal.resource_id) if removal.resource_id else None,
    }
    if removal.kind is StepKind.TABLE:
        detail["drops_rows_only_if_confirmed"] = True
    return PlanStep(
        index=0,
        kind=removal.kind,
        name=removal.name,
        action=StepAction.DELETE,
        detail=detail,
    )


__all__ = [
    "EDITED_KEPT",
    "EDITED_SINCE_INSTALL",
    "InstallLookup",
    "NoInstalls",
    "ServiceInstallLookup",
    "UpgradePlan",
    "plan_upgrade",
]
