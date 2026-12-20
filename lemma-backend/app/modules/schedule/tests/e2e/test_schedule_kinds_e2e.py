"""Whose an automation is, end to end: mine, the team's, or each member's own.

* a schedule the pod can see is the team's unless it says otherwise; one only
  its owner sees is theirs, and only they change what it does;
* a per-member schedule runs once per enrolled member at every fire, each run
  as that member, and only a member turns their own enrolment on;
* the kinds refuse what they cannot mean: a per-member table trigger, a team
  schedule nobody else can see.
"""

from __future__ import annotations

import asyncio
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import text

from app.core.infrastructure.db.session import async_session_maker
from app.core.infrastructure.work import WorkClass
from app.core.infrastructure.work.testing import dispatcher_for, make_due
from app.modules.schedule.tests.e2e.trigger_work_support import (
    EVERY_QUARTER_HOUR,
    create_pod,
)
from app.modules.test_support.e2e_authz import (
    add_pod_member,
    auth_headers,
    invite_org_member,
    signup_user,
)

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio, pytest.mark.drives_work]


async def _member(
    admin: AsyncClient,
    client: AsyncClient,
    *,
    org_id: str,
    pod_id: UUID,
    prefix: str,
    role: str = "POD_EDITOR",
) -> dict:
    user = await signup_user(client, prefix)
    org_member = await invite_org_member(admin, client, org_id=org_id, user=user)
    await add_pod_member(
        admin,
        pod_id=str(pod_id),
        organization_member_id=org_member["id"],
        role=role,
    )
    return user


async def _time_schedule(
    client: AsyncClient, pod_id: UUID, *, headers=None, status: int = 201, **fields
) -> dict:
    payload: dict[str, object] = {
        "schedule_type": "TIME",
        "agent_name": "POD_DEFAULT",
        "instruction": "Say hello.",
        "config": {"cron": EVERY_QUARTER_HOUR},
        **fields,
    }
    response = await client.post(
        f"/pods/{pod_id}/schedules", json=payload, headers=headers
    )
    assert response.status_code == status, response.text
    return response.json()


async def _run_people(schedule_id: str) -> list[str]:
    async with async_session_maker() as session:
        rows = await session.execute(
            text(
                "SELECT user_id::text FROM schedule_runs WHERE schedule_id = :id "
                "ORDER BY user_id"
            ),
            {"id": schedule_id},
        )
    return [row[0] for row in rows.all()]


async def _fire_due(pod_id: UUID) -> None:
    """Every armed fire of the pod's TIME schedules, executed once, now."""
    await make_due(async_session_maker, kind="schedule.fire")
    dispatcher = dispatcher_for(async_session_maker, WorkClass.EVENTS, owner="kinds")
    batch = await dispatcher.claim_once()
    await asyncio.gather(
        *(dispatcher.execute(item) for item in batch if item.kind == "schedule.fire")
    )


async def test_a_schedule_the_pod_sees_is_the_teams_and_a_private_one_is_mine(
    authenticated_client: AsyncClient, fixed_test_org
):
    pod_id = await create_pod(authenticated_client, fixed_test_org["id"])

    team = await _time_schedule(authenticated_client, pod_id, visibility="POD")
    mine = await _time_schedule(authenticated_client, pod_id, visibility="PERSONAL")

    assert team["kind"] == "TEAM"
    assert mine["kind"] == "PERSONAL"
    # A team schedule nobody else can see is a contradiction, refused.
    await _time_schedule(
        authenticated_client,
        pod_id,
        visibility="PERSONAL",
        kind="TEAM",
        status=422,
    )


