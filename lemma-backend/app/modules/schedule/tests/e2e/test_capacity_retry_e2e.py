"""A target whose function never started for want of a worker, against real Postgres.

The breaker must not count it -- the schedule's owner cannot fix capacity -- and
the fire is started again later instead, with a growing delay and a ceiling, as
the same event under the failed run's own owner.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import pytest
from sqlalchemy import select, text

from app.core.infrastructure.db.uow_factory import SessionUnitOfWorkFactory
from app.modules.function.contracts.failure_types import CAPACITY_FAILURE
from app.modules.schedule.config import schedule_settings
from app.modules.schedule.domain.schedule import ScheduleRunStatus
from app.modules.schedule.infrastructure.models.run import ScheduleRun
from app.modules.schedule.infrastructure.models.schedule import Schedule
from app.modules.schedule.repositories.schedule_run_repository import (
    ScheduleRunRepository,
)
from app.modules.schedule.services.run_outcome_service import (
    ScheduleRunOutcomeService,
)
from app.modules.schedule.tests.e2e.test_schedule_e2e import (
    _create_agent,
    _create_pod,
    _create_schedule,
)

pytestmark = pytest.mark.e2e


async def _schedule(authenticated_client, fixed_test_org) -> tuple[UUID, UUID]:
    pod_id = await _create_pod(authenticated_client, fixed_test_org["id"])
    agent = await _create_agent(authenticated_client, pod_id)
    schedule = await _create_schedule(
        authenticated_client,
        pod_id,
        schedule_type="TIME",
        agent_name=agent["name"],
        config={"cron": "0 0 * * *"},
    )
    return UUID(schedule["id"]), UUID(schedule["user_id"])


async def _dispatched_run(factory, schedule_id: UUID, user_id: UUID, event: str):
    async with factory() as uow:
        run = await ScheduleRunRepository(uow).claim(
            schedule_id=schedule_id,
            user_id=user_id,
            source_event_id=event,
            target_kind="AGENT",
            payload={"n": 1},
            metadata=None,
            llm_output=None,
        )
        assert run is not None
        await ScheduleRunRepository(uow).mark_dispatched(run.id)
    return run


async def _fail(factory, target_run_id: str, error_type: str) -> None:
    async with factory() as uow:
        assert await ScheduleRunOutcomeService(uow).record_target_outcome(
            target_kind="AGENT",
            target_run_id=target_run_id,
            status=ScheduleRunStatus.TARGET_FAILED,
            completed_at=datetime.now(timezone.utc),
            error_type=error_type,
        )


async def _retry_of(db_manager, run_id: UUID) -> ScheduleRun | None:
    async with db_manager.session_factory() as session:
        return await session.scalar(
            select(ScheduleRun).where(ScheduleRun.redrive_of_run_id == run_id)
        )


async def _queued_start_delay(db_manager, run_id: UUID) -> float | None:
    async with db_manager.session_factory() as session:
        return await session.scalar(
            text(
                "SELECT EXTRACT(EPOCH FROM (run_at - now())) FROM work_items "
                "WHERE kind = 'schedule.start_target' "
                "AND payload->>'schedule_run_id' = :run_id"
            ),
            {"run_id": str(run_id)},
        )


async def test_capacity_failure_is_retried_later_and_not_counted(
    authenticated_client, fixed_test_org, db_manager
):
    schedule_id, user_id = await _schedule(authenticated_client, fixed_test_org)
    factory = SessionUnitOfWorkFactory(db_manager.session_factory)
    first = await _dispatched_run(factory, schedule_id, user_id, "overloaded-1")

    await _fail(factory, first.target_run_id, CAPACITY_FAILURE)

    async with db_manager.session_factory() as session:
        persisted = await session.get(Schedule, schedule_id)
        assert persisted is not None
        assert persisted.consecutive_failures == 0
        assert persisted.is_active
    retry = await _retry_of(db_manager, first.id)
    assert retry is not None
    # Nobody asked for it, and it runs as the failed run's owner with its event.
    assert retry.redriven_by_user_id is None
    assert retry.user_id == user_id
    assert retry.payload == {"n": 1}
    delay = await _queued_start_delay(db_manager, retry.id)
    assert delay is not None
    assert delay > schedule_settings.schedule_capacity_retry_base_seconds - 30


async def test_capacity_retries_stop_at_the_limit(
    authenticated_client, fixed_test_org, db_manager, monkeypatch
):
    monkeypatch.setattr(schedule_settings, "schedule_capacity_retry_limit", 2)
    schedule_id, user_id = await _schedule(authenticated_client, fixed_test_org)
    factory = SessionUnitOfWorkFactory(db_manager.session_factory)
    first = await _dispatched_run(factory, schedule_id, user_id, "overloaded-chain")
    run_id, target_run_id = first.id, first.target_run_id

    chain: list[UUID] = []
    for _ in range(3):
        await _fail(factory, target_run_id, CAPACITY_FAILURE)
        retry = await _retry_of(db_manager, run_id)
        if retry is None:
            break
        chain.append(retry.id)
        async with factory() as uow:
            await ScheduleRunRepository(uow).mark_dispatched(retry.id)
        run_id, target_run_id = retry.id, retry.target_run_id

    assert len(chain) == 2
    # The second retry waits twice as long as the first did.
    second_delay = await _queued_start_delay(db_manager, chain[1])
    assert second_delay is not None
    assert (
        second_delay > 2 * schedule_settings.schedule_capacity_retry_base_seconds - 30
    )


async def test_an_ordinary_failure_is_counted_and_not_retried(
    authenticated_client, fixed_test_org, db_manager
):
    schedule_id, user_id = await _schedule(authenticated_client, fixed_test_org)
    factory = SessionUnitOfWorkFactory(db_manager.session_factory)
    run = await _dispatched_run(factory, schedule_id, user_id, "broken-1")

    await _fail(factory, run.target_run_id, "WorkflowRunFailed")

    async with db_manager.session_factory() as session:
        persisted = await session.get(Schedule, schedule_id)
        assert persisted is not None
        assert persisted.consecutive_failures == 1
    assert await _retry_of(db_manager, run.id) is None


async def test_a_schedule_that_only_overloads_is_reported_once(
    authenticated_client, fixed_test_org, db_manager, monkeypatch, caplog
):
    monkeypatch.setattr(schedule_settings, "schedule_capacity_retry_limit", 0)
    monkeypatch.setattr(schedule_settings, "schedule_capacity_alert_after", 2)
    schedule_id, user_id = await _schedule(authenticated_client, fixed_test_org)
    factory = SessionUnitOfWorkFactory(db_manager.session_factory)

    with caplog.at_level("WARNING"):
        for index in range(3):
            run = await _dispatched_run(factory, schedule_id, user_id, f"over-{index}")
            await _fail(factory, run.target_run_id, CAPACITY_FAILURE)

    reported = [
        record.msg
        for record in caplog.records
        if isinstance(record.msg, dict)
        and record.msg.get("event") == "schedule.capacity.only_overloads"
    ]
    assert len(reported) == 1
    assert reported[0]["schedule_id"] == str(schedule_id)
    assert reported[0]["consecutive_capacity_failures"] == 2
    async with db_manager.session_factory() as session:
        persisted = await session.get(Schedule, schedule_id)
        assert persisted is not None
        assert persisted.consecutive_failures == 0
