"""The bundles a pod has installed: reading them, recording one, removing one.

Recording is what the CLI's client-side import calls once it has written a
bundle's parts; the server's own import records them itself
(``install_record``). Uninstalling plans every recorded part's removal
(``domain.install_parts``), and unless it is a dry run carries it out as the
person, one part at a time, forgetting each as it goes so an interrupted
uninstall can be asked again and continue. Each part is read once more right
before it is removed: one edited (or made again) since the plan is kept.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from uuid import UUID

from app.core.authorization.context import Context
from app.core.authorization.scope import context_scope, uow_scope
from app.core.authorization.service import AuthorizationDataService
from app.core.domain.errors import DomainError
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.infrastructure.db.uow_factory import UnitOfWorkFactory
from app.modules.pod_bundle.domain.errors import (
    BundleInstallNotFoundError,
    BundleInstallPartHeldError,
    BundleInstallPartUnknownError,
)
from app.modules.pod_bundle.domain.install_parts import (
    PartOrigin,
    PlannedRemoval,
    RemovalAction,
    plan_removal,
    removal_order,
    still_as_recorded,
)
from app.modules.pod_bundle.domain.state import StepKind
from app.modules.pod_bundle.infrastructure.install_store import (
    InstallRow,
    InstallStore,
    PartRow,
    PartWrite,
)
from app.modules.pod_bundle.infrastructure.part_fingerprints import (
    PartFingerprints,
    ServicePartFingerprints,
)
from app.modules.pod_bundle.infrastructure.part_removal import (
    PartRemover,
    ServicePartRemover,
)


@dataclass(frozen=True)
class PartToRecord:
    kind: StepKind
    name: str
    origin: PartOrigin


@dataclass(frozen=True)
class PartView:
    """A recorded part and how it stands in the pod now."""

    row: PartRow
    #: Whether the pod still has it.
    present: bool
    #: Whether it is no longer as recorded: another fingerprint, or another
    #: part made under the same name. ``None`` when
    #: the pod no longer has it.
    edited: bool | None


CHANGED_SINCE_PLAN = "changed after the uninstall was planned, so it is kept as it is"


@dataclass
class RemovalStep:
    removal: PlannedRemoval
    status: str = "PLANNED"
    error: str | None = None


@dataclass
class UninstallOutcome:
    bundle_key: str
    dry_run: bool
    completed: bool
    steps: list[RemovalStep] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Scope:
    uow: SqlAlchemyUnitOfWork
    ctx: Context
    store: InstallStore
    #: The pod's parts as they are now, read as the person.
    fingerprints: PartFingerprints


class InstalledBundleUseCases:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        remover: PartRemover | None = None,
    ):
        self._uow_factory = uow_factory
        self._remover = remover

    @asynccontextmanager
    async def _scope(self, pod_id: UUID, user_id: UUID) -> AsyncIterator[_Scope]:
        async with uow_scope(self._uow_factory) as uow:
            ctx = await AuthorizationDataService(uow.session).build_user_context(
                user_id=user_id, pod_id=pod_id
            )
            async with context_scope(ctx):
                yield _Scope(
                    uow=uow,
                    ctx=ctx,
                    store=InstallStore(uow.session, pod_id),
                    fingerprints=ServicePartFingerprints(
                        uow=uow, ctx=ctx, pod_id=pod_id, user_id=user_id
                    ),
                )

    async def list_installs(self, *, pod_id: UUID, user_id: UUID) -> list[InstallRow]:
        async with self._scope(pod_id, user_id) as scope:
            return await scope.store.list_installs()

    async def get_install(
        self, *, pod_id: UUID, user_id: UUID, bundle_key: str
    ) -> tuple[InstallRow, list[PartView]]:
        async with self._scope(pod_id, user_id) as scope:
            return await _install_with_views(scope, pod_id, user_id, bundle_key)

    async def record_parts(
        self,
        *,
        pod_id: UUID,
        user_id: UUID,
        bundle_key: str,
        version: str | None,
        digest: str | None,
        parts: Sequence[PartToRecord],
        forget: Sequence[tuple[StepKind, str]] = (),
    ) -> tuple[InstallRow, list[PartView]]:
        """Record ``parts`` under ``bundle_key``, fingerprinted now, and forget
        ``forget`` -- parts the caller removed or detached, which are no longer
        the bundle's. Refuses, writing nothing, when the pod lacks a part to
        record, or when only forgetting and the bundle is not installed."""
        async with self._scope(pod_id, user_id) as scope:
            fingerprints = scope.fingerprints
            writes: list[PartWrite] = []
            missing: list[str] = []
            for part in parts:
                current = await fingerprints.current(part.kind, part.name)
                if current is None:
                    missing.append(f"{part.kind.value.lower()} '{part.name}'")
                    continue
                writes.append(
                    PartWrite(
                        kind=part.kind,
                        name=part.name,
                        origin=part.origin,
                        resource_id=current.resource_id,
                        content_hash=current.content_hash,
                    )
                )
            if missing:
                raise BundleInstallPartUnknownError(missing)
            if not writes and await scope.store.get_install(bundle_key) is None:
                raise BundleInstallNotFoundError(bundle_key)
            install_id = await scope.store.ensure_install(
                bundle_key, version=version, digest=digest, installed_by=user_id
            )
            for write in writes:
                await scope.store.record_part(install_id, write)
            for kind, name in forget:
                await scope.store.forget_part(install_id, kind, name)
            await scope.uow.commit()
            return await _install_with_views(scope, pod_id, user_id, bundle_key)

    async def claim_parts(
        self,
        *,
        pod_id: UUID,
        user_id: UUID,
        bundle_key: str,
        parts: Sequence[tuple[StepKind, str]],
        every_adopted: bool,
    ) -> tuple[InstallRow, list[PartView]]:
        """Record ``parts`` -- or, ``every_adopted``, each part the install
        records as adopted -- as made by the bundle, fingerprinted now.

        The repair for a part an import kept as the pod's own when it was the
        bundle's: one a failed import made, which the next import of the
        bundle found already there. Once claimed, an upgrade rewrites it and
        sets its access, and an uninstall removes it. Refuses, writing
        nothing, a part the pod lacks and one another installed bundle made;
        and ``every_adopted`` on a bundle not installed."""
        async with self._scope(pod_id, user_id) as scope:
            if every_adopted:
                _install, rows = await _install_with_parts(scope.store, bundle_key)
                parts = [
                    row.part.key
                    for row in rows
                    if row.part.origin is PartOrigin.ADOPTED
                ]
            fingerprints = scope.fingerprints
            writes: list[PartWrite] = []
            missing: list[str] = []
            held: list[str] = []
            for kind, name in parts:
                label = f"{kind.value.lower()} '{name}'"
                current = await fingerprints.current(kind, name)
                if current is None:
                    missing.append(label)
                    continue
                others = await scope.store.made_elsewhere(bundle_key, kind, name)
                if others:
                    held.append(f"{label} (bundle {', '.join(others)})")
                    continue
                writes.append(
                    PartWrite(
                        kind=kind,
                        name=name,
                        origin=PartOrigin.CREATED,
                        resource_id=current.resource_id,
                        content_hash=current.content_hash,
                    )
                )
            if missing:
                raise BundleInstallPartUnknownError(missing)
            if held:
                raise BundleInstallPartHeldError(held)
            if writes:
                install_id = await scope.store.ensure_install(
                    bundle_key, version=None, digest=None, installed_by=user_id
                )
                for write in writes:
                    await scope.store.claim_part(install_id, write)
                await scope.uow.commit()
            return await _install_with_views(scope, pod_id, user_id, bundle_key)

    async def uninstall(
        self,
        *,
        pod_id: UUID,
        user_id: UUID,
        bundle_key: str,
        drop_data: bool,
        dry_run: bool,
    ) -> UninstallOutcome:
        steps = await self._plan_uninstall(
            pod_id=pod_id, user_id=user_id, bundle_key=bundle_key, drop_data=drop_data
        )
        outcome = UninstallOutcome(
            bundle_key=bundle_key,
            dry_run=dry_run,
            completed=not dry_run,
            steps=steps,
            warnings=_warnings(steps),
        )
        if dry_run:
            return outcome
        remover = self._remover or ServicePartRemover(
            uow_factory=self._uow_factory, pod_id=pod_id, user_id=user_id
        )
        handled: list[RemovalStep] = []
        for step in steps:
            if step.removal.action is RemovalAction.DELETE:
                if not await _still_planned(remover, step.removal):
                    step.status = "KEPT"
                    step.error = CHANGED_SINCE_PLAN
                    outcome.warnings.append(
                        f"{step.removal.kind.value.capitalize()} "
                        f"'{step.removal.name}' stays: {CHANGED_SINCE_PLAN}."
                    )
                    handled.append(step)
                    continue
                try:
                    await remover.remove(step.removal.kind, step.removal.name)
                except DomainError as exc:
                    if exc.status_code != 404:
                        step.status = "FAILED"
                        step.error = exc.message
                        outcome.completed = False
                        break
            step.status = "DONE"
            handled.append(step)
        await self._forget(
            pod_id=pod_id,
            user_id=user_id,
            bundle_key=bundle_key,
            handled=handled,
            whole=outcome.completed,
        )
        return outcome

    async def _plan_uninstall(
        self, *, pod_id: UUID, user_id: UUID, bundle_key: str, drop_data: bool
    ) -> list[RemovalStep]:
        async with self._scope(pod_id, user_id) as scope:
            _install, rows = await _install_with_parts(scope.store, bundle_key)
            fingerprints = scope.fingerprints
            removals: list[PlannedRemoval] = []
            for row in rows:
                part = row.part
                current = await fingerprints.current(part.kind, part.name)
                removals.append(
                    plan_removal(
                        part,
                        current_hash=current.content_hash if current else None,
                        present=current is not None,
                        held_by=await scope.store.held_elsewhere(
                            bundle_key, part.kind, part.name
                        ),
                        drop_data=drop_data,
                        current_resource_id=current.resource_id if current else None,
                    )
                )
        return [RemovalStep(removal=item) for item in removal_order(removals)]

    async def _forget(
        self,
        *,
        pod_id: UUID,
        user_id: UUID,
        bundle_key: str,
        handled: Sequence[RemovalStep],
        whole: bool,
    ) -> None:
        """Forget the parts dealt with; the whole install once all were."""
        async with self._scope(pod_id, user_id) as scope:
            install = await scope.store.get_install(bundle_key)
            if install is None:
                return
            if whole:
                await scope.store.forget_install(install.id)
            else:
                for step in handled:
                    await scope.store.forget_part(
                        install.id, step.removal.kind, step.removal.name
                    )
            await scope.uow.commit()


async def _still_planned(remover: PartRemover, removal: PlannedRemoval) -> bool:
    """Whether the part is still the one the plan would delete. Gone already
    counts: the remover treats a missing part as removed."""
    current = await remover.current(removal.kind, removal.name)
    return current is None or still_as_recorded(
        content_hash=removal.content_hash,
        resource_id=removal.resource_id,
        current_hash=current.content_hash,
        current_resource_id=current.resource_id,
    )


async def _install_with_parts(
    store: InstallStore, bundle_key: str
) -> tuple[InstallRow, list[PartRow]]:
    install = await store.get_install(bundle_key)
    if install is None:
        raise BundleInstallNotFoundError(bundle_key)
    return install, await store.parts(install.id)


async def _install_with_views(
    scope: _Scope, pod_id: UUID, user_id: UUID, bundle_key: str
) -> tuple[InstallRow, list[PartView]]:
    """The install with each part's standing now: present, and edited."""
    install, rows = await _install_with_parts(scope.store, bundle_key)
    fingerprints = scope.fingerprints
    views: list[PartView] = []
    for row in rows:
        current = await fingerprints.current(row.part.kind, row.part.name)
        views.append(
            PartView(
                row=row,
                present=current is not None,
                edited=(
                    None
                    if current is None
                    else not still_as_recorded(
                        content_hash=row.part.content_hash,
                        resource_id=row.part.resource_id,
                        current_hash=current.content_hash,
                        current_resource_id=current.resource_id,
                    )
                ),
            )
        )
    return install, views


def _warnings(steps: Sequence[RemovalStep]) -> list[str]:
    """What the person should know is staying: edited or shared parts."""
    return [
        f"{step.removal.kind.value.capitalize()} '{step.removal.name}' stays: "
        f"{step.removal.reason}."
        for step in steps
        if step.removal.action is not RemovalAction.DELETE
    ]


__all__ = [
    "InstalledBundleUseCases",
    "PartView",
    "PartToRecord",
    "RemovalStep",
    "UninstallOutcome",
]