async def test_only_its_owner_changes_what_a_personal_schedule_does(
    authenticated_client: AsyncClient, async_client: AsyncClient, fixed_test_org
):
    admin = authenticated_client
    pod_id = await create_pod(admin, fixed_test_org["id"])
    editor = await _member(
        admin,
        async_client,
        org_id=fixed_test_org["id"],
        pod_id=pod_id,
        prefix="kinds-editor",
    )
    # Visible to the pod, and still the admin's own.
    schedule = await _time_schedule(admin, pod_id, visibility="POD", kind="PERSONAL")

    edited = await async_client.patch(
        f"/pods/{pod_id}/schedules/{schedule['id']}",
        json={"instruction": "Say goodbye."},
        headers=auth_headers(editor),
    )
    assert edited.status_code == 403, edited.text
    assert edited.json()["code"] == "SCHEDULE_PERSONAL_EDIT_REFUSED"

    # Made the team's, the same edit hands it to the editor.
    shared = await admin.patch(
        f"/pods/{pod_id}/schedules/{schedule['id']}", json={"kind": "TEAM"}
    )
    assert shared.status_code == 200, shared.text
    taken = await async_client.patch(
        f"/pods/{pod_id}/schedules/{schedule['id']}",
        json={"instruction": "Say goodbye."},
        headers=auth_headers(editor),
    )
    assert taken.status_code == 200, taken.text
    assert taken.json()["user_id"] == editor["id"]


async def test_a_per_member_schedule_runs_once_for_each_member_who_turned_it_on(
    authenticated_client: AsyncClient,
    async_client: AsyncClient,
    fixed_test_org,
    fixed_test_user,
):
    admin = authenticated_client
    pod_id = await create_pod(admin, fixed_test_org["id"])
    joiner = await _member(
        admin,
        async_client,
        org_id=fixed_test_org["id"],
        pod_id=pod_id,
        prefix="kinds-joiner",
        role="POD_USER",
    )
    bystander = await _member(
        admin,
        async_client,
        org_id=fixed_test_org["id"],
        pod_id=pod_id,
        prefix="kinds-bystander",
        role="POD_USER",
    )
    schedule = await _time_schedule(admin, pod_id, visibility="POD", kind="PER_MEMBER")
    # Its author has it on; nobody else until they say so.
    assert schedule["kind"] == "PER_MEMBER"
    assert schedule["my_enrolment"]["is_active"] is True
    assert schedule["enrolled_count"] == 1

    joined = await async_client.put(
        f"/pods/{pod_id}/schedules/{schedule['id']}/enrolments/me",
        headers=auth_headers(joiner),
    )
    assert joined.status_code == 200, joined.text
    seen = await async_client.get(
        f"/pods/{pod_id}/schedules/{schedule['id']}",
        headers=auth_headers(bystander),
    )
    assert seen.status_code == 200, seen.text
    assert seen.json()["my_enrolment"] is None
    assert seen.json()["enrolled_count"] == 2
    # A member sees only their own; the author, who may change it, sees all.
    own = await async_client.get(
        f"/pods/{pod_id}/schedules/{schedule['id']}/enrolments",
        headers=auth_headers(joiner),
    )
    assert [item["user_id"] for item in own.json()["items"]] == [joiner["id"]]

    await _fire_due(pod_id)

    assert await _run_people(schedule["id"]) == sorted(
        [fixed_test_user["id"], joiner["id"]]
    )

    # Off for the joiner: the next fire runs for the author alone.
    left = await async_client.delete(
        f"/pods/{pod_id}/schedules/{schedule['id']}/enrolments/me",
        headers=auth_headers(joiner),
    )
    assert left.status_code == 204, left.text
    after = await admin.get(f"/pods/{pod_id}/schedules/{schedule['id']}")
    assert after.json()["enrolled_count"] == 1


async def test_a_per_member_table_trigger_is_refused(
    authenticated_client: AsyncClient, fixed_test_org
):
    pod_id = await create_pod(authenticated_client, fixed_test_org["id"])
    response = await authenticated_client.post(
        f"/pods/{pod_id}/schedules",
        json={
            "schedule_type": "DATASTORE",
            "agent_name": "POD_DEFAULT",
            "instruction": "Say hello.",
            "config": {"table_name": "anything", "operations": ["INSERT"]},
            "visibility": "POD",
            "kind": "PER_MEMBER",
        },
    )
    assert response.status_code in {400, 422}, response.text
