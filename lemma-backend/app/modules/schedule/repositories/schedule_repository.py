"""Schedule repository implementation."""

from datetime import datetime
from typing import Any, List, Optional
from uuid import UUID

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import selectinload

from app.modules.schedule.domain.errors import ScheduleNotFoundError
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.authorization.context import Context, ResourceType, ResourceVisibility
from app.core.authorization.grants import delete_resource_sharing_grants
from app.core.authorization.permissions import Permissions
from app.core.authorization.sql_actions import (
    allowed_actions_contains,
    allowed_actions_expr,
)
from app.modules.schedule.domain.events.schedule import ScheduleCreated
from app.modules.schedule.domain.interfaces import (
    ScheduleRepository as ScheduleRepositoryInterface,
)
from app.modules.schedule.domain.schedule import (
    ScheduleEntity,
    ScheduleType,
)
from app.modules.schedule.domain.value_objects import (
    DatastoreOperation,
    parse_datastore_operation,
)
from app.modules.schedule.infrastructure.models.schedule import Schedule
from app.modules.schedule.repositories.last_fire import with_last_fire
from app.modules.schedule.repositories.schedule_filters import list_filters
from app.modules.schedule.repositories.change_subscription import (
    sync_trigger_subscription,
)
from app.modules.schedule.repositories.time_arming import (
    arm_time_fire,
    cursor_for,
    recompute_cursor,
)
from app.core.log.log import get_logger
from app.modules.schedule.repositories.schedule_config_sql import (
    datastore_operations_array,
)

logger = get_logger(__name__)

#: How many schedules one provider-webhook match may fan out to. Generous
#: relative to the one row this is expected to find, low enough that a data
#: problem cannot turn one inbound webhook into an unbounded read.
_CONFIG_MATCH_LIMIT = 50


