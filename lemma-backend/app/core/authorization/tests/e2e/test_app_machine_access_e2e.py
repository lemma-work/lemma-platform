"""An app's page on machines: a private app's, as its viewer.

An app's page acts as its viewer inside its own pod (``core/app_pin``). A pod
machine is a pod resource, so the page reaches it when its viewer could, and
the viewer's own machine (``me``) is open to it as it is to the pod's agents:
the pod is the boundary, and its members joined it. Three things close it:

- an app open to every Lemma account uses no machine at all -- whoever opens
  it never agreed to trust its pod;
- a viewer who is not in the pod lends the app nothing;
- a publisher who may not use the pod's machines cannot do it through a
  teammate opening their app (``core/authorization/app_author``).

What the page starts on a machine carries a token of its own, and that token
says so: it is held to all of this as the page is.

Managing a machine -- creating, changing, deleting, granting, resetting, the
browser and its logins -- stays the person's own.

Nothing here starts a machine: every route asked is answered from rows
(``previews``) or refused before a sandbox would be reached. An app running a
command on a real one is ``workspace/tests/e2e/test_app_runs_on_machines_e2e``.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from starlette import status
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from app.core.api.actor_policy import APP_PERSON_ONLY, APP_ROUTE_NOT_ALLOWED
from app.core.api.dependencies import get_uow_factory
from app.core.authorization.app_author import APP_EXCEEDS_AUTHOR
from app.core.authorization.delegation import DEFAULT_POD_AGENT_NAME, AppOrigin
from app.core.authorization.tests.e2e import test_app_author_e2e as author
from app.core.authorization.tests.e2e import test_app_pin_e2e as pin
from app.core.config import settings
from app.modules.identity.contracts.delegated_tokens import mint_delegated_token
from app.modules.test_support.e2e.live_socket import ws_url
from app.modules.test_support.e2e_authz import signup_user
from app.modules.workspace.api.controllers.browser_view_session import (
    remember_principal,
)
from app.modules.workspace.api.controllers.machine_dependencies import caller_for
from app.modules.workspace.api.controllers.machine_socket_auth import (
    CLOSE_NOT_FOUND,
    _caller,
)
from app.modules.workspace.domain.machine_access import CallerKind, MachineAccess
from app.modules.workspace.services.machine_resolver import MachineResolver

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio]

app_hosts = pin.app_hosts
backend_server = pin.backend_server
browser = pin.browser
small_pool = author.small_pool
world = pin.world


async def _pod_machine(client: AsyncClient, pod_id: str, name: str = "shared") -> str:
    created = await client.post(f"/pods/{pod_id}/machines", json={"name": name})
    assert created.status_code == status.HTTP_201_CREATED, created.text
    return created.json()["ref"]


async def _open_to_everyone(client: AsyncClient, pod_id: str) -> None:
    listed = await client.get(f"/pods/{pod_id}/apps")
    assert listed.status_code == status.HTTP_200_OK, listed.text
    for app in listed.json()["items"]:
        changed = await client.patch(
            f"/pods/{pod_id}/apps/{app['name']}", json={"visibility": "PUBLIC"}
        )
        assert changed.status_code == status.HTTP_200_OK, changed.text


async def _roles(owner: AsyncClient, pod_id: str, user: dict, roles: list[str]):
    found = await owner.get(f"/pods/{pod_id}/members/lookup/by-user-id/{user['id']}")
    assert found.status_code == status.HTTP_200_OK, found.text
    changed = await owner.patch(
        f"/pods/{pod_id}/members/{found.json()['pod_member_id']}/roles",
        json={"roles": roles},
    )
    assert changed.status_code == status.HTTP_200_OK, changed.text


@pytest.mark.parametrize("role", ["owner", "POD_USER", "POD_VIEWER"])
async def test_a_private_app_uses_its_viewers_own_machine(
    authenticated_client: AsyncClient,
    async_client: AsyncClient,
    browser: AsyncClient,
    world,
    role: str,
):
    """Every member has one, whatever their role: it is theirs, not the pod's,
    so it needs no role on the pod's machines."""
    viewer = world["owner"]
    if role != "owner":
        viewer = await pin._member(
            authenticated_client, async_client, world["org_id"], world["pod_id"], role
        )
    as_app = pin._from_app(world["origin"], viewer)

    previews = await browser.get("/machines/me/previews", headers=as_app)

    assert previews.status_code == status.HTTP_200_OK, previews.text
    listed = await browser.get("/machines", headers=as_app)
    mine = {m["ref"]: m for m in listed.json()["machines"]}["me"]
    # Use, and no more: the person themselves manages it.
    assert mine["access"] == "use", mine


