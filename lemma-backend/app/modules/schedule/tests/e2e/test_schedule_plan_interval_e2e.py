"""A plan sets how often a TIME schedule may fire, against a real database.

The deployment's setting is the answer when nothing sells plans or the plan
says nothing; a plan may lower it (or raise it) for its organization's pods.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.modules.schedule.domain.schedule import ScheduleType
from app.modules.schedule.tests.e2e.test_schedule_e2e import (
    _create_agent,
    _create_pod,
    _create_schedule,
)
from app.modules.test_support.plan_limits import SetPlan, plan

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio]

__all__ = ["plan"]


async def test_a_plan_lowers_the_floor_for_create_and_update(
    authenticated_client: AsyncClient, fixed_test_org, plan: SetPlan
):
    pod_id = await _create_pod(authenticated_client, fixed_test_org["id"])
    agent = await _create_agent(authenticated_client, pod_id)
    plan.schedule_minimum_interval = 5

    schedule = await _create_schedule(
        authenticated_client,
        pod_id,
        schedule_type=ScheduleType.TIME.value,
        agent_name=agent["name"],
        config={"cron": "*/5 * * * *"},
    )
    refused = await authenticated_client.patch(
        f"/pods/{pod_id}/schedules/{schedule['id']}",
        json={"config": {"cron": "*/2 * * * *"}},
    )
    assert refused.status_code == 422, refused.text
    assert refused.json()["message"] == (
        "Time schedules cannot run more frequently than every 5 minutes."
    )


async def test_a_plan_with_no_answer_keeps_the_deployment_setting(
    authenticated_client: AsyncClient, fixed_test_org, plan: SetPlan
):
    pod_id = await _create_pod(authenticated_client, fixed_test_org["id"])
    agent = await _create_agent(authenticated_client, pod_id)

    rejected = await _create_schedule(
        authenticated_client,
        pod_id,
        schedule_type=ScheduleType.TIME.value,
        agent_name=agent["name"],
        config={"cron": "*/5 * * * *"},
        expected_status=422,
    )
    assert rejected["code"] == "SCHEDULE_TOO_FREQUENT"


async def test_a_plan_may_raise_the_floor(
    authenticated_client: AsyncClient, fixed_test_org, plan: SetPlan
):
    pod_id = await _create_pod(authenticated_client, fixed_test_org["id"])
    agent = await _create_agent(authenticated_client, pod_id)
    plan.schedule_minimum_interval = 60

    rejected = await _create_schedule(
        authenticated_client,
        pod_id,
        schedule_type=ScheduleType.TIME.value,
        agent_name=agent["name"],
        config={"cron": "*/30 * * * *"},
        expected_status=422,
    )
    assert rejected["message"] == (
        "Time schedules cannot run more frequently than every 60 minutes."
    )