class ScheduleRepository(ScheduleRepositoryInterface):
    """Schedule repository implementation."""

    def __init__(
        self,
        uow: SqlAlchemyUnitOfWork,
    ):
        self.uow = uow
        self.session = uow.session

    async def create(self, entity: ScheduleEntity) -> ScheduleEntity:
        """Create a new schedule."""
        schedule = Schedule(
            id=entity.id,
            user_id=entity.user_id,
            pod_id=entity.pod_id,
            name=entity.name,
            schedule_type=entity.schedule_type,
            agent_id=entity.agent_id,
            workflow_id=entity.workflow_id,
            config=entity.config,
            instruction=entity.instruction,
            filter_instruction=entity.filter_instruction,
            filter_output_schema=entity.filter_output_schema,
            include_outside_rows=entity.include_outside_rows,
            pod_connector_slug=entity.pod_connector_slug,
            kind=entity.kind,
            pod_account_id=entity.pod_account_id,
            connector_trigger_id=entity.connector_trigger_id,
            visibility=entity.visibility,
            is_active=entity.is_active,
            is_internal=entity.is_internal,
            created_by_workload_id=entity.created_by_workload_id,
            next_fire_at=cursor_for(
                entity.config,
                is_active=entity.is_active,
                schedule_type=entity.schedule_type,
            ),
        )
        self.session.add(schedule)
        await self.session.flush()
        await sync_trigger_subscription(self.uow, schedule.id, schedule)
        if schedule.next_fire_at is not None:
            await arm_time_fire(
                self.session,
                schedule_id=schedule.id,
                pod_id=schedule.pod_id,
                fire_at=schedule.next_fire_at,
            )
        created = await self.get(schedule.id)
        if created is None:
            # Removed in this transaction between the insert and the read.
            raise ScheduleNotFoundError()
        # `ScheduleCreated` has existed since the module was written and nothing
        # ever published it. Raised here rather than in the service because this
        # is the single write path, and the row exists by now -- so an event that
        # fires is an event that committed.
        self.uow.collect_events(
            [
                ScheduleCreated(
                    schedule_id=created.id,
                    schedule_type=created.schedule_type,
                    user_id=created.user_id,
                    pod_id=created.pod_id,
                    config=created.config or {},
                )
            ]
        )
        return created

    def _to_entity_with_allowed_actions(
        self,
        model: Schedule,
        allowed_actions: list[str] | tuple[str, ...] | None = None,
    ) -> ScheduleEntity:
        entity = model.to_entity()
        if allowed_actions is not None:
            entity.allowed_actions = list(allowed_actions)
        return entity

    async def get(
        self,
        schedule_id: UUID,
        ctx: Context | None = None,
    ) -> Optional[ScheduleEntity]:
        """Get a schedule by ID."""
        if ctx is None:
            stmt = (
                select(Schedule)
                .options(selectinload(Schedule.agent), selectinload(Schedule.workflow))
                .where(Schedule.id == schedule_id)
            )
            result = await self.session.execute(stmt)
            schedule = result.scalar_one_or_none()
            return await self._shown(schedule.to_entity()) if schedule else None
        actions = allowed_actions_expr(
            ctx=ctx,
            resource_type=ResourceType.SCHEDULE,
            resource_id_col=Schedule.id,
            pod_id_col=Schedule.pod_id,
            owner_user_id_col=Schedule.user_id,
            visibility_col=Schedule.visibility,
        )
        stmt = (
            select(Schedule, actions)
            .options(selectinload(Schedule.agent), selectinload(Schedule.workflow))
            .where(Schedule.id == schedule_id)
        )
        result = await self.session.execute(stmt)
        row = result.one_or_none()
        if row is None:
            return None
        return await self._shown(self._to_entity_with_allowed_actions(row[0], row[1]))

    async def _shown(self, entity: ScheduleEntity) -> ScheduleEntity:
        await with_last_fire(self.session, [entity])
        return entity

    async def get_for_update(self, schedule_id: UUID) -> ScheduleEntity | None:
        """Lock a schedule and read it fresh, not a copy the session holds."""
        stmt = select(Schedule).where(Schedule.id == schedule_id).with_for_update()
        model = await self.session.scalar(
            stmt.execution_options(populate_existing=True)
        )
        return model.to_entity() if model is not None else None

    async def deactivate_if_active(
        self, schedule_id: UUID, *, reason: str = "consecutive_failures"
    ) -> bool:
        """Deactivate once; callers hold the schedule row lock."""
        return await self.pause(schedule_id, reason=reason)

    async def pause(self, schedule_id: UUID, *, reason: str) -> bool:
        """The platform turns a schedule off, saying why. False if it already was."""
        changed = (
            await self.session.execute(
                update(Schedule)
                .where(Schedule.id == schedule_id, Schedule.is_active.is_(True))
                .values(is_active=False, paused_reason=reason)
                .returning(Schedule.pod_id, Schedule.schedule_type)
            )
        ).one_or_none()
        if changed is not None:
            await sync_trigger_subscription(self.uow, schedule_id, changed)
        return changed is not None

    async def lock_breaker_candidates(self, threshold: int) -> list[ScheduleEntity]:
        """Lock active schedules whose persisted failure streak already tripped."""
        rows = await self.session.scalars(
            select(Schedule)
            .where(
                Schedule.is_active.is_(True),
                Schedule.consecutive_failures >= threshold,
            )
            .order_by(Schedule.id)
            .with_for_update()
        )
        return [row.to_entity() for row in rows.all()]

    async def get_by_name(
        self,
        *,
        pod_id: UUID,
        name: str,
        ctx: Context | None = None,
    ) -> Optional[ScheduleEntity]:
        """Get a non-internal schedule by pod-scoped name."""
        if ctx is None:
            stmt = (
                select(Schedule)
                .options(selectinload(Schedule.agent), selectinload(Schedule.workflow))
                .where(
                    Schedule.pod_id == pod_id,
                    Schedule.name == name,
                    Schedule.is_internal.is_(False),
                )
            )
            result = await self.session.execute(stmt)
            schedule = result.scalar_one_or_none()
            return await self._shown(schedule.to_entity()) if schedule else None

        actions = allowed_actions_expr(
            ctx=ctx,
            resource_type=ResourceType.SCHEDULE,
            resource_id_col=Schedule.id,
            pod_id_col=Schedule.pod_id,
            owner_user_id_col=Schedule.user_id,
            visibility_col=Schedule.visibility,
        )
        stmt = (
            select(Schedule, actions)
            .options(selectinload(Schedule.agent), selectinload(Schedule.workflow))
            .where(
                Schedule.pod_id == pod_id,
                Schedule.name == name,
                Schedule.is_internal.is_(False),
                allowed_actions_contains(actions, Permissions.SCHEDULE_READ),
            )
        )
        result = await self.session.execute(stmt)
        row = result.one_or_none()
        if row is None:
            return None
        return await self._shown(self._to_entity_with_allowed_actions(row[0], row[1]))

    async def update(self, schedule_id: UUID, **kwargs) -> Optional[ScheduleEntity]:
        """Update a schedule."""
        valid_columns = {c.name for c in Schedule.__table__.columns}
        update_data = {k: v for k, v in kwargs.items() if k in valid_columns}

        if not update_data:
            return await self.get(schedule_id)

        # Re-arm whenever what the cursor is derived from changes. Without this
        # an edited cron keeps firing on its old expression until something else
        # touches the row, and a reactivated schedule never becomes claimable at
        # all -- the two bugs the old "tell the scheduler after you save" dance
        # was there to prevent, now handled by the write itself.
        armed_row = await recompute_cursor(self.session, schedule_id, update_data)
        if update_data.get("is_active") is True:
            update_data.update(paused_reason=None, paused_by_user_id=None)

        if (
            "visibility" in update_data
            and update_data["visibility"] != ResourceVisibility.RESTRICTED.value
        ):
            existing = await self.session.get(Schedule, schedule_id)
            if (
                existing is not None
                and existing.pod_id is not None
                and existing.visibility == ResourceVisibility.RESTRICTED.value
            ):
                await delete_resource_sharing_grants(
                    self.session,
                    pod_id=existing.pod_id,
                    resource_type=ResourceType.SCHEDULE,
                    resource_id=schedule_id,
                )

        stmt = (
            update(Schedule)
            .where(Schedule.id == schedule_id)
            .values(**update_data)
            .returning(Schedule)
        )
        result = await self.session.execute(stmt)
        schedule = result.scalar_one_or_none()
        await self.session.flush()
        if schedule is None:
            return None
        await sync_trigger_subscription(self.uow, schedule.id, schedule, update_data)
        next_fire_at = update_data.get("next_fire_at")
        if armed_row is not None and isinstance(next_fire_at, datetime):
            await arm_time_fire(
                self.session,
                schedule_id=schedule.id,
                pod_id=schedule.pod_id,
                fire_at=next_fire_at,
            )
        return await self.get(schedule.id)

    async def delete(self, schedule_id: UUID) -> bool:
        """Delete a schedule."""
        stmt = (
            delete(Schedule)
            .where(Schedule.id == schedule_id)
            .returning(Schedule.pod_id, Schedule.schedule_type)
        )
        deleted = (await self.session.execute(stmt)).one_or_none()
        await self.session.flush()
        if deleted is not None:
            await sync_trigger_subscription(self.uow, schedule_id, deleted)
        return deleted is not None

    async def list(
        self,
        schedule_type: Optional[ScheduleType] = None,
        is_active: Optional[bool] = None,
        pod_id: Optional[UUID] = None,
        user_id: Optional[UUID] = None,
        agent_id: Optional[UUID] = None,
        workflow_id: Optional[UUID] = None,
        name: str | None = None,
        ctx: Context | None = None,
        limit: int = 100,
        cursor: UUID | None = None,
    ) -> tuple[List[ScheduleEntity], UUID | None]:
        """List schedules with filters."""
        actions = None
        if ctx is not None:
            actions = allowed_actions_expr(
                ctx=ctx,
                resource_type=ResourceType.SCHEDULE,
                resource_id_col=Schedule.id,
                pod_id_col=Schedule.pod_id,
                owner_user_id_col=Schedule.user_id,
                visibility_col=Schedule.visibility,
            )
            stmt = select(Schedule, actions).where(
                Schedule.is_internal.is_(False),
                allowed_actions_contains(actions, Permissions.SCHEDULE_READ),
            )
        else:
            stmt = select(Schedule).where(Schedule.is_internal.is_(False))

        for clause in list_filters(
            schedule_type=schedule_type,
            is_active=is_active,
            pod_id=pod_id,
            user_id=user_id,
            agent_id=agent_id,
            workflow_id=workflow_id,
            name=name,
            cursor=cursor,
        ):
            stmt = stmt.where(clause)

        stmt = (
            stmt.options(selectinload(Schedule.agent), selectinload(Schedule.workflow))
            .order_by(Schedule.id)
            .limit(limit + 1)
        )

        result = await self.session.execute(stmt)
        rows = list(result.all())

        next_cursor = None
        if len(rows) > limit:
            first = rows[limit - 1][0] if ctx is not None else rows[limit - 1][0]
            next_cursor = first.id
            rows = rows[:limit]

        if ctx is not None:
            entities = [
                self._to_entity_with_allowed_actions(schedule, allowed_actions)
                for schedule, allowed_actions in rows
            ]
        else:
            entities = [row[0].to_entity() for row in rows]
        await with_last_fire(self.session, entities)
        return entities, next_cursor

    async def deactivate_all_by_pod(self, pod_id: UUID) -> int:
        """Disarm every schedule in a pod in one statement.

        System-level, no RBAC filtering, includes internal schedules — the
        counterpart of ``list_all_by_pod`` for the deleting request, which has
        to stop schedules firing without paying for a per-schedule external
        teardown while it holds a transaction open.
        """
        stmt = (
            update(Schedule)
            .where(Schedule.pod_id == pod_id, Schedule.is_active.is_(True))
            .values(is_active=False)
        )
        result = await self.session.execute(stmt)
        await self.session.flush()
        return int(result.rowcount or 0)

    async def list_all_by_pod(self, pod_id: UUID) -> List[ScheduleEntity]:
        """List every schedule in a pod without RBAC filtering.

        System-level query for pod-deletion cleanup; includes internal
        schedules (unlike ``list``, which excludes ``is_internal`` rows).
        """
        stmt = select(Schedule).where(Schedule.pod_id == pod_id)
        result = await self.session.execute(stmt)
        return [row.to_entity() for row in result.scalars().all()]

    async def find_schedules_by_config(
        self,
        schedule_type: ScheduleType,
        connector_trigger_id: str | None = None,
        **kwargs,
    ) -> List[ScheduleEntity]:
        """Find active schedules by app trigger and config JSON fields."""
        if connector_trigger_id is None:
            raise ValueError("schedule_type and connector_trigger_id are required")
        stmt = select(Schedule).where(
            Schedule.schedule_type == schedule_type,
            Schedule.connector_trigger_id == connector_trigger_id,
            Schedule.is_active.is_(True),
            Schedule.config.op("@>")(kwargs),
        )
        result = await self.session.execute(stmt)
        return [t.to_entity() for t in result.scalars().all()]

    async def find_by_config(
        self,
        schedule_type: ScheduleType,
        criteria: dict[str, Any] | None = None,
    ) -> List[ScheduleEntity]:
        """Find schedules matching criteria using JSONB contains operator.

        Bounded, and it matters here more than in most reads: the only caller
        resolves an inbound provider webhook to the schedule it belongs to, so
        the row count is chosen by whatever the provider sends, across every
        tenant at once -- this filters on type and containment, not on a pod.
        The containment is served by ``ix_schedules_config_gin``, so the cost is
        in what comes back, not in finding it.

        In practice a ``provider_trigger_id`` is unique and this returns one
        row. Nothing in the schema enforces that, though, so hitting the bound
        is logged rather than silently truncated: a saturated result means
        several schedules claim one provider trigger, which is a data problem
        worth seeing rather than a query to quietly cut short.
        """
        criteria = criteria or {}
        stmt = (
            select(Schedule)
            .where(
                Schedule.schedule_type == schedule_type,
                Schedule.is_active.is_(True),
                Schedule.config.op("@>")(criteria),
            )
            .order_by(Schedule.id)
            .limit(_CONFIG_MATCH_LIMIT)
        )
        result = await self.session.execute(stmt)
        matches = list(result.scalars().all())
        if len(matches) == _CONFIG_MATCH_LIMIT:
            logger.warning(
                "schedule.repository.config_match_saturated.degraded",
                schedule_type=str(schedule_type),
                limit=_CONFIG_MATCH_LIMIT,
            )
        return [t.to_entity() for t in matches]

    async def find_active_by_workflow(
        self,
        *,
        pod_id: UUID,
        workflow_id: UUID,
        user_id: UUID | None = None,
    ) -> List[ScheduleEntity]:
        """Find active schedules for a pod workflow, optionally scoped to an owner."""
        stmt = select(Schedule).where(
            Schedule.pod_id == pod_id,
            Schedule.workflow_id == workflow_id,
            Schedule.is_active.is_(True),
            Schedule.is_internal.is_(False),
        )
        if user_id is not None:
            stmt = stmt.where(Schedule.user_id == user_id)
        result = await self.session.execute(stmt)
        return [t.to_entity() for t in result.scalars().all()]

    async def find_by_pod_table_event(
        self,
        pod_id: UUID,
        table_name: str,
        operation: DatastoreOperation | str,
    ) -> List[ScheduleEntity]:
        """Find pod table schedules matching the event properties.

        Every datastore write asks this, and it used to read every active
        datastore schedule on the pod and table, hydrate each one, and then ask
        whether its operations included the event's -- so a table watched by one
        schedule per operation did three times the work on every insert, twice
        of it to reach `continue`.

        The operation is a predicate the database can apply, so it does. The
        typed check below still has the last word: it validates the config the
        SQL only pattern-matched, and a schedule whose operations array holds
        something that is not an operation is skipped there, as before. That
        ordering is what makes the narrowing safe -- accepting in Python
        *requires* the operation to be in the array, so anything this removes
        could never have been accepted.

        Operations are required: a schedule that declares none matches nothing,
        which an `EXISTS` over the array says by construction.
        """

        operation_value = parse_datastore_operation(operation)

        table_match = or_(
            ~func.jsonb_exists(Schedule.config, "table_name"),
            func.jsonb_extract_path_text(Schedule.config, "table_name") == table_name,
        )

        # `upper(btrim(...))` is `parse_datastore_operation` in SQL: the stored
        # array is whatever the caller wrote, and normalization happens when the
        # entity is built rather than when the row is saved.
        operations = datastore_operations_array(Schedule.config)
        operation_element = func.jsonb_array_elements_text(operations).column_valued(
            "operation"
        )
        operation_match = (
            select(1)
            .where(func.upper(func.btrim(operation_element)) == operation_value.value)
            .exists()
        )

        stmt = select(Schedule).where(
            Schedule.schedule_type == ScheduleType.DATASTORE,
            Schedule.is_active.is_(True),
            Schedule.pod_id == pod_id,
            table_match,
            operation_match,
        )

        result = await self.session.execute(stmt)
        matched: list[ScheduleEntity] = []
        for model in result.scalars().all():
            entity = model.to_entity()
            try:
                config = entity.datastore_config
            except ValueError:
                continue
            if config is None or not config.operations:
                continue
            if operation_value in config.operations:
                matched.append(entity)
        return matched

    async def increment_consecutive_failures(self, schedule_id: UUID) -> int:
        """Atomically increment the durable circuit-breaker counter."""
        count = await self.session.scalar(
            update(Schedule)
            .where(Schedule.id == schedule_id)
            .values(consecutive_failures=Schedule.consecutive_failures + 1)
            .returning(Schedule.consecutive_failures)
        )
        return int(count or 0)

    async def reset_consecutive_failures(self, schedule_id: UUID) -> None:
        """Start the failure streak afresh: a person reactivated the schedule.

        Zeroing the counter alone is not a reset. The breaker recounts the
        streak from the run ledger on every outcome, which still holds the
        failures that paused it, so the next failure switched it straight off
        again. ``failures_reset_at`` is where that recount now stops.
        """
        await self.session.execute(
            update(Schedule)
            .where(Schedule.id == schedule_id)
            .values(consecutive_failures=0, failures_reset_at=func.now())
        )

    async def set_consecutive_failures(self, schedule_id: UUID, count: int) -> None:
        await self.session.execute(
            update(Schedule)
            .where(Schedule.id == schedule_id)
            .values(consecutive_failures=count)
        )