async def test_an_app_open_to_every_account_uses_no_machine(
    authenticated_client: AsyncClient, browser: AsyncClient, world
):
    ref = await _pod_machine(authenticated_client, world["pod_id"])
    await _open_to_everyone(authenticated_client, world["pod_id"])
    as_app = pin._from_app(world["origin"], world["owner"])

    for machine in ("me", ref):
        for method, path, body in (
            ("POST", "processes", {"command": "id"}),
            ("GET", "files", None),
            ("PUT", "files:content?path=~/.profile", None),
            ("GET", "previews", None),
        ):
            response = await browser.request(
                method, f"/machines/{machine}/{path}", headers=as_app, json=body
            )
            assert response.status_code == status.HTTP_403_FORBIDDEN, (
                f"{method} {machine}/{path}: {response.text}"
            )
            assert pin._code(response) == "MACHINE_PRIVATE_APPS_ONLY", response.text

    listed = await browser.get(
        "/machines", headers=as_app, params={"pod_id": world["pod_id"]}
    )
    refs = {m["ref"]: m["access"] for m in listed.json()["machines"]}
    assert refs == {ref: "status"}, "seen in its pod, and nobody's own machine"


async def test_an_app_open_to_every_account_opens_no_terminal(
    authenticated_client: AsyncClient, backend_server, world
):
    """The stream socket is a second door to the same processes, and a browser
    sends it a cookie with no anti-CSRF check."""
    await _open_to_everyone(authenticated_client, world["pod_id"])

    async with connect(
        ws_url(backend_server, f"/machines/me/processes/{uuid4()}/stream"),
        additional_headers=pin._from_app(world["origin"], world["owner"]),
    ) as socket:
        with pytest.raises(ConnectionClosed) as closed:
            await asyncio.wait_for(socket.recv(), 15)

    assert closed.value.rcvd is not None
    assert closed.value.rcvd.code == CLOSE_NOT_FOUND


async def test_a_viewer_outside_the_pod_lends_a_private_app_nothing(
    async_client: AsyncClient, browser: AsyncClient, world
):
    """A page left open, or an app shared past the pod: its viewer never
    joined, so their own machine is not the app's."""
    stranger = await signup_user(async_client, "app-stranger")
    as_app = pin._from_app(world["origin"], stranger)

    refused = await browser.get("/machines/me/previews", headers=as_app)

    assert refused.status_code == status.HTTP_404_NOT_FOUND, refused.text
    assert pin._code(refused) == "MACHINE_NOT_FOUND", refused.text
    listed = await browser.get("/machines", headers=as_app)
    assert listed.json()["machines"] == [], listed.text


async def test_an_app_is_held_to_what_its_publisher_may_use(
    authenticated_client: AsyncClient, browser: AsyncClient, world
):
    """The app's script is its publisher's. Once they may not use the pod's
    machines, the owner opening their app does not run it anywhere."""
    pod_id = world["pod_id"]
    ref = await _pod_machine(authenticated_client, pod_id)
    as_app = pin._from_app(world["origin"], world["owner"])
    before = await browser.get(f"/machines/{ref}/previews", headers=as_app)
    assert before.status_code == status.HTTP_200_OK, before.text

    await _roles(authenticated_client, pod_id, world["editor"], ["POD_USER"])

    own = await browser.get("/machines/me/previews", headers=as_app)
    assert own.status_code == status.HTTP_403_FORBIDDEN, own.text
    assert pin._code(own) == APP_EXCEEDS_AUTHOR, own.text
    shared = await browser.get(f"/machines/{ref}/previews", headers=as_app)
    assert shared.status_code == status.HTTP_403_FORBIDDEN, shared.text


async def test_an_app_uses_a_machine_of_its_own_pod_as_its_viewer(
    authenticated_client: AsyncClient, browser: AsyncClient, world
):
    ref = await _pod_machine(authenticated_client, world["pod_id"])
    as_app = pin._from_app(world["origin"], world["owner"])

    previews = await browser.get(f"/machines/{ref}/previews", headers=as_app)

    assert previews.status_code == status.HTTP_200_OK, previews.text
    assert previews.json() == {"previews": []}
    listed = await browser.get(
        "/machines", headers=as_app, params={"pod_id": world["pod_id"]}
    )
    assert listed.status_code == status.HTTP_200_OK, listed.text
    refs = {m["ref"]: m for m in listed.json()["machines"]}
    # As its viewer, but never past use: managing is the person's own.
    assert refs[ref]["access"] == "use", refs[ref]


