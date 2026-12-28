"""An app does what its viewer may in its own pod, short of who is in it.

The pod is the trust boundary, so an app is not held to whoever published it:
it goes on working when they leave. What no app does -- an editor's or an
owner's, from its page or from what the page started -- is manage the pod's
members, roles and grants, or delete it (``core/authorization/app_limits``). An
editor's app, opened by an owner, could otherwise make the editor an admin.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from starlette import status

from app.core.api.actor_policy import APP_PERSON_ONLY, APP_ROUTE_NOT_ALLOWED
from app.core.authorization.app_limits import NEVER_FROM_AN_APP
from app.core.authorization.delegation import DEFAULT_POD_AGENT_NAME, AppOrigin
from app.core.authorization.tests.e2e import test_app_pin_e2e as pin
from app.modules.identity.contracts.delegated_tokens import mint_delegated_token

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio]

app_hosts = pin.app_hosts
browser = pin.browser
world = pin.world


async def _table(browser: AsyncClient, world, headers) -> str:
    name = f"t_{uuid4().hex[:8]}"
    response = await browser.post(
        f"/pods/{world['pod_id']}/datastore/tables",
        headers=headers,
        json={
            "name": name,
            "enable_rls": False,
            "columns": [{"name": "note", "type": "TEXT"}],
        },
    )
    assert response.status_code == status.HTTP_201_CREATED, response.text
    return name


async def _editors_membership(browser: AsyncClient, world) -> str:
    found = await browser.get(
        f"/pods/{world['pod_id']}/members/lookup/by-user-id/{world['editor']['id']}",
        headers=pin._cookie(world["owner"]),
    )
    assert found.status_code == status.HTTP_200_OK, found.text
    return f"/pods/{world['pod_id']}/members/{found.json()['pod_member_id']}"


async def _started_by_the_page(browser: AsyncClient, world) -> dict[str, str]:
    """The token of a process the owner's open page started on a machine."""
    listed = await browser.get(
        f"/pods/{world['pod_id']}/apps", headers=pin._cookie(world["owner"])
    )
    token = await mint_delegated_token(
        user_id=UUID(world["owner"]["id"]),
        workload_type="AGENT",
        workload_id=UUID(world["pod_id"]),
        pod_id=UUID(world["pod_id"]),
        session_id=str(uuid4()),
        workload_name=DEFAULT_POD_AGENT_NAME,
        scope=None,
        delegated_tokens_enabled=True,
        app=AppOrigin(app_id=UUID(listed.json()["items"][0]["id"])),
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("asked_by", ["editor's app", "owner's app", "its process"])
async def test_no_app_manages_the_pods_people_or_deletes_it(
    browser: AsyncClient, world, asked_by: str
):
    """Opened by the owner, who may do all of it themselves."""
    pod = f"/pods/{world['pod_id']}"
    editor = await _editors_membership(browser, world)
    origin = world["origin"]
    if asked_by == "owner's app":
        origin = await pin._app(
            browser, world["pod_id"], headers=pin._cookie(world["owner"])
        )
    headers = (
        await _started_by_the_page(browser, world)
        if asked_by == "its process"
        else pin._from_app(origin, world["owner"])
    )

    for method, path, body in (
        ("PATCH", f"{editor}/roles", {"roles": ["POD_ADMIN"]}),
        ("DELETE", editor, None),
        ("POST", f"{pod}/roles", {"name": "keys", "permission_ids": ["pod.read"]}),
        ("DELETE", pod, None),
    ):
        refused = await browser.request(method, path, headers=headers, json=body)
        assert refused.status_code == status.HTTP_403_FORBIDDEN, (
            f"{method} {path}: {refused.text}"
        )
        assert pin._code(refused) == APP_PERSON_ONLY, refused.text

    still = await browser.get(editor, headers=pin._cookie(world["owner"]))
    assert still.status_code == status.HTTP_200_OK, still.text
    assert still.json()["roles"] == ["POD_EDITOR"], still.text


async def test_an_app_is_told_it_may_not(browser: AsyncClient, world):
    """What the SDK asks before it shows a button."""
    path = f"/pods/{world['pod_id']}/permissions/me"
    as_app = await browser.get(
        path, headers=pin._from_app(world["origin"], world["owner"])
    )
    in_person = await browser.get(path, headers=pin._cookie(world["owner"]))

    held, theirs = set(as_app.json()["actions"]), set(in_person.json()["actions"])
    assert theirs - held == set(NEVER_FROM_AN_APP)


async def test_an_app_does_everything_else_its_viewer_may(browser: AsyncClient, world):
    """The editor may not delete a table; the owner viewing their app may."""
    as_app = pin._from_app(world["origin"], world["owner"])
    table = await _table(browser, world, as_app)

    deleted = await browser.delete(
        f"/pods/{world['pod_id']}/datastore/tables/{table}", headers=as_app
    )

    assert deleted.status_code == status.HTTP_204_NO_CONTENT, deleted.text


async def test_an_app_keeps_working_when_its_publisher_leaves(
    authenticated_client: AsyncClient, async_client: AsyncClient, browser, world
):
    pod_id = world["pod_id"]
    table = await _table(browser, world, pin._cookie(world["owner"]))
    member = await pin._member(
        authenticated_client, async_client, world["org_id"], pod_id, "POD_USER"
    )
    left = await browser.delete(
        await _editors_membership(browser, world), headers=pin._cookie(world["owner"])
    )
    assert left.status_code == status.HTTP_204_NO_CONTENT, left.text

    for viewer in (member, world["owner"]):
        as_app = pin._from_app(world["origin"], viewer)
        written = await browser.post(
            f"/pods/{pod_id}/datastore/tables/{table}/records",
            headers=as_app,
            json={"data": {"note": "still here"}},
        )
        assert written.status_code == status.HTTP_201_CREATED, written.text
        machine = await browser.get("/machines/me/previews", headers=as_app)
        assert machine.status_code == status.HTTP_200_OK, machine.text


async def test_no_app_edits_an_installation(browser: AsyncClient, world):
    """It is the organization's, not the pod's: every member's credentials go
    where it points. An owner's own app is refused too."""
    origin = await pin._app(
        browser, world["pod_id"], headers=pin._cookie(world["owner"])
    )
    install = (
        f"/organizations/{world['org_id']}/connectors/auth-configs/"
        f"missing-{uuid4().hex[:6]}"
    )
    as_app = pin._from_app(origin, world["owner"])

    edited = await browser.patch(install, headers=as_app, json={"name": "renamed"})
    refreshed = await browser.post(f"{install}/operations/refresh", headers=as_app)

    for refused in (edited, refreshed):
        assert refused.status_code == status.HTTP_403_FORBIDDEN, refused.text
        assert pin._code(refused) == APP_ROUTE_NOT_ALLOWED, refused.text
