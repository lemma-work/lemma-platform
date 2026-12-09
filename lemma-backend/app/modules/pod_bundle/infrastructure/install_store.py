"""Reading and writing a pod's install records, on a caller's session.

Every write here is a row about a part, never the part: removing a part is
``part_removal``'s, through the part's own module.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from lemma_pod_bundle.limits import MAX_IMPORT_PLAN_STEPS
from sqlalchemy import and_, case, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.pod_bundle.domain.install_parts import (
    PartOrigin,
    RecordedPart,
)
from app.modules.pod_bundle.domain.state import StepKind
from app.modules.pod_bundle.infrastructure.models import (
    PodBundleInstall,
    PodBundleInstallPart,
)


@dataclass(frozen=True)
class InstallRow:
    """One installed bundle, without its parts."""

    id: UUID
    bundle_key: str
    version: str | None
    digest: str | None
    installed_by: UUID | None
    created_at: datetime
    updated_at: datetime
    part_count: int


@dataclass(frozen=True)
class PartRow:
    """One recorded part, as stored."""

    part: RecordedPart
    created_at: datetime


@dataclass(frozen=True)
class PartWrite:
    """A part to record: what it is, where it came from, its fingerprint now."""

    kind: StepKind
    name: str
    origin: PartOrigin
    resource_id: UUID | None
    content_hash: str | None


def _install_row(model: PodBundleInstall, part_count: int) -> InstallRow:
    return InstallRow(
        id=model.id,
        bundle_key=model.bundle_key,
        version=model.version,
        digest=model.digest,
        installed_by=model.installed_by,
        created_at=model.created_at,
        updated_at=model.updated_at,
        part_count=part_count,
    )


def _part(model: PodBundleInstallPart) -> RecordedPart:
    return RecordedPart(
        kind=StepKind(model.kind),
        name=model.name,
        origin=PartOrigin(model.origin),
        content_hash=model.content_hash,
        resource_id=model.resource_id,
    )


# A pod holds a handful of bundles; this bounds the listing all the same. A
# part is one plan step, so an install records at most a plan's worth.
MAX_INSTALLS_PER_POD = 500


class InstallStore:
    """The install tables, for one pod."""

    def __init__(self, session: AsyncSession, pod_id: UUID):
        self._session = session
        self._pod_id = pod_id

    async def list_installs(self) -> list[InstallRow]:
        installs = list(
            await self._session.scalars(
                select(PodBundleInstall)
                .where(PodBundleInstall.pod_id == self._pod_id)
                .order_by(PodBundleInstall.bundle_key)
                .limit(MAX_INSTALLS_PER_POD)
            )
        )
        counts = await self._part_counts([install.id for install in installs])
        return [
            _install_row(install, counts.get(install.id, 0)) for install in installs
        ]

    async def _part_counts(self, install_ids: list[UUID]) -> dict[UUID, int]:
        rows = await self._session.execute(
            select(PodBundleInstallPart.install_id, func.count())
            .where(PodBundleInstallPart.install_id.in_(install_ids))
            .group_by(PodBundleInstallPart.install_id)
        )
        return {install_id: int(count) for install_id, count in rows.tuples()}

    async def _install(self, bundle_key: str) -> PodBundleInstall | None:
        return await self._session.scalar(
            select(PodBundleInstall).where(
                PodBundleInstall.pod_id == self._pod_id,
                PodBundleInstall.bundle_key == bundle_key,
            )
        )

    async def get_install(self, bundle_key: str) -> InstallRow | None:
        model = await self._install(bundle_key)
        if model is None:
            return None
        count = await self._session.scalar(
            select(func.count()).where(PodBundleInstallPart.install_id == model.id)
        )
        return _install_row(model, int(count or 0))

    async def parts(self, install_id: UUID) -> list[PartRow]:
        rows = await self._session.scalars(
            select(PodBundleInstallPart)
            .where(PodBundleInstallPart.install_id == install_id)
            .order_by(PodBundleInstallPart.kind, PodBundleInstallPart.name)
            .limit(MAX_IMPORT_PLAN_STEPS)
        )
        return [
            PartRow(part=_part(model), created_at=model.created_at) for model in rows
        ]

    async def recorded(self, bundle_key: str) -> list[RecordedPart] | None:
        """The parts recorded for ``bundle_key``, or ``None`` when it is not
        installed here."""
        install = await self._install(bundle_key)
        if install is None:
            return None
        return [row.part for row in await self.parts(install.id)]

    async def held_elsewhere(
        self, bundle_key: str, kind: StepKind, name: str
    ) -> list[str]:
        """The other installs in the pod that record this part."""
        rows = await self._session.scalars(
            select(PodBundleInstall.bundle_key)
            .join(
                PodBundleInstallPart,
                PodBundleInstallPart.install_id == PodBundleInstall.id,
            )
            .where(
                PodBundleInstallPart.pod_id == self._pod_id,
                PodBundleInstallPart.kind == kind.value,
                PodBundleInstallPart.name == name,
                PodBundleInstall.bundle_key != bundle_key,
            )
            .limit(MAX_INSTALLS_PER_POD)
        )
        return sorted(set(rows))

    async def made_elsewhere(
        self, bundle_key: str, kind: StepKind, name: str
    ) -> list[str]:
        """The other installs in the pod that record this part as made by them."""
        rows = await self._session.scalars(
            select(PodBundleInstall.bundle_key)
            .join(
                PodBundleInstallPart,
                PodBundleInstallPart.install_id == PodBundleInstall.id,
            )
            .where(
                PodBundleInstallPart.pod_id == self._pod_id,
                PodBundleInstallPart.kind == kind.value,
                PodBundleInstallPart.name == name,
                PodBundleInstallPart.origin == PartOrigin.CREATED.value,
                PodBundleInstall.bundle_key != bundle_key,
            )
            .limit(MAX_INSTALLS_PER_POD)
        )
        return sorted(set(rows))

    async def ensure_install(
        self,
        bundle_key: str,
        *,
        version: str | None,
        digest: str | None,
        installed_by: UUID,
    ) -> UUID:
        """The install's id, creating it, or noting the new version on it."""
        now = datetime.now(timezone.utc)
        statement = (
            insert(PodBundleInstall)
            .values(
                pod_id=self._pod_id,
                bundle_key=bundle_key,
                version=version,
                digest=digest,
                installed_by=installed_by,
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_update(
                constraint="uq_pod_bundle_installs_key",
                set_={
                    "version": func.coalesce(version, PodBundleInstall.version),
                    "digest": func.coalesce(digest, PodBundleInstall.digest),
                    "updated_at": now,
                },
            )
            .returning(PodBundleInstall.id)
        )
        return (await self._session.execute(statement)).scalar_one()

    async def record_part(self, install_id: UUID, write: PartWrite) -> None:
        """Record one part, by the merge rule of the API (``RecordInstallParts``).

        ``created`` overwrites: the import wrote this content, so this is now
        what "unchanged" means -- except the origin of a part recorded
        ``adopted``, which stays adopted while it is the same resource: the
        pod's own part never becomes the bundle's to delete, whichever import
        path rewrote it (one deleted and made again by the import is new, and
        is the bundle's). ``adopted`` only fills a gap: a part already
        recorded keeps its origin and fingerprint, so re-importing over an
        edit cannot pass the edit off as the bundle's."""
        values = {
            "install_id": install_id,
            "pod_id": self._pod_id,
            "kind": write.kind.value,
            "name": write.name,
            "resource_id": write.resource_id,
            "origin": write.origin.value,
            "content_hash": write.content_hash,
            "created_at": datetime.now(timezone.utc),
        }
        statement = insert(PodBundleInstallPart).values(**values)
        if write.origin is PartOrigin.CREATED:
            stays_adopted = and_(
                PodBundleInstallPart.origin == PartOrigin.ADOPTED.value,
                PodBundleInstallPart.resource_id == statement.excluded.resource_id,
            )
            statement = statement.on_conflict_do_update(
                constraint="uq_pod_bundle_install_parts_part",
                set_={
                    "origin": case(
                        (stays_adopted, PartOrigin.ADOPTED.value),
                        else_=write.origin.value,
                    ),
                    "content_hash": write.content_hash,
                    "resource_id": write.resource_id,
                },
            )
        else:
            statement = statement.on_conflict_do_nothing(
                constraint="uq_pod_bundle_install_parts_part"
            )
        await self._session.execute(statement)

    async def claim_part(self, install_id: UUID, write: PartWrite) -> None:
        """Record one part as made by the bundle, whatever it was recorded as:
        a person saying the part is the bundle's (``InstalledBundleUseCases.
        claim_parts``), unlike an import, which never turns ``adopted`` into
        ``created`` (:meth:`record_part`). Fingerprinted now."""
        statement = insert(PodBundleInstallPart).values(
            install_id=install_id,
            pod_id=self._pod_id,
            kind=write.kind.value,
            name=write.name,
            resource_id=write.resource_id,
            origin=PartOrigin.CREATED.value,
            content_hash=write.content_hash,
            created_at=datetime.now(timezone.utc),
        )
        await self._session.execute(
            statement.on_conflict_do_update(
                constraint="uq_pod_bundle_install_parts_part",
                set_={
                    "origin": PartOrigin.CREATED.value,
                    "content_hash": write.content_hash,
                    "resource_id": write.resource_id,
                },
            )
        )

    async def forget_part(self, install_id: UUID, kind: StepKind, name: str) -> None:
        await self._session.execute(
            delete(PodBundleInstallPart).where(
                PodBundleInstallPart.install_id == install_id,
                PodBundleInstallPart.kind == kind.value,
                PodBundleInstallPart.name == name,
            )
        )

    async def forget_install(self, install_id: UUID) -> None:
        """Delete the install; its parts' rows go with it (cascade)."""
        await self._session.execute(
            delete(PodBundleInstall).where(PodBundleInstall.id == install_id)
        )


__all__ = ["InstallRow", "InstallStore", "PartRow", "PartWrite"]
