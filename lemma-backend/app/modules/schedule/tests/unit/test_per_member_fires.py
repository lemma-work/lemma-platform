"""Per-member fires share scarce places, and one lost member costs nobody else."""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.modules.schedule.domain.errors import ScheduleValidationError
from app.modules.schedule.domain.kinds import ScheduleKind
from app.modules.schedule.domain.schedule import ScheduleEntity, ScheduleType
from app.modules.schedule.services.run_outcome_service import ScheduleRunOutcomeService
from app.modules.schedule.services.schedule_kinds import validate_kind_shape
from app.modules.schedule.work.fire import _in_turn


def test_each_occurrence_takes_the_members_in_an_order_of_its_own() -> None:
    members = [uuid4() for _ in range(4)]

    orders = [_in_turn(members, f"cron:s:{hour}") for hour in range(60)]

    assert all(sorted(order) == sorted(members) for order in orders)
    # With one place, everybody gets it at some occurrence.
    assert {order[0] for order in orders} == set(members)
    # The same occurrence delivered again asks for the same people first.
    assert _in_turn(members, "cron:s:1") == orders[1]


@pytest.mark.asyncio
async def test_a_failure_whose_person_is_deleted_pauses_nobody_else() -> None:
    service = ScheduleRunOutcomeService(AsyncMock())
    service.schedule_repository = AsyncMock()
    service.run_repository = AsyncMock()
    schedule = ScheduleEntity(
        id=uuid4(),
        user_id=uuid4(),
        schedule_type=ScheduleType.TIME,
        kind=ScheduleKind.PER_MEMBER.value,
        config={"cron": "0 9 * * *"},
    )
    service.schedule_repository.get_for_update.return_value = schedule

    await service.record_dispatch_dead_letter(schedule, run_user_id=None)

    service.schedule_repository.set_consecutive_failures.assert_not_awaited()
    service.schedule_repository.deactivate_if_active.assert_not_awaited()


def test_a_webhook_for_each_member_names_the_connector_they_connect() -> None:
    validate_kind_shape(
        ScheduleKind.PER_MEMBER,
        schedule_type="WEBHOOK",
        visibility="POD",
        listens_through_connector=True,
    )
    with pytest.raises(ScheduleValidationError, match="pod_connector"):
        validate_kind_shape(
            ScheduleKind.PER_MEMBER,
            schedule_type="WEBHOOK",
            visibility="POD",
            listens_through_connector=False,
        )
