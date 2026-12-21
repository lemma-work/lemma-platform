from __future__ import annotations

from uuid import uuid4

import pytest
from httpx import AsyncClient

from app.modules.test_support.e2e_authz import signup_user

pytestmark = pytest.mark.e2e


async def _signup_user(async_client: AsyncClient) -> tuple[dict, str]:
    user = await signup_user(async_client, f"pod-join-{uuid4().hex[:10]}")
    return {"id": user["id"]}, user["token"]


@pytest.mark.asyncio
async def test_pod_join_request_lifecycle(
    authenticated_client: AsyncClient,
    async_client: AsyncClient,
    fixed_test_org,
):
    org_id = fixed_test_org["id"]

    pod_response = await authenticated_client.post(
        "/pods",
        json={
            "name": "Join Request Pod",
            "organization_id": org_id,
            "description": "join request flow",
        },
    )
    assert pod_response.status_code == 201, pod_response.text
    pod = pod_response.json()

    outsider_user, outsider_token = await _signup_user(async_client)
    outsider_id = outsider_user["id"]

    self_member_before = await async_client.get(
        f"/pods/{pod['id']}/members/{outsider_id}",
        headers={"Authorization": f"Bearer {outsider_token}"},
    )
    assert self_member_before.status_code == 403, self_member_before.text
    assert self_member_before.json()["code"] == "POD_ACCESS_DENIED"

    create_request_response = await async_client.post(
        f"/pods/{pod['id']}/join-requests",
        headers={"Authorization": f"Bearer {outsider_token}"},
    )
    assert create_request_response.status_code == 201, create_request_response.text
    join_request = create_request_response.json()
    assert join_request["status"] == "PENDING"

    my_request_response = await async_client.get(
        f"/pods/{pod['id']}/join-requests/me",
        headers={"Authorization": f"Bearer {outsider_token}"},
    )
    assert my_request_response.status_code == 200, my_request_response.text
    assert my_request_response.json()["id"] == join_request["id"]

    list_requests_response = await authenticated_client.get(
        f"/pods/{pod['id']}/join-requests",
    )
    assert list_requests_response.status_code == 200, list_requests_response.text
    requests = list_requests_response.json().get("items", [])
    listed = next((item for item in requests if item["id"] == join_request["id"]), None)
    assert listed is not None
    # The list surfaces the requesting user so admins know who is asking.
    assert listed["user_email"]
    assert listed["user_email"].endswith("@example.com")
    assert "test+pod-join-" in listed["user_email"]

    approve_response = await authenticated_client.post(
        f"/pods/{pod['id']}/join-requests/{join_request['id']}/approve",
        json={"org_role": "ORG_MEMBER", "pod_role": "POD_VIEWER"},
    )
    assert approve_response.status_code == 200, approve_response.text
    assert approve_response.json()["status"] == "APPROVED"

    pod_members_response = await authenticated_client.get(
        f"/pods/{pod['id']}/members",
    )
    assert pod_members_response.status_code == 200, pod_members_response.text
    approved_member = next(
        (
            member
            for member in pod_members_response.json().get("items", [])
            if member["user_id"] == outsider_id
        ),
        None,
    )
    assert approved_member is not None
    assert approved_member["roles"] == ["POD_VIEWER"]

    self_member_after = await async_client.get(
        f"/pods/{pod['id']}/members/{approved_member['pod_member_id']}",
        headers={"Authorization": f"Bearer {outsider_token}"},
    )
    assert self_member_after.status_code == 200, self_member_after.text
    assert self_member_after.json()["user_id"] == outsider_id

    visible_pods_response = await async_client.get(
        f"/organizations/{org_id}/pods",
        headers={"Authorization": f"Bearer {outsider_token}"},
    )
    assert visible_pods_response.status_code == 200, visible_pods_response.text
    assert any(
        item["id"] == pod["id"]
        for item in visible_pods_response.json().get("items", [])
    )

    # Approving made them a member of the organization, and that membership
    # grants what a member holds: organization permissions are read from role
    # assignments, which the approval has to write beside the row.
    permissions = await async_client.get(
        f"/organizations/{org_id}/permissions/me",
        headers={"Authorization": f"Bearer {outsider_token}"},
    )
    assert permissions.status_code == 200, permissions.text
    assert "org.read" in permissions.json()["actions"]