async def test_an_app_does_not_reach_another_pods_machine(
    authenticated_client: AsyncClient, browser: AsyncClient, world
):
    ref = await _pod_machine(authenticated_client, world["other_pod_id"])

    refused = await browser.get(
        f"/machines/{ref}/previews",
        headers=pin._from_app(world["origin"], world["owner"]),
    )

    assert refused.status_code in (
        status.HTTP_403_FORBIDDEN,
        status.HTTP_404_NOT_FOUND,
    ), refused.text


async def test_an_app_copies_no_other_pods_files_onto_its_viewers_machine(
    browser: AsyncClient, world, monkeypatch
):
    """The viewer may read both pods. Refused with the cross-pod switch off
    too: that spares what apps already did, and this none could."""
    monkeypatch.setattr(settings, "app_pin_cross_pod_enforced", False)

    refused = await browser.post(
        "/machines/me/files:sync",
        headers=pin._from_app(world["origin"], world["owner"]),
        json={
            "direction": "from_pod",
            "pod_id": world["other_pod_id"],
            "pod_path": "/plans.md",
            "machine_path": "~/lemma/plans.md",
        },
    )

    assert refused.status_code == status.HTTP_403_FORBIDDEN, refused.text
    assert pin._code(refused) == APP_ROUTE_NOT_ALLOWED, refused.text


async def test_an_app_does_not_manage_its_pods_machines(
    authenticated_client: AsyncClient, browser: AsyncClient, world
):
    pod_id = world["pod_id"]
    ref = await _pod_machine(authenticated_client, pod_id)
    as_app = pin._from_app(world["origin"], world["owner"])

    for method, path, body in (
        ("POST", f"/pods/{pod_id}/machines", {"name": "from-app"}),
        ("PATCH", f"/pods/{pod_id}/machines/shared", {"run_slots": 2}),
        ("GET", f"/pods/{pod_id}/machines/shared/grants", None),
        ("PUT", f"/pods/{pod_id}/machines/shared/grants", {"agents": []}),
        ("DELETE", f"/pods/{pod_id}/machines/shared", None),
    ):
        response = await browser.request(method, path, headers=as_app, json=body)
        assert response.status_code == status.HTTP_403_FORBIDDEN, (
            f"{method} {path}: {response.text}"
        )
        assert pin._code(response) == APP_PERSON_ONLY, f"{method} {path}"

    for method, path, body in (
        ("POST", f"/machines/{ref}:release", None),
        ("POST", f"/machines/{ref}:restart", None),
        ("POST", f"/machines/{ref}:reset", {"scopes": ["home"], "confirm": True}),
        ("GET", f"/machines/{ref}/browser", None),
    ):
        response = await browser.request(method, path, headers=as_app, json=body)
        assert response.status_code == status.HTTP_403_FORBIDDEN, (
            f"{method} {path}: {response.text}"
        )
        assert pin._code(response) == APP_ROUTE_NOT_ALLOWED, f"{method} {path}"

    still = await authenticated_client.get(f"/machines/{ref}")
    assert still.status_code == status.HTTP_200_OK, still.text


async def test_the_browser_logins_and_reset_stay_the_persons(
    browser: AsyncClient, world
):
    as_app = pin._from_app(world["origin"], world["owner"])

    for method, path, body in (
        ("GET", "/machines/me/browser", None),
        ("POST", "/machines/me/browser:access", {"ttl_seconds": 60}),
        ("POST", "/machines/me/browser:navigate", {"url": "https://example.com"}),
        ("GET", "/machines/me/browser/logins", None),
        ("DELETE", "/machines/me/browser/logins/example.com", None),
        ("POST", "/machines/me:reset", {"scopes": ["home"], "confirm": True}),
        ("POST", "/machines/me:release", None),
    ):
        response = await browser.request(method, path, headers=as_app, json=body)
        assert response.status_code == status.HTTP_403_FORBIDDEN, (
            f"{method} {path}: {response.text}"
        )
        assert pin._code(response) == APP_ROUTE_NOT_ALLOWED, f"{method} {path}"


# --- what the page started -----------------------------------------------------


