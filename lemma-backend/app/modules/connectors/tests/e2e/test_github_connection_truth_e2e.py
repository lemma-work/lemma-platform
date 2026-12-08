"""The Connections read says GitHub is ready only when it is.

A connected GitHub account reaches nothing until an installation of the App
that its Lemma organization holds is behind it. ``GET /pods/{pod_id}/connections``
used to judge GitHub like any app -- the account is connected, so ``ready`` --
while the account page said the installation was missing, and a plugin's own
Connect said a third thing. Now the row is ``install`` until an installation is
usable, and ``me.github`` says why, by who can fix it:

- ``install``: the App is installed on nothing the account can see;
- ``github_admin``: it is, on a GitHub organization this person is not an admin
  of -- whichever Lemma organizations hold it elsewhere;
- ``github_permission``: the installation never granted the App Members: read,
  so GitHub cannot say who its admins are;
- ``lemma_admin``: they are its GitHub admin, and may not install apps here.

- ``choose``: they are its GitHub admin and may install apps here -- also
  when another organization holds it already. The read binds nothing; picking
  it on the account is the claim, and the row is ready after.

GitHub is answered at the HTTP boundary (``tests/support/fake_github.py``).
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from sqlalchemy import func
from starlette import status

from app.modules.connectors.infrastructure.models.connector_installation import (
    ConnectorInstallation,
)
from app.modules.connectors.tests.e2e.test_app_connector_e2e import (
    GitHubWorld,
    _github_world,
)
from app.modules.connectors.tests.e2e.test_github_installation_binding_e2e import (
    _account_in,
    _holders,
    _installation_id,
)
from app.modules.connectors.tests.support.fake_github import FakeGitHub, answer_github
from app.modules.test_support.e2e_authz import auth_headers

pytestmark = pytest.mark.e2e


@pytest.fixture
def github(monkeypatch) -> FakeGitHub:
    return answer_github(monkeypatch)


async def _per_member(world: GitHubWorld) -> None:
    declared = await world.scenario.owner_client.post(
        f"/pods/{world.pod_id}/connectors",
        json={"slug": "github", "auth_config_id": world.auth_config_id},
    )
    assert declared.status_code == status.HTTP_201_CREATED, declared.text


async def _mine_here(db_session, world: GitHubWorld, user: dict, token: str) -> str:
    """``user``'s GitHub account, signed in as ``token``, in use in the pod."""
    account_id = await _account_in(
        db_session,
        org_id=str(world.org_id),
        user_id=user["id"],
        token=token,
        auth_config_id=UUID(world.auth_config_id),
    )
    used = await world.scenario.async_client.post(
        f"/pods/{world.pod_id}/connector-accounts",
        headers=auth_headers(user),
        json={"account_id": account_id},
    )
    assert used.status_code == status.HTTP_201_CREATED, used.text
    return account_id


async def _me(world: GitHubWorld, user: dict) -> dict:
    response = await world.scenario.async_client.get(
        f"/pods/{world.pod_id}/connections", headers=auth_headers(user)
    )
    assert response.status_code == status.HTTP_200_OK, response.text
    (row,) = [one for one in response.json()["items"] if one["slug"] == "github"]
    return row["me"]


async def _pick(world: GitHubWorld, user: dict, account_id: str, installation_id):
    """Picking the installation on the account: the explicit claim."""
    picked = await world.scenario.async_client.post(
        f"/organizations/{world.org_id}/connectors/accounts/{account_id}"
        "/github/installations",
        headers=auth_headers(user),
        json={"installation_id": installation_id},
    )
    assert picked.status_code == status.HTTP_200_OK, picked.text


async def _held_elsewhere(db_session, scenario, installation_id: str) -> UUID:
    """Another Lemma organization holds the installation, proven."""
    created = await scenario.owner_client.post(
        "/organizations", json={"name": f"Elsewhere {uuid4().hex[:8]}"}
    )
    assert created.status_code == 201, created.text
    other = UUID(created.json()["id"])
    db_session.add(
        ConnectorInstallation(
            connector_id="github",
            external_id=installation_id,
            organization_id=other,
            proven_at=func.now(),
        )
    )
    await db_session.commit()
    return other