@pytest.mark.asyncio
async def test_pod_self_join_policies(
    authenticated_client: AsyncClient,
    async_client: AsyncClient,
    fixed_test_org,
):
    org_id = fixed_test_org["id"]

    invite_only = await authenticated_client.post(
        "/pods",
        json={"name": f"InviteOnly {uuid4().hex[:6]}", "organization_id": org_id},
    )
    assert invite_only.status_code == 201, invite_only.text
    invite_only_pod = invite_only.json()
    assert invite_only_pod["config"]["join_policy"] == "INVITE_ONLY"

    public = await authenticated_client.post(
        "/pods",
        json={
            "name": f"Public {uuid4().hex[:6]}",
            "organization_id": org_id,
            "config": {"join_policy": "PUBLIC"},
        },
    )
    assert public.status_code == 201, public.text
    public_pod = public.json()
    assert public_pod["config"]["join_policy"] == "PUBLIC"

    org_members = await authenticated_client.post(
        "/pods",
        json={
            "name": f"OrgMembers {uuid4().hex[:6]}",
            "organization_id": org_id,
            "config": {"join_policy": "ORG_MEMBERS"},
        },
    )
    assert org_members.status_code == 201, org_members.text
    org_members_pod = org_members.json()

    outsider_user, outsider_token = await _signup_user(async_client)
    outsider_headers = {"Authorization": f"Bearer {outsider_token}"}

    # Invite-only pod cannot be self-joined.
    invite_only_join = await async_client.post(
        f"/pods/{invite_only_pod['id']}/join", headers=outsider_headers
    )
    assert invite_only_join.status_code == 403

    # Not yet an org member -> cannot join the org-members pod.
    org_members_denied = await async_client.post(
        f"/pods/{org_members_pod['id']}/join", headers=outsider_headers
    )
    assert org_members_denied.status_code == 403

    # Public pod: a non-member self-joins and is auto-added to the org.
    public_join = await async_client.post(
        f"/pods/{public_pod['id']}/join", headers=outsider_headers
    )
    assert public_join.status_code == 200, public_join.text
    assert public_join.json()["user_id"] == outsider_user["id"]
    assert public_join.json()["roles"] == ["POD_USER"]

    # Now an org member, they can self-join the org-members pod.
    org_members_join = await async_client.post(
        f"/pods/{org_members_pod['id']}/join", headers=outsider_headers
    )
    assert org_members_join.status_code == 200, org_members_join.text
    assert org_members_join.json()["roles"] == ["POD_USER"]

    # Joining again is idempotent.
    rejoin = await async_client.post(
        f"/pods/{public_pod['id']}/join", headers=outsider_headers
    )
    assert rejoin.status_code == 200
    assert rejoin.json()["user_id"] == outsider_user["id"]


@pytest.mark.asyncio
async def test_request_join_auto_approves_when_policy_allows(
    authenticated_client: AsyncClient,
    async_client: AsyncClient,
    fixed_test_org,
):
    """The join-requests endpoint should self-join (not park in PENDING) when
    the pod's join policy already entitles the requester."""
    org_id = fixed_test_org["id"]

    invite_only = await authenticated_client.post(
        "/pods",
        json={"name": f"InviteOnly {uuid4().hex[:6]}", "organization_id": org_id},
    )
    assert invite_only.status_code == 201, invite_only.text
    invite_only_pod = invite_only.json()

    public = await authenticated_client.post(
        "/pods",
        json={
            "name": f"Public {uuid4().hex[:6]}",
            "organization_id": org_id,
            "config": {"join_policy": "PUBLIC"},
        },
    )
    assert public.status_code == 201, public.text
    public_pod = public.json()

    outsider_user, outsider_token = await _signup_user(async_client)
    outsider_headers = {"Authorization": f"Bearer {outsider_token}"}

    # Invite-only pod: requesting still parks the user in a PENDING request.
    invite_only_request = await async_client.post(
        f"/pods/{invite_only_pod['id']}/join-requests", headers=outsider_headers
    )
    assert invite_only_request.status_code == 201, invite_only_request.text
    assert invite_only_request.json()["status"] == "PENDING"

    # Public pod: requesting auto-approves and grants membership immediately.
    public_request = await async_client.post(
        f"/pods/{public_pod['id']}/join-requests", headers=outsider_headers
    )
    assert public_request.status_code == 201, public_request.text
    assert public_request.json()["status"] == "APPROVED"

    # The user is now a real pod member (auto-added to the org too).
    visible_pods = await async_client.get(
        f"/organizations/{org_id}/pods", headers=outsider_headers
    )
    assert visible_pods.status_code == 200, visible_pods.text
    assert any(
        item["id"] == public_pod["id"] for item in visible_pods.json().get("items", [])
    )


