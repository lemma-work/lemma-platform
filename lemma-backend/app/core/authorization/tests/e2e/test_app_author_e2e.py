"""A pod app's page does no more than its publisher could (``app_author``).

The page acts as its viewer, but its script is the publisher's. An editor's app
opened by the organization owner used to carry the owner's whole authority in
its pod; now a change goes through only when the editor could make it too. That
is also what lets an app edit a connector installation at all: the publisher
must hold ``org.installation.manage`` as well as the viewer.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from starlette import status
from starlette.requests import Request

from app.core.api.actor_policy import APP_ROUTE_NOT_ALLOWED
from app.core.api.dependencies import get_uow_factory
from app.core.app_pin import app_of_connection
from app.core.authorization.app_author import APP_EXCEEDS_AUTHOR
from app.core.authorization.permissions import Permissions
from app.core.authorization.scope import pod_context_scope
from app.core.authorization.tests.e2e import test_app_pin_e2e as pin
from app.core.config import settings
from app.core.infrastructure.db.session import close_engine, get_engine

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio]

app_hosts = pin.app_hosts
browser = pin.browser
world = pin.world


def _install(world) -> str:
    return (
        f"/organizations/{world['org_id']}/connectors/auth-configs/"
        f"missing_{uuid4().hex[:8]}"
    )


async def test_an_editors_app_cannot_make_the_editor_a_pod_admin(
    browser: AsyncClient, world
):
    """The escalation the route-by-route refusals were for (review of #1059):
    the owner opens the editor's app, and its script promotes the editor. The
    editor cannot manage members, so the owner opening it lends them nothing.
    """
    owner = pin._cookie(world["owner"])
    found = await browser.get(
        f"/pods/{world['pod_id']}/members/lookup/by-user-id/{world['editor']['id']}",
        headers=owner,
    )
    assert found.status_code == status.HTTP_200_OK, found.text
    path = f"/pods/{world['pod_id']}/members/{found.json()['pod_member_id']}/roles"

    as_app = await browser.patch(
        path,
        headers=pin._from_app(world["origin"], world["owner"]),
        json={"roles": ["POD_ADMIN"]},
    )

    assert as_app.status_code == status.HTTP_403_FORBIDDEN, as_app.text
    assert pin._code(as_app) == APP_EXCEEDS_AUTHOR, as_app.text
    assert "publisher" in as_app.json()["message"]
    still = await browser.get(
        f"/pods/{world['pod_id']}/members/{found.json()['pod_member_id']}",
        headers=owner,
    )
    assert "POD_ADMIN" not in still.json()["roles"], still.text


async def test_an_editors_app_still_writes_what_the_editor_could(
    browser: AsyncClient, world
):
    """The ceiling is the publisher's, not a ban: a table the editor could make
    the owner makes through the editor's app."""
    response = await browser.post(
        f"/pods/{world['pod_id']}/datastore/tables",
        headers=pin._from_app(world["origin"], world["owner"]),
        json={
            "name": f"t_{uuid4().hex[:8]}",
            "enable_rls": False,
            "columns": [{"name": "note", "type": "TEXT"}],
        },
    )

    assert response.status_code == status.HTTP_201_CREATED, response.text


async def test_an_editors_app_cannot_edit_an_installation(browser: AsyncClient, world):
    """The editor holds no ``org.installation.manage``: refused before the
    installation is even looked up."""
    response = await browser.patch(
        _install(world),
        headers=pin._from_app(world["origin"], world["owner"]),
        json={"name": "renamed"},
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN, response.text
    assert pin._code(response) == APP_EXCEEDS_AUTHOR, response.text


async def test_an_owners_app_edits_installations_for_its_owner(
    browser: AsyncClient, world
):
    """Published by someone who manages installations, the app may edit one:
    an onboarding app sets connectors up. Here the installation is missing, so
    the answer is the service's, past both the pin and the publisher."""
    origin = await pin._app(
        browser, world["pod_id"], headers=pin._cookie(world["owner"])
    )
    install = _install(world)

    edited = await browser.patch(
        install,
        headers=pin._from_app(origin, world["owner"]),
        json={"name": "renamed"},
    )
    refreshed = await browser.post(
        f"{install}/operations/refresh",
        headers=pin._from_app(origin, world["owner"]),
    )

    for response in (edited, refreshed):
        assert pin._code(response) not in {
            APP_ROUTE_NOT_ALLOWED,
            APP_EXCEEDS_AUTHOR,
        }, response.text
        assert response.status_code == status.HTTP_404_NOT_FOUND, response.text


async def test_the_publisher_viewing_their_own_app_is_themselves(
    browser: AsyncClient, world
):
    """Nobody else to bound them by: the editor's own write goes through."""
    response = await browser.post(
        f"/pods/{world['pod_id']}/datastore/tables",
        headers=pin._from_app(world["origin"], world["editor"]),
        json={
            "name": f"t_{uuid4().hex[:8]}",
            "enable_rls": False,
            "columns": [{"name": "note", "type": "TEXT"}],
        },
    )

    assert response.status_code == status.HTTP_201_CREATED, response.text


async def test_a_preview_of_a_release_nobody_published_changes_nothing(
    browser: AsyncClient, world
):
    """A preview host runs the release it names, whose publisher may not be the
    live one's. Naming a release that settles on no publisher holds the page to
    nobody: even the editor, viewing, cannot write through it."""
    slug_host = world["origin"].removeprefix("https://")
    slug, _, domain = slug_host.partition(".")
    preview = f"https://{slug}--r999.{domain}"

    response = await browser.post(
        f"/pods/{world['pod_id']}/datastore/tables",
        headers=pin._from_app(preview, world["editor"]),
        json={
            "name": f"t_{uuid4().hex[:8]}",
            "enable_rls": False,
            "columns": [{"name": "note", "type": "TEXT"}],
        },
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN, response.text
    assert pin._code(response) == APP_EXCEEDS_AUTHOR, response.text


_POOL_SIZE = 2


@pytest.fixture
async def small_pool(monkeypatch, world) -> AsyncIterator[None]:
    """A real pool of two, as a deployment has a real pool of a few.

    After ``world``, which needs no such limit. Tests run unpooled otherwise,
    and an unpooled engine cannot run out.
    """
    monkeypatch.setattr(settings, "db_pool_in_testing", True)
    monkeypatch.setattr(settings, "db_pool_size", _POOL_SIZE)
    monkeypatch.setattr(settings, "db_pool_timeout_seconds", 2.0)
    await close_engine()
    assert get_engine().pool.size() == _POOL_SIZE
    yield
    await close_engine()


async def _page_request(origin: str) -> Request:
    """A request from the app's page, as ``pin_app_request`` leaves it."""
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/",
            "query_string": b"",
            "headers": [(b"origin", origin.encode()), (b"host", b"testserver")],
            "state": {},
        }
    )
    request.state.app_request = await app_of_connection(request)
    return request


async def test_a_page_asking_for_many_changes_at_once_does_not_starve_itself(
    world, small_pool
):
    """The publisher is looked up while the change's own transaction is open.

    On a second connection, a page making as many changes at once as the pool
    has connections stopped everything: each held one and waited for another,
    until every one of them, and everybody else's request, timed out.
    """
    owner = UUID(world["owner"]["id"])
    pod_id = UUID(world["pod_id"])
    requests = [await _page_request(world["origin"]) for _ in range(_POOL_SIZE)]
    all_hold_one = asyncio.Barrier(_POOL_SIZE)

    async def change(request: Request) -> bool:
        async with pod_context_scope(
            get_uow_factory(), request=request, user_id=owner, pod_id=pod_id
        ) as scope:
            await scope.uow.session.execute(text("SELECT 1"))
            await all_hold_one.wait()
            allowed = await scope.ctx.can(Permissions.DATASTORE_TABLE_CREATE)
            assert scope.ctx.app_author is not None
            assert scope.ctx.app_author.user_id == UUID(world["editor"]["id"])
            return allowed

    assert await asyncio.gather(*map(change, requests)) == [True] * _POOL_SIZE


async def _releases(db_session, origin: str, by: list[str]) -> None:
    """Releases 1..n of the app at ``origin``, each by ``by[i]``; the last live."""
    from uuid import UUID

    from sqlalchemy import select

    from app.modules.apps.infrastructure.models import AppModel, AppReleaseModel

    slug = origin.removeprefix("https://").split(".", 1)[0]
    app = (
        await db_session.execute(select(AppModel).where(AppModel.public_slug == slug))
    ).scalar_one()
    release = None
    for number, user_id in enumerate(by, start=1):
        release = AppReleaseModel(
            app_id=app.id,
            version=f"{uuid4().hex}{number}",
            release_number=number,
            dist_root_path=f"apps/{app.id}/{number}",
            created_by=UUID(user_id),
        )
        db_session.add(release)
        await db_session.flush()
    app.current_release_id = release.id
    await db_session.commit()


async def test_a_preview_is_bound_by_the_publisher_of_the_release_it_names(
    browser: AsyncClient, world, db_session
):
    """Release 1 is the editor's, release 2 -- live -- the owner's. The owner
    viewing the live app is themselves; viewing release 1's preview, they are
    held to the editor, who cannot make anyone a pod admin."""
    await _releases(
        db_session, world["origin"], [world["editor"]["id"], world["owner"]["id"]]
    )
    slug, _, domain = world["origin"].removeprefix("https://").partition(".")
    preview = f"https://{slug}--r1.{domain}"
    found = await browser.get(
        f"/pods/{world['pod_id']}/members/lookup/by-user-id/{world['editor']['id']}",
        headers=pin._cookie(world["owner"]),
    )
    path = f"/pods/{world['pod_id']}/members/{found.json()['pod_member_id']}/roles"

    as_preview = await browser.patch(
        path,
        headers=pin._from_app(preview, world["owner"]),
        json={"roles": ["POD_ADMIN"]},
    )
    as_live = await browser.patch(
        path,
        headers=pin._from_app(world["origin"], world["owner"]),
        json={"roles": ["POD_ADMIN"]},
    )

    assert pin._code(as_preview) == APP_EXCEEDS_AUTHOR, as_preview.text
    assert as_live.status_code == status.HTTP_200_OK, as_live.text


async def test_asking_members_from_an_app_is_bound_by_its_publisher(
    browser: AsyncClient,
    authenticated_client: AsyncClient,
    async_client,
    world,
    db_session,
):
    """A route this change opens to apps: asking members to connect. The owner
    viewing an editor's app gets past the bound (the editor manages the pod's
    connectors), to the connector lookup; viewing a member's build, refused."""
    path = f"/pods/{world['pod_id']}/connectors/missing-{uuid4().hex[:6]}/ask-members"

    editors = await browser.post(
        path, headers=pin._from_app(world["origin"], world["owner"])
    )
    assert pin._code(editors) != APP_EXCEEDS_AUTHOR, editors.text
    assert editors.status_code == status.HTTP_404_NOT_FOUND, editors.text

    member = await pin._member(
        authenticated_client, async_client, world["org_id"], world["pod_id"], "POD_USER"
    )
    await _releases(db_session, world["origin"], [member["id"]])
    members = await browser.post(
        path, headers=pin._from_app(world["origin"], world["owner"])
    )

    assert members.status_code == status.HTTP_403_FORBIDDEN, members.text
    assert pin._code(members) == APP_EXCEEDS_AUTHOR, members.text