async def test_connected_but_installed_on_nothing_is_install_not_ready(
    scenario, db_session, github
):
    world = await _github_world(scenario, db_session)
    await _per_member(world)
    token = github.person("alice-gh")
    await _mine_here(db_session, world, world.alice, token)

    me = await _me(world, world.alice)

    assert me["standing"] == "install"
    assert me["github"]["wait"] == "install"


async def test_seeing_another_orgs_installation_waits_on_its_github_admin(
    scenario, db_session, github
):
    """The Connections page said READY here, the account said install, and a
    plugin said a third thing. One answer now: an admin of `octo` has to."""
    world = await _github_world(scenario, db_session)
    await _per_member(world)
    token = github.person("alice-gh", member_of={"octo"})
    installation_id = _installation_id()
    github.install(installation_id, on="octo")
    github.users[token].sees.add(installation_id)
    await _held_elsewhere(db_session, scenario, installation_id)
    await _mine_here(db_session, world, world.alice, token)

    me = await _me(world, world.alice)

    assert me["standing"] == "install"
    assert me["github"]["wait"] == "github_admin"
    assert me["github"]["login"] == "octo"
    assert me["github"]["manage_url"].endswith(
        f"/organizations/octo/settings/installations/{installation_id}"
    )
    assert UUID(scenario.org_id) not in await _holders(db_session, installation_id)


async def test_an_installation_without_members_read_waits_on_accepting_it(
    scenario, db_session, github
):
    """Without Members: read GitHub cannot say who the GitHub organization's
    admins are, so even its admin is told what unblocks it, not that they
    are not an admin."""
    world = await _github_world(scenario, db_session)
    await _per_member(world)
    token = github.person("owner-gh", admin_of={"octo"})
    installation_id = _installation_id()
    github.install(installation_id, on="octo", members=False)
    github.users[token].sees.add(installation_id)
    await _mine_here(db_session, world, scenario.owner_user, token)

    me = await _me(world, scenario.owner_user)

    assert me["standing"] == "install"
    assert me["github"]["wait"] == "github_permission"
    assert me["github"]["login"] == "octo"
    assert await _holders(db_session, installation_id) == set()


async def test_a_github_admin_who_may_not_install_apps_here_waits_on_one_who_may(
    scenario, db_session, github
):
    world = await _github_world(scenario, db_session)
    await _per_member(world)
    token = github.person("alice-gh", admin_of={"octo"})
    installation_id = _installation_id()
    github.install(installation_id, on="octo")
    github.users[token].sees.add(installation_id)
    await _mine_here(db_session, world, world.alice, token)

    me = await _me(world, world.alice)

    assert me["standing"] == "install"
    assert me["github"]["wait"] == "lemma_admin"
    assert await _holders(db_session, installation_id) == set()


async def test_a_github_admin_who_installs_apps_here_picks_it_beside_another_org(
    scenario, db_session, github
):
    """The journey that looped: the installation is another Lemma
    organization's already, and this organization's owner administers it on
    GitHub. The Connections page offers it; picking it binds it here too --
    ready, and both organizations hold it. Reading alone binds nothing."""
    world = await _github_world(scenario, db_session)
    await _per_member(world)
    token = github.person("owner-gh", admin_of={"octo"})
    installation_id = _installation_id()
    github.install(installation_id, on="octo")
    github.users[token].sees.add(installation_id)
    other = await _held_elsewhere(db_session, scenario, installation_id)
    account_id = await _mine_here(db_session, world, scenario.owner_user, token)

    me = await _me(world, scenario.owner_user)

    assert me["standing"] == "install"
    assert me["github"]["wait"] == "choose"
    assert [one["installation_id"] for one in me["github"]["choices"]] == [
        installation_id
    ]
    assert await _holders(db_session, installation_id) == {other}

    await _pick(world, scenario.owner_user, account_id, installation_id)

    assert (await _me(world, scenario.owner_user))["standing"] == "ready"
    assert await _holders(db_session, installation_id) == {other, world.org_id}


