"""Durable state transitions for sandboxes and their provider instances.

Every write that advances a sandbox's compute is expressed here so the
ordering constraints live in one place. The important one: a provider object is
recorded *before* it is created, never after. A row describing a container that
may not exist is recoverable -- the sweeper reconciles it. A container with no
row is billable compute nobody owns.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from uuid import UUID, uuid7

from sqlalchemy import case, select, update
from sqlalchemy.orm import aliased
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.observability.product_metrics import record_sandbox_session
from app.modules.workspace.domain.sandbox import (
    DEFAULT_SLUG,
    Sandbox,
    SandboxDesiredState,
    SandboxInstance,
    SandboxInstanceState,
    SandboxKind,
    SandboxOwnerKind,
)
from app.modules.workspace.infrastructure.models import (
    SandboxInstanceModel,
    SandboxModel,
)


#: ``SandboxInstanceModel.provider`` for E2B (``E2BProvider.name``).
E2B_PROVIDER = "e2b"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SandboxRepository:
    def __init__(self, uow: SqlAlchemyUnitOfWork):
        self.uow = uow
        self.session = uow.session

    # ------------------------------------------------------------------
    # Lookup
    # ------------------------------------------------------------------

    async def get(self, sandbox_id: UUID) -> Sandbox | None:
        row = await self.session.get(SandboxModel, sandbox_id)
        return row.to_entity() if row is not None else None

    async def find_by_slug(
        self,
        *,
        kind: SandboxKind,
        owner_kind: SandboxOwnerKind,
        owner_id: UUID,
        slug: str,
    ) -> Sandbox | None:
        result = await self.session.execute(
            select(SandboxModel).where(
                SandboxModel.kind == kind.value,
                SandboxModel.owner_kind == owner_kind.value,
                SandboxModel.owner_id == owner_id,
                SandboxModel.slug == slug,
            )
        )
        row = result.scalar_one_or_none()
        return row.to_entity() if row is not None else None

    async def list_for_owner(
        self,
        *,
        kind: SandboxKind,
        owner_kind: SandboxOwnerKind,
        owner_id: UUID,
    ) -> tuple[Sandbox, ...]:
        result = await self.session.execute(
            select(SandboxModel)
            .where(
                SandboxModel.kind == kind.value,
                SandboxModel.owner_kind == owner_kind.value,
                SandboxModel.owner_id == owner_id,
                SandboxModel.desired_state != SandboxDesiredState.DELETED.value,
            )
            .order_by(SandboxModel.slug)
        )
        return tuple(row.to_entity() for row in result.scalars())

    # ------------------------------------------------------------------
    # Creation
    # ------------------------------------------------------------------

    async def ensure_row(
        self,
        *,
        sandbox_id: UUID,
        kind: SandboxKind,
        owner_kind: SandboxOwnerKind,
        owner_id: UUID,
        slug: str = DEFAULT_SLUG,
        display_name: str | None = None,
        profile_name: str = "",
        profile_digest: str = "",
        machine: Mapping[str, object] | None = None,
    ) -> Sandbox:
        """Get or create the durable identity. Idempotent by (kind, owner, slug).

        ``machine`` is the machine columns a new row starts with (size,
        template, visibility...); an existing row keeps its own.

        The explicit ``sandbox_id`` is what lets a caller pin the id to the
        owner id, which the pre-consolidation volume labels require in order to
        be adopted rather than orphaned.
        """

        existing = await self.find_by_slug(
            kind=kind, owner_kind=owner_kind, owner_id=owner_id, slug=slug
        )
        if existing is not None:
            return existing

        # Reading then inserting is a race, and a real one: concurrent function
        # invocations for the same pod all find nothing and all insert. Letting
        # the database arbitrate is the only version that is actually safe --
        # the unique index decides a winner and the losers read its row, rather
        # than one caller's request failing on a conflict it did not cause.
        now = utcnow()
        await self.session.execute(
            pg_insert(SandboxModel)
            .values(
                id=sandbox_id,
                kind=kind.value,
                owner_kind=owner_kind.value,
                owner_id=owner_id,
                slug=slug,
                display_name=display_name or slug.replace("-", " ").title(),
                profile_name=profile_name,
                profile_digest=profile_digest,
                desired_state=SandboxDesiredState.PRESENT.value,
                epoch=1,
                storage_generation=1,
                mounts=[],
                last_used_at=now,
                created_at=now,
                updated_at=now,
                **dict(machine or {}),
            )
            .on_conflict_do_nothing()
        )
        await self.session.flush()

        created = await self.find_by_slug(
            kind=kind, owner_kind=owner_kind, owner_id=owner_id, slug=slug
        )
        if created is None:  # pragma: no cover - the insert just succeeded
            raise RuntimeError(f"sandbox row for {owner_id}/{slug} vanished")
        return created

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def begin_instance(
        self,
        *,
        sandbox_id: UUID,
        provider: str,
        provider_id: str,
        provider_volume_id: str | None,
        epoch: int,
    ) -> SandboxInstance:
        """Record a provider object before asking the provider to create it.

        Written first and deliberately: the sweeper can destroy a container
        whose row says CREATING but which never appeared, whereas it cannot
        find a container it was never told about.
        """

        row = SandboxInstanceModel(
            id=uuid7(),
            sandbox_id=sandbox_id,
            epoch=epoch,
            provider=provider,
            provider_id=provider_id,
            provider_volume_id=provider_volume_id,
            state=SandboxInstanceState.CREATING.value,
        )
        self.session.add(row)
        await self.session.flush()
        return row.to_entity()

    async def mark_instance_ready(self, instance_id: UUID) -> None:
        await self.session.execute(
            update(SandboxInstanceModel)
            .where(SandboxInstanceModel.id == instance_id)
            .values(
                state=SandboxInstanceState.READY.value,
                ready_at=utcnow(),
                last_error=None,
            )
        )

    async def mark_instance_error(self, instance_id: UUID, error: str) -> None:
        await self.session.execute(
            update(SandboxInstanceModel)
            .where(SandboxInstanceModel.id == instance_id)
            .values(state=SandboxInstanceState.ERROR.value, last_error=error[:2000])
        )

    async def mark_instance_released(self, instance_id: UUID) -> None:
        now = utcnow()
        ended = await self._end_running_session(
            instance_id, state=SandboxInstanceState.RELEASED, now=now
        )
        if not ended:
            await self.session.execute(
                update(SandboxInstanceModel)
                .where(SandboxInstanceModel.id == instance_id)
                .values(state=SandboxInstanceState.RELEASED.value, released_at=now)
            )

    async def mark_instance_destroyed(self, instance_id: UUID) -> None:
        ended = await self._end_running_session(
            instance_id, state=SandboxInstanceState.DESTROYED, now=utcnow()
        )
        if not ended:
            await self.session.execute(
                update(SandboxInstanceModel)
                .where(SandboxInstanceModel.id == instance_id)
                .values(state=SandboxInstanceState.DESTROYED.value)
            )

    async def _end_running_session(
        self, instance_id: UUID, *, state: SandboxInstanceState, now: datetime
    ) -> bool:
        """Move a READY instance to ``state`` and time the session it ends.

        Conditional on READY so a session is timed once: releasing a row that
        is already released (or destroying one that was) ends nothing. Only
        E2B is timed -- it is the provider whose running time is billed.
        """
        values: dict[str, object] = {"state": state.value}
        if state is SandboxInstanceState.RELEASED:
            values["released_at"] = now
        row = (
            await self.session.execute(
                update(SandboxInstanceModel)
                .where(
                    SandboxInstanceModel.id == instance_id,
                    SandboxInstanceModel.state == SandboxInstanceState.READY.value,
                )
                .values(**values)
                .returning(SandboxInstanceModel.provider, SandboxInstanceModel.ready_at)
            )
        ).one_or_none()
        if row is None:
            return False
        provider, ready_at = row
        if provider == E2B_PROVIDER and ready_at is not None:
            record_sandbox_session((now - ready_at).total_seconds())
        return True

    async def claim_for_destroy(
        self, sandbox_id: UUID, *, expected_epoch: int | None
    ) -> SandboxInstance | None:
        """The instance a destroy may act on; with an epoch, claimed atomically.

        Without ``expected_epoch`` this is the current instance, unchanged.

        With one, it is a compare-and-set: the instance is marked DESTROYED
        only if it is still the sandbox's current one, at that epoch, and not
        already destroyed -- in one statement, so two callers holding the same
        stale handle cannot both win, and a caller whose handle predates a
        replacement claims nothing. Returns None when the claim fails.

        Marked before the provider call rather than after, unlike the
        unconditional path, because the mark *is* the claim. A provider call
        that then fails leaves a container behind a DESTROYED row; the next
        ensure inspects the name and adopts it if it is still there.
        """
        if expected_epoch is None:
            return await self.current_instance(sandbox_id)
        current_epoch = (
            select(SandboxModel.epoch)
            .where(SandboxModel.id == sandbox_id)
            .scalar_subquery()
        )
        # The state the claim replaced. A subquery in RETURNING reads the
        # statement's snapshot, so this is the row as it was before the update
        # -- which is what says whether the claim ended a running session.
        before = aliased(SandboxInstanceModel)
        prior_state = (
            select(before.state)
            .where(before.id == SandboxInstanceModel.id)
            .scalar_subquery()
        )
        result = await self.session.execute(
            update(SandboxInstanceModel)
            .where(
                SandboxInstanceModel.sandbox_id == sandbox_id,
                SandboxInstanceModel.epoch == expected_epoch,
                SandboxInstanceModel.epoch == current_epoch,
                SandboxInstanceModel.state != SandboxInstanceState.DESTROYED.value,
            )
            .values(state=SandboxInstanceState.DESTROYED.value)
            .returning(SandboxInstanceModel, prior_state)
        )
        claimed = result.one_or_none()
        if claimed is None:
            return None
        row, was = claimed
        # The claim is what ends a READY E2B session on this path, so it is
        # where the session is timed; the later mark finds it DESTROYED and
        # times nothing, so the session is counted once.
        if (
            was == SandboxInstanceState.READY.value
            and row.provider == E2B_PROVIDER
            and row.ready_at is not None
        ):
            record_sandbox_session((utcnow() - row.ready_at).total_seconds())
        return row.to_entity()

    async def current_instance(self, sandbox_id: UUID) -> SandboxInstance | None:
        """The instance at the sandbox's current epoch, whatever its state."""

        sandbox = await self.session.get(SandboxModel, sandbox_id)
        if sandbox is None:
            return None
        result = await self.session.execute(
            select(SandboxInstanceModel).where(
                SandboxInstanceModel.sandbox_id == sandbox_id,
                SandboxInstanceModel.epoch == sandbox.epoch,
            )
        )
        row = result.scalar_one_or_none()
        return row.to_entity() if row is not None else None

    async def list_reclaimable_instances(
        self, *, provider: str
    ) -> tuple[SandboxInstance, ...]:
        """Instances the provider may still be holding compute for."""

        result = await self.session.execute(
            select(SandboxInstanceModel).where(
                SandboxInstanceModel.provider == provider,
                SandboxInstanceModel.state.in_(
                    (
                        SandboxInstanceState.CREATING.value,
                        SandboxInstanceState.READY.value,
                        SandboxInstanceState.ERROR.value,
                    )
                ),
            )
        )
        return tuple(row.to_entity() for row in result.scalars())

    async def bump_epoch(self, sandbox_id: UUID) -> int:
        """Advance the fence so a new container gets a name nothing else holds."""

        result = await self.session.execute(
            update(SandboxModel)
            .where(SandboxModel.id == sandbox_id)
            .values(epoch=SandboxModel.epoch + 1, updated_at=utcnow())
            .returning(SandboxModel.epoch)
        )
        return int(result.scalar_one())

    async def bump_storage_generation(self, sandbox_id: UUID) -> int:
        """Record that the durable disk was replaced, so agents are told."""

        result = await self.session.execute(
            update(SandboxModel)
            .where(SandboxModel.id == sandbox_id)
            .values(
                storage_generation=SandboxModel.storage_generation + 1,
                updated_at=utcnow(),
            )
            .returning(SandboxModel.storage_generation)
        )
        return int(result.scalar_one())

    async def set_provider_volume(self, sandbox_id: UUID, volume_id: str) -> None:
        """Pin the volume this sandbox owns, once it is adopted or created."""

        await self.session.execute(
            update(SandboxModel)
            .where(SandboxModel.id == sandbox_id)
            .values(provider_volume_id=volume_id, updated_at=utcnow())
        )

    async def set_profile(self, sandbox_id: UUID, *, name: str, digest: str) -> None:
        await self.session.execute(
            update(SandboxModel)
            .where(SandboxModel.id == sandbox_id)
            .values(profile_name=name, profile_digest=digest, updated_at=utcnow())
        )

    async def set_desired_state(
        self, sandbox_id: UUID, state: SandboxDesiredState
    ) -> None:
        await self.session.execute(
            update(SandboxModel)
            .where(SandboxModel.id == sandbox_id)
            .values(desired_state=state.value, updated_at=utcnow())
        )

    async def release_if_still_idle(
        self, sandbox_id: UUID, *, idle_before: datetime
    ) -> bool:
        """Mark it released only while it is still present and still idle.

        One conditional UPDATE, as `mark_in_use` is: a renewal recorded after
        the sweep looked (which stamps `last_used_at`) makes this a no-op
        rather than being overwritten by the sweep's stale answer.
        """
        result = await self.session.execute(
            update(SandboxModel)
            .where(
                SandboxModel.id == sandbox_id,
                SandboxModel.desired_state == SandboxDesiredState.PRESENT.value,
                SandboxModel.last_used_at < idle_before,
            )
            .values(
                desired_state=SandboxDesiredState.RELEASED.value, updated_at=utcnow()
            )
        )
        return result.rowcount == 1

    async def touch(self, sandbox_id: UUID) -> None:
        """Activity, which is what idle reclamation is measured against."""

        await self.session.execute(
            update(SandboxModel)
            .where(SandboxModel.id == sandbox_id)
            .values(last_used_at=utcnow())
        )

    async def mark_in_use(
        self, sandbox_id: UUID, instance_id: UUID | None, *, resumed: bool = False
    ) -> None:
        """Record that this sandbox is serving again, not merely that it was used.

        Adopting a sandbox is a state change, and the resume path treated it as
        a read: only a full provision wrote `PRESENT` back, so after the first
        release the row kept saying RELEASED however many times the sandbox was
        resumed and used. `list_idle` selects on `desired_state == PRESENT`, so
        the sandbox went invisible to idle release for the rest of its life --
        nothing stopped its compute, it ran until the provider's own timeout,
        and on E2B the action at that timeout was to delete it.

        Folded into the same statement as the activity stamp because that write
        already happens on this path, so correcting the state costs nothing
        extra, and because doing it as one conditional UPDATE rather than
        read-then-write leaves no window for a concurrent release to be undone
        by a stale value.

        ``resumed``: the instance was stopped and has just been started again.
        Its running clock restarts whatever the row said. E2B pauses a sandbox
        on its own timeout while the row stays READY, so "only when it was not
        READY" kept the old ``ready_at``, and the meter opened the resumed
        session at the pause -- billing every paused hour.
        """
        await self.session.execute(
            update(SandboxModel)
            .where(SandboxModel.id == sandbox_id)
            .values(
                last_used_at=utcnow(),
                desired_state=SandboxDesiredState.PRESENT.value,
                updated_at=utcnow(),
            )
        )
        if instance_id is None:
            return
        # Never resurrect an instance that is finished with. A destroyed row
        # describes a provider object that is gone, and marking it ready would
        # point the next ensure at nothing.
        await self.session.execute(
            update(SandboxInstanceModel)
            .where(
                SandboxInstanceModel.id == instance_id,
                SandboxInstanceModel.state != SandboxInstanceState.DESTROYED.value,
            )
            .values(
                state=SandboxInstanceState.READY.value,
                last_error=None,
                # A resume starts a new running session: restart its clock,
                # or the meter and the next release would time the paused
                # hours as well.
                ready_at=utcnow()
                if resumed
                else case(
                    (
                        SandboxInstanceModel.state != SandboxInstanceState.READY.value,
                        utcnow(),
                    ),
                    else_=SandboxInstanceModel.ready_at,
                ),
            )
        )

    async def list_idle(
        self, *, idle_before: datetime, limit: int = 100
    ) -> tuple[Sandbox, ...]:
        result = await self.session.execute(
            select(SandboxModel)
            .where(
                SandboxModel.desired_state == SandboxDesiredState.PRESENT.value,
                SandboxModel.last_used_at < idle_before,
            )
            .order_by(SandboxModel.last_used_at)
            .limit(limit)
        )
        return tuple(row.to_entity() for row in result.scalars())
