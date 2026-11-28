"""Recording what an applied import installed: the server half of ownership.

Run once every step of an import has landed. Each part the plan made or
rewrote is recorded ``created`` with its fingerprint now; each it found and
kept, ``adopted``; each the upgrade removed or let go, forgotten. The CLI's
client-side import records through ``PUT …/bundle/installed/{key}/parts``,
which writes through the same :class:`InstallStore` merge rule.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError

from app.core.authorization.context import Context
from app.core.authorization.scope import context_scope, uow_scope
from app.core.authorization.service import AuthorizationDataService
from app.core.domain.errors import DomainError
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.infrastructure.db.uow_factory import UnitOfWorkFactory
from app.core.log.log import get_logger
from app.modules.pod_bundle.domain.errors import PartKeptError
from app.modules.pod_bundle.domain.install_parts import (
    OWNED_KINDS,
    PartOrigin,
)
from app.modules.pod_bundle.domain.state import (
    ImportPlan,
    ImportState,
    PlanStep,
    StepAction,
    StepKind,
    StepStatus,
)
from app.modules.pod_bundle.infrastructure.install_store import (
    InstallStore,
    PartWrite,
)
from app.modules.pod_bundle.infrastructure.part_fingerprints import (
    PartFingerprints,
    ServicePartFingerprints,
)
from app.modules.pod_bundle.infrastructure.part_removal import PartRemover

logger = get_logger(__name__)

TABLE_DETACHED = (
    "kept with its rows and detached from the bundle; apply with "
    "confirm_destructive=true to delete it"
)

RECORD_FAILED = (
    "Everything was imported, but which parts this bundle installed could not "
    "be recorded, so a later upgrade or uninstall of it will treat them as the "
    "pod's own."
)


async def apply_removal(
    step: PlanStep, *, remover: PartRemover, drop_data: bool
) -> None:
    """Carry out an upgrade's DELETE step.

    A table goes only when the person confirmed losing its rows; otherwise it
    is detached -- kept, and forgotten by the install once the import lands.
    A part already gone counts as removed, so a resumed apply converges."""
    if step.kind is StepKind.TABLE and not drop_data:
        step.detail = {**step.detail, "detached": True}
        # Skipped, with the reason on the step: the table stays as it is.
        raise PartKeptError(TABLE_DETACHED)
    try:
        await remover.remove(step.kind, step.name)
    except DomainError as exc:
        if exc.status_code != 404:
            raise


def _origin(step: PlanStep, owned: set[tuple[StepKind, str]]) -> PartOrigin | None:
    """How a finished step's part is recorded; ``None`` when it is not."""
    if step.action is StepAction.CREATE and step.status is StepStatus.DONE:
        return PartOrigin.CREATED
    if step.action is StepAction.UPDATE and step.status is StepStatus.DONE:
        # A function or agent the install owned was rewritten from the bundle;
        # a table it did not own only gained columns, which leaves it adopted.
        return (
            PartOrigin.CREATED
            if (step.kind, step.name) in owned
            else PartOrigin.ADOPTED
        )
    if step.status is StepStatus.SKIPPED:
        return PartOrigin.ADOPTED
    return None


async def record_plan(
    store: InstallStore,
    fingerprints: PartFingerprints,
    plan: ImportPlan,
    *,
    user_id: UUID,
    digest: str | None,
) -> None:
    """Record ``plan``'s parts under its bundle key (no key: nothing)."""
    if plan.bundle_key is None:
        return
    recorded = await store.recorded(plan.bundle_key) or []
    owned = {part.key for part in recorded if part.origin is PartOrigin.CREATED}
    install_id = await store.ensure_install(
        plan.bundle_key,
        version=plan.bundle_version,
        digest=digest,
        installed_by=user_id,
    )
    for step in plan.steps:
        if step.kind not in OWNED_KINDS:
            continue
        if step.action is StepAction.DELETE:
            # Deleted, or a table detached: either way no longer the bundle's.
            await store.forget_part(install_id, step.kind, step.name)
            continue
        origin = _origin(step, owned)
        if origin is None:
            continue
        current = await fingerprints.current(step.kind, step.name)
        if current is None:
            # A surface is named by its directory in the plan and may live
            # under another name; one the pod lacks is not recorded.
            continue
        await store.record_part(
            install_id,
            PartWrite(
                kind=step.kind,
                name=step.name,
                origin=origin,
                resource_id=current.resource_id,
                content_hash=current.content_hash,
            ),
        )
    for released in plan.released_parts:
        kind, _, name = released.partition(":")
        await store.forget_part(install_id, StepKind(kind), name)


async def _record_in(
    uow: SqlAlchemyUnitOfWork, ctx: Context, state: ImportState
) -> None:
    assert state.plan is not None
    await record_plan(
        InstallStore(uow.session, state.pod_id),
        ServicePartFingerprints(
            uow=uow, ctx=ctx, pod_id=state.pod_id, user_id=state.user_id
        ),
        state.plan,
        user_id=state.user_id,
        digest=state.source.bundle_sha256,
    )


async def record_import(uow_factory: UnitOfWorkFactory, state: ImportState) -> None:
    """Record what this applied import installed; a failure is a warning.

    Best-effort by design: the pod already holds everything, and failing the
    import now would tell the person it did not land when it did."""
    if state.plan is None or state.plan.bundle_key is None:
        return
    try:
        async with uow_scope(uow_factory) as uow:
            ctx = await AuthorizationDataService(uow.session).build_user_context(
                user_id=state.user_id, pod_id=state.pod_id
            )
            async with context_scope(ctx):
                await _record_in(uow, ctx, state)
                await uow.commit()
    except SQLAlchemyError, DomainError:
        logger.warning(
            "pod_bundle.install_record.record_failed.degraded",
            import_id=state.import_id,
            exc_info=True,
        )
        if RECORD_FAILED not in state.warnings:
            state.warnings.append(RECORD_FAILED)


__all__ = [
    "RECORD_FAILED",
    "TABLE_DETACHED",
    "apply_removal",
    "record_import",
    "record_plan",
]
