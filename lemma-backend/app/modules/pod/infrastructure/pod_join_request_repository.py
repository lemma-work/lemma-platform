"""Pod join requests: who asked to join which pod, and what became of it."""

from __future__ import annotations

from datetime import datetime
from typing import Optional, Sequence, Tuple
from uuid import UUID

from sqlalchemy import func, select

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.identity.contracts import OrganizationRole
from app.modules.identity.contracts.orm import OrganizationMember, User
from app.modules.pod.domain.pod_entities import (
    PodJoinRequestEntity,
    PodJoinRequestStatus,
)
from app.modules.pod.domain.ports import PodJoinRequestRepositoryPort
from app.modules.pod.infrastructure.models import PodJoinRequest
from app.modules.pod.infrastructure.pod_work import stage_pod_work


class PodJoinRequestRepository(PodJoinRequestRepositoryPort):
    """Pod join-request repository implementation local to pod module."""

    def __init__(
        self,
        uow: SqlAlchemyUnitOfWork,
    ):
        self.uow = uow
        self.session = uow.session

    async def _collect_events(self, entity: PodJoinRequestEntity) -> None:
        if hasattr(entity, "collect_events"):
            events = entity.collect_events()
            if events:
                self.uow.collect_events(events)
                await stage_pod_work(self.uow, events)

    def _persistence_data(self, entity: PodJoinRequestEntity) -> dict:
        # user_email / user_name are display-only and have no columns.
        return entity.model_dump(exclude={"user_email", "user_name"})

    @staticmethod
    def _entity_with_user(
        instance: PodJoinRequest, user: Optional[User]
    ) -> PodJoinRequestEntity:
        entity = instance.to_entity()
        if user is not None:
            entity.user_email = user.email
            name = " ".join(part for part in [user.first_name, user.last_name] if part)
            entity.user_name = name or None
        return entity

    async def create(self, entity: PodJoinRequestEntity) -> PodJoinRequestEntity:
        instance = PodJoinRequest(**self._persistence_data(entity))
        self.session.add(instance)
        await self.session.flush()
        await self._collect_events(entity)
        return instance.to_entity()

    async def update(self, entity: PodJoinRequestEntity) -> PodJoinRequestEntity:
        stmt = select(PodJoinRequest).where(PodJoinRequest.id == entity.id)
        result = await self.session.execute(stmt)
        instance = result.scalars().first()
        if not instance:
            raise ValueError(f"PodJoinRequest {entity.id} not found")

        data = entity.model_dump(exclude_unset=True)
        for key, value in data.items():
            if key in {"id", "created_at", "updated_at"}:
                continue
            if hasattr(instance, key):
                setattr(instance, key, value)

        await self.session.flush()
        await self._collect_events(entity)
        return instance.to_entity()

    async def get(
        self, id: UUID, *, lock: bool = False
    ) -> Optional[PodJoinRequestEntity]:
        stmt = (
            select(PodJoinRequest, User)
            .outerjoin(User, PodJoinRequest.user_id == User.id)
            .where(PodJoinRequest.id == id)
        )
        if lock:  # the request row only: the user side of the join may be null
            stmt = stmt.with_for_update(of=PodJoinRequest)
        row = (await self.session.execute(stmt)).first()
        if not row:
            return None
        instance, user = row
        return self._entity_with_user(instance, user)

    async def get_pending_by_pod_and_user(
        self, pod_id: UUID, user_id: UUID, *, lock: bool = False
    ) -> Optional[PodJoinRequestEntity]:
        return await self.get_latest_by_pod_and_user(
            pod_id, user_id, status=PodJoinRequestStatus.PENDING, lock=lock
        )

    async def get_latest_by_pod_and_user(
        self,
        pod_id: UUID,
        user_id: UUID,
        *,
        status: PodJoinRequestStatus | None = None,
        lock: bool = False,
    ) -> Optional[PodJoinRequestEntity]:
        stmt = (
            select(PodJoinRequest, User)
            .outerjoin(User, PodJoinRequest.user_id == User.id)
            .where(PodJoinRequest.pod_id == pod_id, PodJoinRequest.user_id == user_id)
            .order_by(PodJoinRequest.created_at.desc())
        )
        if status is not None:
            stmt = stmt.where(PodJoinRequest.status == status)
        if lock:
            stmt = stmt.with_for_update(of=PodJoinRequest)
        row = (await self.session.execute(stmt)).first()
        if not row:
            return None
        instance, user = row
        return self._entity_with_user(instance, user)

    async def count_by_user_since(self, user_id: UUID, since: datetime) -> int:
        requests = await self.session.scalar(
            select(func.count())
            .select_from(PodJoinRequest)
            .where(
                PodJoinRequest.user_id == user_id, PodJoinRequest.created_at >= since
            )
        )
        asked_in_org = (
            select(PodJoinRequest.id)
            .where(
                PodJoinRequest.user_id == user_id,
                PodJoinRequest.organization_id == OrganizationMember.organization_id,
                PodJoinRequest.created_at >= since,
            )
            .exists()
        )
        joined_without_asking = await self.session.scalar(
            select(func.count())
            .select_from(OrganizationMember)
            .where(
                OrganizationMember.user_id == user_id,
                OrganizationMember.role == OrganizationRole.ORG_MEMBER.value,
                OrganizationMember.created_at >= since,
                ~asked_in_org,
            )
        )
        return int(requests or 0) + int(joined_without_asking or 0)

    async def list_by_pod(
        self,
        pod_id: UUID,
        *,
        status: PodJoinRequestStatus | None = None,
        limit: int = 100,
        cursor: Optional[str] = None,
    ) -> Tuple[Sequence[PodJoinRequestEntity], Optional[str]]:
        query = (
            select(PodJoinRequest, User)
            .outerjoin(User, PodJoinRequest.user_id == User.id)
            .where(PodJoinRequest.pod_id == pod_id)
        )
        if status is not None:
            query = query.where(PodJoinRequest.status == status)
        if cursor:
            query = query.where(PodJoinRequest.id > UUID(cursor))
        query = query.order_by(PodJoinRequest.id).limit(limit + 1)

        rows = list((await self.session.execute(query)).all())

        next_cursor = None
        if len(rows) > limit:
            next_cursor = str(rows[limit - 1][0].id)
            rows = rows[:limit]

        return [
            self._entity_with_user(instance, user) for instance, user in rows
        ], next_cursor
