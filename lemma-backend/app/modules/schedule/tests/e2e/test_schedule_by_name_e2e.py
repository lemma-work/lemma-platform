"""A schedule is addressed by its name, like the pod's other resources.

* every route under ``/schedules/{schedule_name}`` takes the name, spelled as
  its author might, and still takes the id older clients send;
* the name is required, unique in the pod, and one a path can carry;
* being able to spell a name gives nobody more than the id did.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app.modules.schedule.tests.e2e.trigger_work_support import create_pod
from app.modules.test_support.e2e_authz import (
    add_pod_member,
    auth_headers,
    invite_org_member,
    signup_user,
)

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio]


def _payload(**fields) -> dict:
    return {
        "name": "daily digest",
        "schedule_type": "TIME",
        "agent_name": "POD_DEFAULT",
        "instruction": "Say hello.",
        "config": {"cron": "0 9 * * *"},
        **fields,
    }


async def _create(client: AsyncClient, pod_id: UUID, **fields) -> dict:
    made = await client.post(f"/pods/{pod_id}/schedules", json=_payload(**fields))
    assert made.status_code == 201, made.text
    return made.json()


async def test_every_route_takes_the_name(authenticated_client, fixed_test_org):
    client = authenticated_client
    pod_id = await create_pod(client, fixed_test_org["id"])
    schedule = await _create(client, pod_id, kind="PER_MEMBER", visibility="POD")
    assert schedule["name"] == "daily_digest"
    base = f"/pods/{pod_id}/schedules/daily_digest"

    assert (await client.get(base)).json()["id"] == schedule["id"]
    # As its author wrote it, and by id, as clients from before names do.
    for spelled in ("Daily%20Digest", schedule["id"]):
        found = await client.get(f"/pods/{pod_id}/schedules/{spelled}")
        assert found.json()["id"] == schedule["id"], found.text

    assert (await client.put(f"{base}/enrolments/me")).status_code == 200
    listed = (await client.get(f"{base}/enrolments")).json()["items"]
    assert [item["schedule_id"] for item in listed] == [schedule["id"]]
    assert (await client.delete(f"{base}/enrolments/me")).status_code == 204
    assert (await client.get(f"{base}/runs")).json()["items"] == []
    assert (await client.get(f"{base}/skips")).json()["items"] == []

    renamed = await client.patch(base, json={"name": "Morning Digest"})
    assert renamed.json()["name"] == "morning_digest"
    assert (await client.get(base)).status_code == 404
    renamed_to = f"/pods/{pod_id}/schedules/morning_digest"
    assert (await client.delete(renamed_to)).status_code == 204
    assert (await client.get(renamed_to)).status_code == 404


async def test_a_run_by_hand_starts_by_name(authenticated_client, fixed_test_org):
    client = authenticated_client
    pod_id = await create_pod(client, fixed_test_org["id"])
    schedule = await _create(client, pod_id)
    run = await client.post(f"/pods/{pod_id}/schedules/daily_digest/runs")
    assert run.status_code == 202, run.text
    assert run.json()["schedule_id"] == schedule["id"]


async def test_a_name_is_required_unique_and_one_a_path_can_carry(
    authenticated_client, fixed_test_org
):
    client = authenticated_client
    pod_id = await create_pod(client, fixed_test_org["id"])
    unnamed = _payload()
    del unnamed["name"]
    refused = [unnamed, *(_payload(name=n) for n in ("a/b", str(uuid4()), "..", " "))]
    for payload in refused:
        answer = await client.post(f"/pods/{pod_id}/schedules", json=payload)
        assert answer.status_code == 422, (payload.get("name"), answer.text)

    await _create(client, pod_id)
    again = await client.post(
        f"/pods/{pod_id}/schedules", json=_payload(name="Daily Digest")
    )
    assert again.status_code == 422, again.text
    renamed = await client.patch(
        f"/pods/{pod_id}/schedules/daily_digest", json={"name": "a/b"}
    )
    assert renamed.status_code == 422, renamed.text


async def test_a_name_opens_nothing_its_id_would_not(
    authenticated_client, async_client, fixed_test_org
):
    admin = authenticated_client
    org_id = fixed_test_org["id"]
    pod_id = await create_pod(admin, org_id)
    other_pod = await create_pod(admin, org_id)
    schedule = await _create(admin, pod_id, visibility="PERSONAL")

    # A name means the schedule of that name in *this* pod.
    elsewhere = await admin.get(f"/pods/{other_pod}/schedules/daily_digest")
    assert elsewhere.status_code == 404

    member = await signup_user(async_client, "by-name")
    invited = await invite_org_member(admin, async_client, org_id=org_id, user=member)
    outsider = await signup_user(async_client, "by-name-out")
    await add_pod_member(
        admin,
        pod_id=str(pod_id),
        organization_member_id=invited["id"],
        role="POD_USER",
    )
    for person in (member, outsider):
        headers = auth_headers(person)
        by_name = await async_client.get(
            f"/pods/{pod_id}/schedules/daily_digest", headers=headers
        )
        by_id = await async_client.get(
            f"/pods/{pod_id}/schedules/{schedule['id']}", headers=headers
        )
        assert by_name.status_code == by_id.status_code
        assert by_name.status_code in {403, 404}
