"""A schedule can be created already off.

A pod bundle carries a schedule its source had turned off. Created live and
paused afterwards, it was live in the importing pod for the length of a
transaction and went through the update path's ownership rules; created off,
it is never live. Firing, time arming, table watching and webhook matching
all select active rows only, so the row's flag is the whole story.
"""

from __future__ import annotations

from uuid import uuid4

from app.modules.schedule.domain.schedule import (
    ScheduleCreateEntity,
    ScheduleEntity,
    ScheduleType,
)


def _create(**kw) -> ScheduleCreateEntity:
    return ScheduleCreateEntity(
        user_id=uuid4(),
        pod_id=uuid4(),
        name="on_issue",
        schedule_type=ScheduleType.WEBHOOK,
        config={"source": "mcp"},
        visibility="POD",  # resolved by the service before the row is built
        **kw,
    )


def test_a_schedule_created_off_is_written_off():
    # What `ScheduleService.create_schedule` builds the row from.
    assert ScheduleEntity(**_create(is_active=False).model_dump()).is_active is False


def test_a_schedule_is_created_on_unless_asked():
    assert ScheduleEntity(**_create().model_dump()).is_active is True