@pytest.mark.asyncio
async def test_a_join_request_can_be_declined_or_withdrawn(
    authenticated_client: AsyncClient,
    async_client: AsyncClient,
    fixed_test_org,
):
    pod_response = await authenticated_client.post(
        "/pods",
        json={
            "name": f"Decline {uuid4().hex[:6]}",
            "organization_id": fixed_test_org["id"],
        },
    )
    assert pod_response.status_code == 201, pod_response.text
    pod_id = pod_response.json()["id"]
    _, token = await _signup_user(async_client)
    asker = {"Authorization": f"Bearer {token}"}

    # Withdrawn: gone from the queue, and nothing left for the asker to see.
    asked = await async_client.post(f"/pods/{pod_id}/join-requests", headers=asker)
    assert asked.status_code == 201, asked.text
    withdrawn = await async_client.delete(
        f"/pods/{pod_id}/join-requests/me", headers=asker
    )
    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["status"] == "WITHDRAWN"
    mine = await async_client.get(f"/pods/{pod_id}/join-requests/me", headers=asker)
    assert mine.status_code == 200, mine.text
    assert mine.json() is None
    again = await async_client.delete(f"/pods/{pod_id}/join-requests/me", headers=asker)
    assert again.status_code == 404, again.text

    # Declined: the asker reads the refusal, and is still not a member.
    asked = await async_client.post(f"/pods/{pod_id}/join-requests", headers=asker)
    assert asked.status_code == 201, asked.text
    request_id = asked.json()["id"]
    refused = await async_client.post(
        f"/pods/{pod_id}/join-requests/{request_id}/reject", headers=asker
    )
    assert refused.status_code == 403, "an asker cannot decline their own request"
    declined = await authenticated_client.post(
        f"/pods/{pod_id}/join-requests/{request_id}/reject"
    )
    assert declined.status_code == 200, declined.text
    assert declined.json()["status"] == "REJECTED"
    mine = await async_client.get(f"/pods/{pod_id}/join-requests/me", headers=asker)
    assert mine.json()["status"] == "REJECTED"
    queue = await authenticated_client.get(f"/pods/{pod_id}/join-requests")
    assert all(item["id"] != request_id for item in queue.json()["items"])
    twice = await authenticated_client.post(
        f"/pods/{pod_id}/join-requests/{request_id}/reject"
    )
    assert twice.status_code == 409, twice.text

    # Asking again after a refusal is a fresh, pending request.
    asked = await async_client.post(f"/pods/{pod_id}/join-requests", headers=asker)
    assert asked.status_code == 201, asked.text
    assert asked.json()["status"] == "PENDING"
    mine = await async_client.get(f"/pods/{pod_id}/join-requests/me", headers=asker)
    assert mine.json()["id"] == asked.json()["id"]


@pytest.mark.asyncio
async def test_an_outsider_joins_at_most_three_strangers_pods_a_day_and_leaving_does_not_reset_it(
    authenticated_client: AsyncClient,
    async_client: AsyncClient,
):
    """Public self-joins count against the daily cap, and the count survives
    leaving: the record is the approved join request, not the membership."""
    from sqlalchemy import text

    from app.core.infrastructure.db.session import async_session_maker

    pods = []
    for index in range(4):
        org = await authenticated_client.post(
            "/organizations", json={"name": f"Cap org {index} {uuid4().hex[:6]}"}
        )
        assert org.status_code in (200, 201), org.text
        pod = await authenticated_client.post(
            "/pods",
            json={
                "name": f"Open pod {index}",
                "organization_id": org.json()["id"],
                "config": {"join_policy": "PUBLIC"},
            },
        )
        assert pod.status_code == 201, pod.text
        pods.append(pod.json())

    outsider, token = await _signup_user(async_client)
    headers = {"Authorization": f"Bearer {token}"}
    for pod in pods[:2]:
        joined = await async_client.post(f"/pods/{pod['id']}/join", headers=headers)
        assert joined.status_code in (200, 201), joined.text

    # Leave the first organization: the membership goes, the join stays counted.
    async with async_session_maker() as session:
        await session.execute(
            text(
                "DELETE FROM organization_members"
                " WHERE user_id = :user AND organization_id = :org"
            ),
            {"user": outsider["id"], "org": pods[0]["organization_id"]},
        )
        await session.commit()

    third = await async_client.post(f"/pods/{pods[2]['id']}/join", headers=headers)
    assert third.status_code in (200, 201), third.text
    fourth = await async_client.post(f"/pods/{pods[3]['id']}/join", headers=headers)
    assert fourth.status_code == 429, fourth.text
    assert fourth.json()["code"] == "POD_JOIN_RATE_LIMITED"
