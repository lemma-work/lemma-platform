"""Workflow run repository."""

from uuid import UUID
from collections.abc import Sequence
from typing import List, Optional

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, load_only

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.workflow.domain.ports import WorkflowRunRepository
from app.modules.workflow.domain.run import (
    WorkflowRunEntity,
    WorkflowRunStatus,
)
from app.modules.workflow.domain.wait import WorkflowRunWaitStatus, WorkflowRunWaitType
from app.modules.workflow.infrastructure.models import (
    WorkflowRunModel,
    WorkflowRunWaitModel,
)


class SqlAlchemyWorkflowRunRepository(WorkflowRunRepository):
    def __init__(self, uow: SqlAlchemyUnitOfWork):
        self.session: AsyncSession = uow.session

    def _to_entity(self, model: WorkflowRunModel) -> WorkflowRunEntity:
        return model.to_entity()

    def _to_summary_entity(self, model: WorkflowRunModel) -> WorkflowRunEntity:
        return WorkflowRunEntity(
            id=model.id,
            created_at=model.created_at,
            updated_at=model.updated_at,
            flow_id=model.flow_id,
            pod_id=model.pod_id,
            user_id=model.user_id,
            start_type=model.start_type,
            schedule_event_id=model.schedule_event_id,
            status=WorkflowRunStatus(model.status),
            current_node_id=model.current_node_id,
            error=model.error,
            failed_node_id=model.failed_node_id,
            started_at=model.started_at,
            completed_at=model.completed_at,
        )

    def _to_dict(self, entity: WorkflowRunEntity) -> dict:
        return {
            "flow_id": entity.flow_id,
            "pod_id": entity.pod_id,
            "user_id": entity.user_id,
            "start_type": entity.start_type,
            "schedule_event_id": entity.schedule_event_id,
            "start_payload": entity.start_payload,
            "status": entity.status.value,
            "current_node_id": entity.current_node_id,
            "execution_context": entity.execution_context.model_dump(mode="json"),
            "execution_stack": [
                f.model_dump(mode="json") for f in entity.execution_stack
            ],
            "step_history": [s.model_dump(mode="json") for s in entity.step_history],
            "error": entity.error,
            "failed_node_id": entity.failed_node_id,
            "started_at": entity.started_at,
            "completed_at": entity.completed_at,
        }

    async def create(self, run: WorkflowRunEntity) -> WorkflowRunEntity:
        data = self._to_dict(run)
        if run.id:
            data["id"] = run.id
        model = WorkflowRunModel(**data)
        self.session.add(model)
        await self.session.flush()
        run.id = model.id
        return self._to_entity(model)

    async def get(self, run_id: UUID) -> Optional[WorkflowRunEntity]:
        stmt = select(WorkflowRunModel).where(WorkflowRunModel.id == run_id)
        result = await self.session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_entity(model) if model else None

    async def get_for_update(self, run_id: UUID) -> Optional[WorkflowRunEntity]:
        """Row-locked read — serializes concurrent resumes/cancels."""
        stmt = (
            select(WorkflowRunModel)
            .where(WorkflowRunModel.id == run_id)
            .with_for_update()
        )
        result = await self.session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_entity(model) if model else None

    async def update(self, run: WorkflowRunEntity) -> WorkflowRunEntity:
        stmt = (
            update(WorkflowRunModel)
            .where(WorkflowRunModel.id == run.id)
            .values(**self._to_dict(run))
            # The row as written, in the same round trip: every advance ends in
            # this update, and a second SELECT for it was one statement per step.
            .returning(WorkflowRunModel)
            .execution_options(populate_existing=True)
        )
        model = (await self.session.execute(stmt)).scalar_one_or_none()
        return self._to_entity(model) if model else None

    async def list_by_flow(
        self,
        flow_id: UUID,
        *,
        limit: int = 100,
        cursor: UUID | None = None,
    ) -> tuple[List[WorkflowRunEntity], UUID | None]:
        stmt = (
            select(WorkflowRunModel)
            .options(
                load_only(
                    WorkflowRunModel.id,
                    WorkflowRunModel.flow_id,
                    WorkflowRunModel.pod_id,
                    WorkflowRunModel.user_id,
                    WorkflowRunModel.start_type,
                    WorkflowRunModel.schedule_event_id,
                    WorkflowRunModel.status,
                    WorkflowRunModel.current_node_id,
                    WorkflowRunModel.error,
                    WorkflowRunModel.failed_node_id,
                    WorkflowRunModel.started_at,
                    WorkflowRunModel.completed_at,
                    WorkflowRunModel.created_at,
                    WorkflowRunModel.updated_at,
                )
            )
            .where(WorkflowRunModel.flow_id == flow_id)
            .order_by(WorkflowRunModel.id.desc())
            .limit(limit + 1)
        )
        if cursor is not None:
            stmt = stmt.where(WorkflowRunModel.id < cursor)
        result = await self.session.execute(stmt)
        models = list(result.scalars().all())

        next_cursor = None
        if len(models) > limit:
            next_cursor = models[limit - 1].id
            models = models[:limit]

        return [self._to_summary_entity(m) for m in models], next_cursor

    async def list_by_pod(
        self,
        pod_id: UUID,
        *,
        limit: int = 100,
        cursor: UUID | None = None,
        statuses: List[str] | None = None,
        flow_id: UUID | None = None,
    ) -> tuple[List[WorkflowRunEntity], UUID | None]:
        """Recent runs across every workflow in a pod, newest first.

        The index and the pod home both want "what has been happening here",
        which used to mean one list request per workflow fanned out client-side.
        Run ids are UUIDv7, so id-descending *is* newest-first and the same
        cursor pagination as list_by_flow applies.
        """
        stmt = (
            select(WorkflowRunModel)
            .options(
                load_only(
                    WorkflowRunModel.id,
                    WorkflowRunModel.flow_id,
                    WorkflowRunModel.pod_id,
                    WorkflowRunModel.user_id,
                    WorkflowRunModel.start_type,
                    WorkflowRunModel.schedule_event_id,
                    WorkflowRunModel.status,
                    WorkflowRunModel.current_node_id,
                    WorkflowRunModel.error,
                    WorkflowRunModel.failed_node_id,
                    WorkflowRunModel.started_at,
                    WorkflowRunModel.completed_at,
                    WorkflowRunModel.created_at,
                    WorkflowRunModel.updated_at,
                )
            )
            .where(WorkflowRunModel.pod_id == pod_id)
            .order_by(WorkflowRunModel.id.desc())
            .limit(limit + 1)
        )
        if statuses:
            stmt = stmt.where(WorkflowRunModel.status.in_(statuses))
        if flow_id is not None:
            stmt = stmt.where(WorkflowRunModel.flow_id == flow_id)
        if cursor is not None:
            stmt = stmt.where(WorkflowRunModel.id < cursor)
        result = await self.session.execute(stmt)
        models = list(result.scalars().all())

        next_cursor = None
        if len(models) > limit:
            next_cursor = models[limit - 1].id
            models = models[:limit]

        return [self._to_summary_entity(m) for m in models], next_cursor

    async def list_summaries_by_ids(
        self, run_ids: Sequence[UUID]
    ) -> dict[UUID, WorkflowRunEntity]:
        """The runs behind a batch of waits, keyed by id.

        One statement rather than one read per wait: the caller is rendering an
        inbox, and a page of assignments used to be a page of sequential run
        reads on a single request.
        """
        if not run_ids:
            return {}
        stmt = (
            select(WorkflowRunModel)
            .options(
                load_only(
                    WorkflowRunModel.id,
                    WorkflowRunModel.flow_id,
                    WorkflowRunModel.pod_id,
                    WorkflowRunModel.user_id,
                    WorkflowRunModel.start_type,
                    WorkflowRunModel.schedule_event_id,
                    WorkflowRunModel.status,
                    WorkflowRunModel.current_node_id,
                    WorkflowRunModel.error,
                    WorkflowRunModel.failed_node_id,
                    WorkflowRunModel.started_at,
                    WorkflowRunModel.completed_at,
                    WorkflowRunModel.created_at,
                    WorkflowRunModel.updated_at,
                )
            )
            .where(WorkflowRunModel.id.in_(list(run_ids)))
        )
        result = await self.session.execute(stmt)
        return {
            model.id: self._to_summary_entity(model) for model in result.scalars().all()
        }

    async def find_by_schedule_event(
        self,
        *,
        flow_id: UUID,
        user_id: UUID,
        schedule_event_id: str,
    ) -> WorkflowRunEntity | None:
        stmt = select(WorkflowRunModel).where(
            WorkflowRunModel.flow_id == flow_id,
            WorkflowRunModel.user_id == user_id,
            WorkflowRunModel.schedule_event_id == schedule_event_id,
        )
        result = await self.session.execute(stmt)
        model = result.scalar_one_or_none()
        return self._to_entity(model) if model else None

    async def contexts_by_ids(
        self, run_ids: Sequence[UUID]
    ) -> dict[UUID, dict[str, object]]:
        """The stored execution context of each run, keyed by id.

        Kept out of every summary read on purpose -- it is the one column that
        grows with the run -- and fetched only for the runs whose workflow has
        a `run_title` to evaluate against it.
        """
        if not run_ids:
            return {}
        stmt = select(WorkflowRunModel.id, WorkflowRunModel.execution_context).where(
            WorkflowRunModel.id.in_(list(run_ids))
        )
        result = await self.session.execute(stmt)
        return {row[0]: row[1] or {} for row in result.all()}

    async def count_admitted(
        self, flow_id: UUID, *, excluding: UUID | None = None
    ) -> int:
        """Runs of a workflow in progress, not counting any still queued to
        start, nor any still on its entry form: nothing has run yet, and an
        abandoned "Run now" form would otherwise hold a place until it expired
        -- two of them wedged a workflow capped at two. Only the starter's own
        form: one assigned to a member is work the run is waiting on, and
        holds its place like any other step."""
        # Its own alias: the outer count reads runs too, and an unaliased inner
        # reference would correlate to that row instead of the wait's run.
        entry = aliased(WorkflowRunModel)
        on_entry_form = (
            select(entry.id)
            .where(
                entry.id == WorkflowRunWaitModel.run_id,
                # The only step so far is the form being waited on.
                func.jsonb_array_length(entry.step_history) == 1,
                entry.step_history[0]["node_id"].astext == WorkflowRunWaitModel.node_id,
            )
            .exists()
        )
        not_started = select(WorkflowRunWaitModel.run_id).where(
            WorkflowRunWaitModel.flow_id == flow_id,
            WorkflowRunWaitModel.status == WorkflowRunWaitStatus.ACTIVE.value,
            or_(
                WorkflowRunWaitModel.wait_type == WorkflowRunWaitType.QUEUED.value,
                and_(
                    WorkflowRunWaitModel.wait_type == WorkflowRunWaitType.HUMAN.value,
                    WorkflowRunWaitModel.assigned_pod_member_id.is_(None),
                    WorkflowRunWaitModel.assigned_role.is_(None),
                    on_entry_form,
                ),
            ),
        )
        stmt = (
            select(func.count())
            .select_from(WorkflowRunModel)
            .where(
                WorkflowRunModel.flow_id == flow_id,
                WorkflowRunModel.status.in_(
                    [WorkflowRunStatus.RUNNING.value, WorkflowRunStatus.WAITING.value]
                ),
                WorkflowRunModel.id.not_in(not_started),
            )
        )
        if excluding is not None:
            stmt = stmt.where(WorkflowRunModel.id != excluding)
        return int((await self.session.execute(stmt)).scalar_one())