async def test_a_github_that_does_not_answer_cannot_hold_the_page(
    scenario, db_session, github, monkeypatch
):
    """The page renders rows it already has; GitHub gets a budget for the one
    account it has to ask about. Past it the row says GitHub did not answer
    -- not ready, check again -- instead of the page hanging."""
    import asyncio

    from app.modules.connectors.api import dependencies

    async def _hangs(_path: str) -> None:
        await asyncio.sleep(30)

    monkeypatch.setattr(dependencies, "GITHUB_PAGE_BUDGET_SECONDS", 0.05)
    github.before_api_request = _hangs
    world = await _github_world(scenario, db_session)
    await _per_member(world)
    token = github.person("alice-gh")
    await _mine_here(db_session, world, world.alice, token)

    me = await asyncio.wait_for(_me(world, world.alice), timeout=10)

    assert me["standing"] == "install"
    assert me["github"]["wait"] == "check"


async def _shared_github(
    scenario, db_session, github, credentials: dict[str, str] | None = None
) -> tuple[GitHubWorld, str, str]:
    """A SHARED GitHub connector running as the owner's account, which sees an
    installation on ``octo`` -- a GitHub organization the owner administers --
    that no Lemma organization holds yet."""
    world = await _github_world(scenario, db_session)
    declared = await scenario.owner_client.post(
        f"/pods/{world.pod_id}/connectors",
        json={
            "slug": "github",
            "auth_config_id": world.auth_config_id,
            "mode": "SHARED",
        },
    )
    assert declared.status_code == status.HTTP_201_CREATED, declared.text
    token = github.person("owner-gh", admin_of={"octo"})
    installation_id = _installation_id()
    github.install(installation_id, on="octo")
    github.users[token].sees.add(installation_id)
    account_id = await _account_in(
        db_session,
        org_id=str(world.org_id),
        user_id=scenario.owner_user["id"],
        token=token,
        auth_config_id=UUID(world.auth_config_id),
        credentials=credentials,
    )
    shared = await scenario.async_client.post(
        f"/pods/{world.pod_id}/connector-accounts",
        headers=auth_headers(scenario.owner_user),
        json={"account_id": account_id, "visibility": "POD"},
    )
    assert shared.status_code == status.HTTP_201_CREATED, shared.text
    pointed = await scenario.owner_client.patch(
        f"/pods/{world.pod_id}/connectors/github",
        json={"shared_pod_account_id": shared.json()["id"]},
    )
    assert pointed.status_code == status.HTTP_200_OK, pointed.text
    return world, installation_id, account_id


async def test_a_shared_account_is_offered_to_its_owner_and_bound_on_their_pick(
    scenario, db_session, github
):
    """A shared GitHub account runs for everyone, and anyone may open the
    page. Binding hands the organization the App's token on every repository
    in the installation, so it happens only on the owner's own pick, on their
    proof -- never because somebody, the owner included, loaded the page."""
    world, installation_id, account_id = await _shared_github(
        scenario, db_session, github
    )

    for_alice = await _me(world, world.alice)

    assert for_alice["standing"] == "install"
    assert for_alice["github"]["wait"] == "github_admin"
    assert for_alice["github"]["login"] == "octo"
    assert await _holders(db_session, installation_id) == set()

    for_owner = await _me(world, scenario.owner_user)

    assert for_owner["standing"] == "install"
    assert for_owner["github"]["wait"] == "choose"
    assert await _holders(db_session, installation_id) == set()

    await _pick(world, scenario.owner_user, account_id, installation_id)

    assert (await _me(world, scenario.owner_user))["standing"] == "ready"
    assert await _holders(db_session, installation_id) == {world.org_id}
    assert (await _me(world, world.alice))["standing"] == "ready"


async def test_a_shared_account_whose_token_is_dead_still_lists_the_page(
    scenario, db_session, github
):
    """Review of #1260: asking GitHub refreshes the account's token first, and
    a refresh GitHub refuses raised straight through the read -- so a shared
    account with a dead token failed the whole page, every connector with
    it, for everyone in the pod, on every load. The row says GitHub could not
    be asked; the page answers."""
    from datetime import datetime, timedelta, timezone

    world, installation_id, _ = await _shared_github(
        scenario,
        db_session,
        github,
        credentials={
            "access_token": "gho_expired",
            "refresh_token": "ghr_github-forgot-this",
            "expires_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
        },
    )

    for user in (world.alice, scenario.owner_user):
        me = await _me(world, user)
        assert me["standing"] == "install"
        assert me["github"]["wait"] == "check"
    assert await _holders(db_session, installation_id) == set()
