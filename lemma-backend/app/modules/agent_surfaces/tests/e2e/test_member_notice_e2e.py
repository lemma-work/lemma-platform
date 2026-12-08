"""A function telling one named member something, and following where it went.

``POST /pods/{pod}/members/{member}/notices`` takes ``channel.notify_member``,
which a named workload can be granted on the pod named ``/`` and a member holds
through ``channel.write``. These drive it with the delegated token a function's
run calls back with: the grant lets it write in any one member's own channel,
as an agent for the person it runs as; it counts against a budget of its own;
and only the person it spoke for can read the notice back.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authorization.function_run import (
    FunctionRunClaims,
    mint_function_run_token,
)
from app.modules.channels.contracts import post_rate
from app.modules.channels.infrastructure.message_models import ChannelMessageModel
from app.modules.channels.infrastructure.models import ChannelModel
from app.modules.identity.infrastructure.supertokens_auth.helpers import (
    get_user_token,
)
from app.modules.identity.infrastructure.supertokens_auth.token_factory import (
    build_delegation_claims,
)
from app.modules.test_support.e2e_authz import (
    add_pod_member,
    invite_org_member,
    signup_user,
)

pytestmark = pytest.mark.e2e

_NOTIFY_MEMBER = {
    "resource_type": "pod",
    "resource_name": "/",
    "permission_ids": ["channel.notify_member"],
}


async def _function(client: AsyncClient, pod_id: str, grants: list[dict]) -> dict:
    name = f"nudge_{uuid4().hex[:8]}"
    created = await client.post(
        f"/pods/{pod_id}/functions",
        json={"name": name, "description": "Tells a colleague something"},
    )
    assert created.status_code == 201, created.text
    granted = await client.put(
        f"/pods/{pod_id}/functions/{name}/permissions", json={"grants": grants}
    )
    assert granted.status_code == 200, granted.text
    return created.json()


def _as_function(test_app, token: str) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://testserver",
        headers={"Authorization": f"Bearer {token}"},
    )


async def _run_token(*, function: dict, pod_id: str, user_id: str) -> str:
    """The token a run of ``function`` for ``user_id`` calls back with."""
    claims = build_delegation_claims(
        workload_type="function",
        workload_id=UUID(function["id"]),
        pod_id=UUID(pod_id),
        session_id=uuid4().hex,
        invoked_by_user_id=UUID(user_id),
        workload_name=function["name"],
    )
    return await get_user_token(UUID(user_id), delegation_claims=claims)


async def _colleague(
    authenticated_client: AsyncClient,
    async_client: AsyncClient,
    *,
    org_id: str,
    pod_id: str,
    role: str = "POD_USER",
) -> dict[str, str]:
    person = await signup_user(async_client, "colleague")
    member = await invite_org_member(
        authenticated_client, async_client, org_id=org_id, user=person
    )
    await add_pod_member(
        authenticated_client,
        pod_id=pod_id,
        organization_member_id=member["id"],
        role=role,
    )
    return person


async def test_a_granted_function_tells_a_colleague_and_follows_the_notice(
    test_app,
    authenticated_client: AsyncClient,
    async_client: AsyncClient,
    db_session: AsyncSession,
    fixed_test_user,
    fixed_test_org,
    test_pod,
):
    pod_id = test_pod["id"]
    colleague = await _colleague(
        authenticated_client,
        async_client,
        org_id=fixed_test_org["id"],
        pod_id=pod_id,
    )
    function = await _function(authenticated_client, pod_id, [_NOTIFY_MEMBER])
    token = await _run_token(
        function=function, pod_id=pod_id, user_id=fixed_test_user["id"]
    )

    async with _as_function(test_app, token) as run:
        told = await run.post(
            f"/pods/{pod_id}/members/{colleague['email']}/notices",
            json={"text": "The invoice is ready for you."},
            headers={"Idempotency-Key": "invoice-ready"},
        )
        assert told.status_code == 201, told.text
        notice = told.json()
        followed = await run.get(
            f"/pods/{pod_id}/members/{colleague['email']}/notices/{notice['message_id']}"
        )

    # In the colleague's own channel, said by an agent for the person the run
    # acts for.
    channel = await db_session.get(ChannelModel, UUID(notice["channel_id"]))
    assert channel is not None
    assert channel.member_user_id == UUID(colleague["id"])
    line = await db_session.scalar(
        select(ChannelMessageModel).where(
            ChannelMessageModel.id == UUID(notice["message_id"])
        )
    )
    assert line is not None and line.body == "The invoice is ready for you."
    assert isinstance(notice["deliveries"], list)
    for delivery in notice["deliveries"]:
        assert set(delivery) == {"id", "platform", "status"}
    assert notice["remaining_this_minute"] == post_rate.WORKLOAD_NOTICES_PER_MINUTE - 1

    assert followed.status_code == 200, followed.text
    assert followed.json()["message_id"] == notice["message_id"]
    assert followed.json()["remaining_this_minute"] is None

    # The person it spoke for reads it back too; the colleague, who did not
    # send it, finds nothing there.
    own = await authenticated_client.get(
        f"/pods/{pod_id}/members/{colleague['id']}/notices/{notice['message_id']}"
    )
    assert own.status_code == 200, own.text
    colleague_token = await get_user_token(UUID(colleague["id"]))
    async with _as_function(test_app, colleague_token) as other:
        theirs = await other.get(
            f"/pods/{pod_id}/members/{colleague['id']}/notices/{notice['message_id']}"
        )
    assert theirs.status_code == 404, theirs.text


async def test_without_the_grant_a_function_is_refused(
    test_app,
    authenticated_client: AsyncClient,
    async_client: AsyncClient,
    fixed_test_user,
    fixed_test_org,
    test_pod,
):
    pod_id = test_pod["id"]
    colleague = await _colleague(
        authenticated_client,
        async_client,
        org_id=fixed_test_org["id"],
        pod_id=pod_id,
    )
    # Telling its own person something is not telling anybody else.
    function = await _function(
        authenticated_client,
        pod_id,
        [{**_NOTIFY_MEMBER, "permission_ids": ["channel.notify_self"]}],
    )
    token = await _run_token(
        function=function, pod_id=pod_id, user_id=fixed_test_user["id"]
    )
    async with _as_function(test_app, token) as run:
        refused = await run.post(
            f"/pods/{pod_id}/members/{colleague['id']}/notices", json={"text": "Hi."}
        )
        unread = await run.get(
            f"/pods/{pod_id}/members/{colleague['id']}/notices/{uuid4()}"
        )

    assert refused.status_code == 403, refused.text
    assert "MISSING_WORKLOAD_RESOURCE_GRANT" in refused.text
    assert unread.status_code == 403, unread.text


async def test_a_function_has_a_budget_of_its_own(
    test_app,
    authenticated_client: AsyncClient,
    fixed_test_user,
    test_pod,
    monkeypatch,
):
    """Whoever it runs for, one function sends only so many a minute."""
    monkeypatch.setattr(post_rate, "WORKLOAD_NOTICES_PER_MINUTE", 2)
    pod_id = test_pod["id"]
    function = await _function(authenticated_client, pod_id, [_NOTIFY_MEMBER])
    token = await _run_token(
        function=function, pod_id=pod_id, user_id=fixed_test_user["id"]
    )
    notices = f"/pods/{pod_id}/members/{fixed_test_user['id']}/notices"
    async with _as_function(test_app, token) as run:
        answers = [await run.post(notices, json={"text": f"n{n}"}) for n in range(3)]

    assert [a.status_code for a in answers] == [201, 201, 429], [
        a.text for a in answers
    ]
    assert [a.json()["remaining_this_minute"] for a in answers[:2]] == [1, 0]
    assert answers[2].headers.get("Retry-After")
    assert answers[2].json()["code"] == "TOO_MANY_NOTICES"


async def test_a_run_acting_for_nobody_cannot_tell_anybody(
    test_app, authenticated_client: AsyncClient, fixed_test_user, test_pod
):
    pod_id = test_pod["id"]
    function = await _function(authenticated_client, pod_id, [_NOTIFY_MEMBER])
    claims = FunctionRunClaims(
        run_id=uuid4(),
        function_id=UUID(function["id"]),
        pod_id=UUID(pod_id),
        revision_hash=f"sha256:{'0' * 64}",
        contact_id=uuid4(),
    )
    async with _as_function(
        test_app, mint_function_run_token(claims, ttl_seconds=120)
    ) as run:
        refused = await run.post(
            f"/pods/{pod_id}/members/{fixed_test_user['id']}/notices",
            json={"text": "From nobody."},
        )

    assert refused.status_code == 403, refused.text
    assert refused.json()["code"] == "FUNCTION_RUN_ROUTE_NOT_ALLOWED"


async def test_somebody_outside_the_pod_is_nobody_to_tell(
    test_app,
    authenticated_client: AsyncClient,
    async_client: AsyncClient,
    fixed_test_user,
    test_pod,
):
    pod_id = test_pod["id"]
    outsider = await signup_user(async_client, "outsider")
    function = await _function(authenticated_client, pod_id, [_NOTIFY_MEMBER])
    token = await _run_token(
        function=function, pod_id=pod_id, user_id=fixed_test_user["id"]
    )
    async with _as_function(test_app, token) as run:
        missing = await run.post(
            f"/pods/{pod_id}/members/{outsider['email']}/notices",
            json={"text": "Not a member."},
        )

    assert missing.status_code == 404, missing.text
