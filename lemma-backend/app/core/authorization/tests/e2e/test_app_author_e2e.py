"""A pod app's page does no more than its publisher could (``app_author``).

The page acts as its viewer, but its script is the publisher's. An editor's app
opened by the organization owner used to carry the owner's whole authority in
its pod; now a change goes through only when the editor could make it too. That
is also what lets an app edit a connector installation at all: the publisher
must hold ``org.installation.manage`` as well as the viewer.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from httpx import AsyncClient
from starlette import status

from app.core.api.actor_policy import APP_ROUTE_NOT_ALLOWED
from app.core.authorization.app_author import APP_EXCEEDS_AUTHOR
from app.core.authorization.tests.e2e import test_app_pin_e2e as pin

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
