"""Recording what an applied import installed: the server half of ownership.

Run once every step of an import has landed, or once an apply stops part-way
-- at a failed step, or cancelled (``partial``). Each part the import made is
recorded ``created`` with its fingerprint now, even when the step that made it
went on to fail: it is the bundle's all the same, and a later import of the
bundle finishes it rather than keeping it as the pod's own; each it rewrote keeps the origin this install
recorded for it (``lemma_pod_bundle.installs.part_origin``, the CLI's rule
too), so the pod's own part never becomes the bundle's; each it found and kept,
``adopted``; each the upgrade removed or let go, forgotten. A removal that did
not run, or failed, stays recorded, so an uninstall can try it again. The CLI's
client-side import records through ``PUT …/bundle/installed/{key}/parts``,
which writes through the same :class:`InstallStore` merge rule.
"""

from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from lemma_pod_bundle.installs import part_origin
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
    still_as_recorded,
)
from app.modules.pod_bundle.domain.state import (
    ImportPlan,
    ImportState,
    PlanStep,
    StepAction,
    StepKind,
    StepStatus,
    part_key,
    record_name,
)
from app.modules.pod_bundle.infrastructure.install_planning import (
    EDITED_SINCE_INSTALL,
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

CHANGED_SINCE_PLAN = (
    "changed after the upgrade was planned, so it is kept as it is and no "
    "longer part of the bundle"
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
    A part already gone counts as removed, so a resumed apply converges. A
    part that is no longer what the plan recorded -- edited since, or another
    part made under the same name -- is kept: the plan was made on the part
    as it was, and nobody was shown this one."""
    if step.kind is StepKind.TABLE and not drop_data:
        step.detail = {**step.detail, "detached": True}
        # Skipped, with the reason on the step: the table stays as it is.
        raise PartKeptError(TABLE_DETACHED)
    current = await remover.current(step.kind, step.name)
    if current is None:
        return
    expected_id = step.detail.get("resource_id")
    expected_hash = step.detail.get("content_hash")
    if not still_as_recorded(
        content_hash=expected_hash if isinstance(expected_hash, str) else None,
        resource_id=UUID(expected_id) if isinstance(expected_id, str) else None,
        current_hash=current.content_hash,
        current_resource_id=current.resource_id,
    ):
        raise PartKeptError(CHANGED_SINCE_PLAN)
    try:
        await remover.remove(step.kind, step.name)
    except DomainError as exc:
        if exc.status_code != 404:
            raise


def _origin(
    step: PlanStep,
    recorded: dict[tuple[StepKind, str], PartOrigin],
    created: Collection[str] = (),
) -> PartOrigin | None:
    """How a step's part is recorded; ``None`` when it is not.

    A part this import made (``created``) is the bundle's whatever became of
    its step: one that made the part and then failed, or one an apply
    stopped before, still leaves the part in the pod."""
    if part_key(step.kind, step.name) in created:
        return PartOrigin.CREATED
    if step.status is StepStatus.DONE and step.action in (
        StepAction.CREATE,
        StepAction.UPDATE,
    ):
        if step.detail.get(EDITED_SINCE_INSTALL):
            # The install's own table, edited since, gained the bundle's new
            # columns: re-recording it now would pass the edit off as the
            # bundle's. Its record keeps the fingerprint the bundle installed.
            return None
        previous = recorded.get((step.kind, record_name(step)))
        return PartOrigin(
            part_origin(
                existed=step.action is StepAction.UPDATE,
                recorded_origin=previous.value if previous else None,
            )
        )
    if step.status is StepStatus.SKIPPED:
        # Adopted only fills a gap: a part the install already records keeps
        # its origin and the fingerprint it was installed with.
        return PartOrigin.ADOPTED
    return None


def _removal_landed(step: PlanStep) -> bool:
    """Whether a DELETE step is done with its part: removed, or kept and let
    go (a detached table, a part changed since the plan). One that failed or
    never ran is still the bundle's."""
    return step.status in (StepStatus.DONE, StepStatus.SKIPPED)


async def record_plan(
    store: InstallStore,
    fingerprints: PartFingerprints,
    plan: ImportPlan,
    *,
    user_id: UUID,
    digest: str | None,
    partial: bool = False,
    created: Collection[str] = (),
) -> None:
    """Record ``plan``'s parts under its bundle key (no key: nothing).

    ``partial``: the apply stopped part-way. What landed is recorded all the
    same; the install keeps the version it had (none, for a first install),
    since the new one is only part-way in. ``created``: the parts the import
    made (``ImportState.created``), recorded ``created`` whatever their
    step's status."""
    if plan.bundle_key is None:
        return
    recorded = {
        part.key: part.origin for part in await store.recorded(plan.bundle_key) or []
    }
    install_id = await store.ensure_install(
        plan.bundle_key,
        version=None if partial else plan.bundle_version,
        digest=None if partial else digest,
        installed_by=user_id,
    )
    for step in plan.steps:
        if step.kind not in OWNED_KINDS:
            continue
        if step.action is StepAction.DELETE:
            if _removal_landed(step):
                await store.forget_part(install_id, step.kind, step.name)
            continue
        origin = _origin(step, recorded, created)
        if origin is None:
            continue
        name = record_name(step)
        current = await fingerprints.current(step.kind, name)
        if current is None:
            # Not in the pod: a part whose creating step rolled back, or one
            # removed since. Nothing to record.
            continue
        await store.record_part(
            install_id,
            PartWrite(
                kind=step.kind,
                name=name,
                origin=origin,
                resource_id=current.resource_id,
                content_hash=current.content_hash,
            ),
        )
    for released in plan.released_parts:
        kind, _, name = released.partition(":")
        await store.forget_part(install_id, StepKind(kind), name)


async def _record_in(
    uow: SqlAlchemyUnitOfWork, ctx: Context, state: ImportState, *, partial: bool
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
        partial=partial,
        created=state.created,
    )


async def record_import(
    uow_factory: UnitOfWorkFactory, state: ImportState, *, partial: bool = False
) -> None:
    """Record what this applied import installed; a failure is a warning.

    Best-effort by design: the pod already holds everything, and failing the
    import now would tell the person it did not land when it did.
    ``partial``: the apply stopped part-way (see :func:`record_plan`)."""
    if state.plan is None or state.plan.bundle_key is None:
        return
    try:
        async with uow_scope(uow_factory) as uow:
            ctx = await AuthorizationDataService(uow.session).build_user_context(
                user_id=state.user_id, pod_id=state.pod_id
            )
            async with context_scope(ctx):
                await _record_in(uow, ctx, state, partial=partial)
                await uow.commit()
    except SQLAlchemyError, DomainError:
        logger.warning(
            "pod_bundle.install_record.record_failed.degraded",
            import_id=state.import_id,
            exc_info=True,
        )
        if RECORD_FAILED not in state.warnings:
            state.warnings.append(RECORD_FAILED)


async def record_stopped_apply(
    uow_factory: UnitOfWorkFactory, state: ImportState
) -> None:
    """Record what an apply that stopped part-way -- failed, or cancelled --
    left in the pod, as the bundle's: a later import of the bundle then
    finishes it rather than keeping it as the pod's own. An upgrade's failed
    and unrun removals stay recorded, so the install is not left stale.
    Nothing landed: nothing to record."""
    if state.committed_steps or state.created:
        await record_import(uow_factory, state, partial=True)


__all__ = [
    "CHANGED_SINCE_PLAN",
    "RECORD_FAILED",
    "TABLE_DETACHED",
    "apply_removal",
    "record_import",
    "record_plan",
    "record_stopped_apply",
]
