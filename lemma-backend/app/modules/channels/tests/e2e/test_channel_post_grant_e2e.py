"""``channel.post``: a function granted one group channel posts there, and only there.

Driven with a real delegated token, the way a function's run calls back into
the API. The grant names the channel by its id; the line is the pod's agent's,
said for the person the run acts for; a group it was not granted, a person's
own channel, and ``channel.write`` itself stay out of reach; and members post
exactly as before.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.channels.infrastructure.message_models import ChannelMessageModel
from app.modules.identity.infrastructure.supertokens_auth.helpers import (
    get_user_token,
)
from app.modules.identity.infrastructure.supertokens_auth.token_factory import (
    build_delegation_claims,
)

pytestmark = pytest.mark.e2e


@pytest_asyncio.fixture
async def group_pod(authenticated_client: AsyncClient, fixed_test_org) -> dict:
    response = await authenticated_client.post(
        "/pods",
        json={
            "name": f"Channel Post {uuid4().hex[:8]}",
            "organization_id": fixed_test_org["id"],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _post_grant(channel_id: str) -> dict:
    return {
        "resource_type": "channel",
        "resource_name": channel_id,
        "permission_ids": ["channel.post"],
    }


async def _group(client: AsyncClient, pod_id: str, title: str) -> dict:
    made = await client.post(f"/pods/{pod_id}/channels", json={"title": title})
    assert made.status_code == 201, made.text
    return made.json()


async def _function(client: AsyncClient, pod_id: str, grants: list[dict]) -> dict:
    name = f"poster_{uuid4().hex[:8]}"
    created = await client.post(
        f"/pods/{pod_id}/functions",
        json={"name": name, "description": "Posts the daily digest"},
    )
    assert created.status_code == 201, created.text
    granted = await client.put(
        f"/pods/{pod_id}/functions/{name}/permissions", json={"grants": grants}
    )
    assert granted.status_code == 200, granted.text
    return created.json()


async def _as_function(
    test_app, *, function: dict, pod_id: str, user_id: str
) -> AsyncClient:
    claims = build_delegation_claims(
        workload_type="function",
        workload_id=UUID(function["id"]),
        pod_id=UUID(pod_id),
        session_id=uuid4().hex,
        invoked_by_user_id=UUID(user_id),
        workload_name=function["name"],
    )
    token = await get_user_token(UUID(user_id), delegation_claims=claims)
    return AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://testserver",
        headers={"Authorization": f"Bearer {token}"},
    )


async def _bodies(db_session: AsyncSession, channel_id: str) -> list[str]:
    return list(
        await db_session.scalars(
            select(ChannelMessageModel.body).where(
                ChannelMessageModel.channel_id == UUID(channel_id)
            )
        )
    )


async def test_a_granted_function_posts_in_its_group_and_nowhere_else(
    test_app,
    authenticated_client: AsyncClient,
    db_session: AsyncSession,
    fixed_test_user,
    group_pod,
):
    pod_id = group_pod["id"]
    digest = await _group(authenticated_client, pod_id, "digest")
    other = await _group(authenticated_client, pod_id, "other")
    function = await _function(
        authenticated_client, pod_id, [_post_grant(digest["id"])]
    )

    held = await authenticated_client.get(
        f"/pods/{pod_id}/functions/{function['name']}/permissions"
    )
    assert held.status_code == 200, held.text
    assert [
        (g["resource_type"], g["resource_name"], g["permission_ids"])
        for g in held.json()["grants"]
    ] == [("channel", digest["id"], ["channel.post"])]

    async with await _as_function(
        test_app, function=function, pod_id=pod_id, user_id=fixed_test_user["id"]
    ) as run:
        posted = await run.post(
            f"/pods/{pod_id}/channels/{digest['id']}/messages",
            json={"text": "Today's digest."},
            headers={"Idempotency-Key": "digest-1"},
        )
        again = await run.post(
            f"/pods/{pod_id}/channels/{digest['id']}/messages",
            json={"text": "Today's digest."},
            headers={"Idempotency-Key": "digest-1"},
        )
        elsewhere = await run.post(
            f"/pods/{pod_id}/channels/{other['id']}/messages",
            json={"text": "Not granted here."},
        )
        new_group = await run.post(
            f"/pods/{pod_id}/channels", json={"title": "made by software"}
        )

    assert posted.status_code == 201, posted.text
    assert again.json()["id"] == posted.json()["id"]
    # Said by the pod's agent (its id is the pod's), not as the person.
    assert posted.json()["sender"]["kind"] == "AGENT"
    assert posted.json()["sender"]["id"] == pod_id
    assert elsewhere.status_code == 403, elsewhere.text
    # Starting a group is still `channel.write`, which it cannot hold.
    assert new_group.status_code == 403, new_group.text
    assert await _bodies(db_session, digest["id"]) == ["Today's digest."]
    assert "Not granted here." not in await _bodies(db_session, other["id"])


async def test_without_the_grant_a_function_is_refused(
    test_app, authenticated_client: AsyncClient, fixed_test_user, group_pod
):
    pod_id = group_pod["id"]
    digest = await _group(authenticated_client, pod_id, "digest")
    function = await _function(authenticated_client, pod_id, [])

    async with await _as_function(
        test_app, function=function, pod_id=pod_id, user_id=fixed_test_user["id"]
    ) as run:
        refused = await run.post(
            f"/pods/{pod_id}/channels/{digest['id']}/messages",
            json={"text": "No grant."},
        )

    assert refused.status_code == 403, refused.text


async def test_only_a_group_channel_can_be_granted(
    authenticated_client: AsyncClient, group_pod
):
    pod_id = group_pod["id"]
    own = await authenticated_client.post(f"/pods/{pod_id}/channels/me")
    assert own.status_code in (200, 201), own.text
    name = f"wide_{uuid4().hex[:8]}"
    created = await authenticated_client.post(
        f"/pods/{pod_id}/functions", json={"name": name, "description": "x"}
    )
    assert created.status_code == 201, created.text

    refused = await authenticated_client.put(
        f"/pods/{pod_id}/functions/{name}/permissions",
        json={"grants": [_post_grant(own.json()["id"])]},
    )
    assert refused.status_code == 400, refused.text
    wider = await authenticated_client.put(
        f"/pods/{pod_id}/functions/{name}/permissions",
        json={
            "grants": [
                {
                    "resource_type": "channel",
                    "resource_name": (await _group(authenticated_client, pod_id, "g"))[
                        "id"
                    ],
                    "permission_ids": ["channel.write"],
                }
            ]
        },
    )
    assert wider.status_code == 400, wider.text


async def test_a_member_still_posts_as_themselves(
    authenticated_client: AsyncClient, fixed_test_user, group_pod
):
    pod_id = group_pod["id"]
    digest = await _group(authenticated_client, pod_id, "digest")

    posted = await authenticated_client.post(
        f"/pods/{pod_id}/channels/{digest['id']}/messages", json={"text": "hi"}
    )

    assert posted.status_code == 201, posted.text
    assert posted.json()["sender"]["kind"] == "MEMBER"
    assert posted.json()["sender"]["id"] == fixed_test_user["id"]