async def _token_of_what_the_page_started(client: AsyncClient, world) -> dict[str, str]:
    """The token a process gets when the owner opens the editor's app and its
    page starts one: the pod's own agent acting for the owner, for that app."""
    listed = await client.get(f"/pods/{world['pod_id']}/apps")
    (app,) = listed.json()["items"]
    token = await mint_delegated_token(
        user_id=UUID(world["owner"]["id"]),
        workload_type="AGENT",
        workload_id=UUID(world["pod_id"]),
        pod_id=UUID(world["pod_id"]),
        session_id=str(uuid4()),
        workload_name=DEFAULT_POD_AGENT_NAME,
        scope=None,
        delegated_tokens_enabled=True,
        app=AppOrigin(app_id=UUID(app["id"]), publisher_id=UUID(world["editor"]["id"])),
    )
    return {"Authorization": f"Bearer {token}"}


async def test_what_a_page_started_gets_no_git_credential(
    authenticated_client: AsyncClient, browser: AsyncClient, world
):
    """The page is refused one and reads whatever its process prints, so the
    process is refused one too -- asking itself, or starting another with it."""
    started = await _token_of_what_the_page_started(authenticated_client, world)
    pod_id = world["pod_id"]

    asked = await browser.post(
        f"/pods/{pod_id}/connectors/github/git-credential",
        headers=started,
        json={"repository": "octo/site"},
    )
    assert asked.status_code == status.HTTP_403_FORBIDDEN, asked.text
    assert pin._code(asked) == APP_PERSON_ONLY, asked.text

    # Nor may it empty the machine it runs on, which the pod's agent may.
    reset = await browser.post(
        "/machines/me:reset", headers=started, json={"scopes": ["processes"]}
    )
    assert reset.status_code == status.HTTP_403_FORBIDDEN, reset.text


async def test_what_a_page_started_loses_machines_when_the_app_is_opened_up(
    authenticated_client: AsyncClient, browser: AsyncClient, world
):
    started = await _token_of_what_the_page_started(authenticated_client, world)
    before = await browser.get("/machines/me/previews", headers=started)
    assert before.status_code == status.HTTP_200_OK, before.text

    await _open_to_everyone(authenticated_client, world["pod_id"])

    after = await browser.get("/machines/me/previews", headers=started)
    assert after.status_code == status.HTTP_403_FORBIDDEN, after.text
    assert pin._code(after) == "MACHINE_PRIVATE_APPS_ONLY", after.text


async def test_what_a_page_started_writes_no_more_than_its_publisher_could(
    authenticated_client: AsyncClient, browser: AsyncClient, world
):
    """The owner may make a table; the app's publisher, a plain member now, may
    not. The page is held to that, and its process is no way around it."""
    pod_id = world["pod_id"]
    started = await _token_of_what_the_page_started(authenticated_client, world)

    async def make_a_table():
        return await browser.post(
            f"/pods/{pod_id}/datastore/tables",
            headers=started,
            json={
                "name": f"t_{uuid4().hex[:8]}",
                "columns": [{"name": "note", "type": "TEXT"}],
            },
        )

    allowed = await make_a_table()
    assert allowed.status_code == status.HTTP_201_CREATED, allowed.text

    await _roles(authenticated_client, pod_id, world["editor"], ["POD_USER"])

    refused = await make_a_table()
    assert refused.status_code == status.HTTP_403_FORBIDDEN, refused.text
    assert pin._code(refused) == APP_EXCEEDS_AUTHOR, refused.text


@pytest.mark.parametrize("via", ["request", "socket"])
async def test_a_page_asking_for_a_machine_many_times_at_once_does_not_starve_itself(
    authenticated_client: AsyncClient, world, small_pool, via: str
):
    """Who the page is, and whether it may, are read on the connection the
    request already holds: on a second one, as many requests at once as the
    pool has connections would wait on each other, and everybody else on them.
    """
    ref = await _pod_machine(authenticated_client, world["pod_id"])
    owner = UUID(world["owner"]["id"])
    pages = [
        await author._page_request(world["origin"]) for _ in range(author._POOL_SIZE)
    ]
    for page in pages:
        page.state.user = SimpleNamespace(id=owner)
        await remember_principal(page, str(owner), {})
    all_hold_one = asyncio.Barrier(author._POOL_SIZE)

    async def ask(page) -> MachineAccess:
        async with get_uow_factory()() as uow:
            await uow.session.execute(text("SELECT 1"))
            await all_hold_one.wait()
            caller = (
                await caller_for(page, uow)
                if via == "request"
                else await _caller(page, owner, uow)
            )
            assert caller.kind is CallerKind.APP
            assert caller.app.publisher_id == UUID(world["editor"]["id"])
            return (await MachineResolver(uow).resolve(ref, caller)).access

    asked = await asyncio.gather(*map(ask, pages))
    assert asked == [MachineAccess.USE] * author._POOL_SIZE
