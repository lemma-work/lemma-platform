"""An APP pod connector, end to end: the organization's GitHub bot.

Declared by anyone who may manage the pod's connectors -- from an app's page
too, since it puts nobody's credential in play -- and used by anyone with
``connector.use``: every call is the App, on the installation the call's
repository owner has it on. Only installations proven to the organization and
on a GitHub organization count. Everything that needs an account refuses it,
and the deprecated installation route never lands on it.

GitHub is stood in for at two points only: minting an installation token
(``github_presenter.installation_token``) and the operation's HTTP call (the
OpenAPI executor), which reports back the token that reached it.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import UTC, datetime
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from starlette import status

from app.core.config import settings
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.connectors.domain.app_installation import AppInstallation
from app.modules.connectors.infrastructure.models.account import Account
from app.modules.connectors.infrastructure.models.auth_config import AuthConfig
from app.modules.connectors.infrastructure.models.connector import Connector
from app.modules.connectors.infrastructure.models.connector_installation import (
    ConnectorInstallation,
)
from app.modules.connectors.infrastructure.models.connector_operation import (
    ConnectorOperation,
)
from app.modules.connectors.tests.e2e.test_pod_connectors_e2e import _EXECUTOR
from app.modules.test_support.e2e.builders import E2EScenario
from app.modules.test_support.e2e_authz import auth_headers

pytestmark = pytest.mark.e2e

APP_DOMAIN = "apps.appconnector.test"
_GITHUB_MINT = (
    "app.modules.connectors.services.execution.github_presenter.installation_token"
)


async def _echo_token(_self, *, third_party_credentials, **_kwargs):
    return {"token": third_party_credentials.get("access_token")}


async def _minted(installation_id: str) -> str:
    return f"ghs_{installation_id}"


@pytest.fixture(autouse=True)
def _github_stood_in(monkeypatch):
    # GitHub's token endpoint, which is the network: the presenter itself runs.
    monkeypatch.setattr(_GITHUB_MINT, _minted)
    monkeypatch.setattr(settings, "app_base_domain", APP_DOMAIN)


def _installation_id() -> str:
    return str(random.randint(10**9, 10**10 - 1))


@dataclass
class GitHubWorld:
    scenario: E2EScenario
    auth_config_id: str
    installation_name: str
    #: An operation GitHub lets the App make, and one it keeps for people.
    app_operation: str
    person_operation: str
    alice: dict
    editor: dict
    viewer: dict

    @property
    def pod_id(self) -> str:
        return self.scenario.pod_id

    @property
    def org_id(self) -> UUID:
        return UUID(self.scenario.org_id)

    async def declare_bot(self, **extra: object):
        return await self.scenario.owner_client.post(
            f"/pods/{self.pod_id}/connectors",
            json={"auth_config_id": self.auth_config_id, "mode": "APP", **extra},
        )

    async def run(self, user: dict, operation: str, payload: dict, **body):
        with patch(_EXECUTOR, new=_echo_token):
            return await self.scenario.async_client.post(
                f"/pods/{self.pod_id}/connectors/github/operations/{operation}/execute",
                headers=auth_headers(user),
                json={"payload": payload, **body},
            )


async def _github_world(scenario: E2EScenario, db_session) -> GitHubWorld:
    await scenario.create_org_with_pod(name_prefix="App Connector")
    if await db_session.get(Connector, "github") is None:
        db_session.add(
            Connector(
                id="github",
                title="GitHub",
                kinds=[{"kind": "http", "auth_scheme": "OAUTH2"}],
                is_active=True,
            )
        )
    install = AuthConfig(
        organization_id=UUID(scenario.org_id),
        connector_id="github",
        kind="http",
        config_source="SYSTEM_DEFAULT",
        status="ACTIVE",
        name=f"github-{uuid4().hex[:8]}",
    )
    db_session.add(install)
    suffix = uuid4().hex[:8]
    app_operation, person_operation = f"issues_probe_{suffix}", f"gists_probe_{suffix}"
    for name, token_kind in (
        (app_operation, "installation_ok"),
        (person_operation, "user_only"),
    ):
        db_session.add(
            ConnectorOperation(
                id=f"github:http:{name}",
                connector_id="github",
                kind="http",
                name=name,
                provider_operation_name=name,
                description=name,
                input_schema={"type": "object"},
                output_schema={"type": "object"},
                execution={"github_token_kind": token_kind},
            )
        )
    await db_session.commit()
    users: dict[str, dict] = {}
    for name, role in (
        ("alice", "POD_USER"),
        ("editor", "POD_EDITOR"),
        ("viewer", "POD_VIEWER"),
    ):
        users[name] = await scenario.create_user(f"appconn-{name}")
        await scenario.add_user_to_pod(user=users[name], role=role)
    return GitHubWorld(
        scenario=scenario,
        auth_config_id=str(install.id),
        installation_name=install.name,
        app_operation=app_operation,
        person_operation=person_operation,
        **users,
    )


async def _bound(
    db_session,
    world: GitHubWorld,
    *,
    login: str,
    account_type: str = "Organization",
    proven: bool = True,
    checked: bool = True,
) -> str:
    """An App installation bound to the world's organization: already checked,
    or (``checked=False``) as a fresh install leaves it, GitHub not yet asked."""
    installation_id = _installation_id()
    db_session.add(
        ConnectorInstallation(
            connector_id="github",
            external_id=installation_id,
            organization_id=world.org_id,
            proven_at=datetime.now(UTC) if proven else None,
            details=(
                {
                    "account": {
                        "login": login,
                        "type": account_type,
                        "repository_selection": "selected",
                        "checked_at": datetime.now(UTC).isoformat(),
                    }
                }
                if checked
                else {}
            ),
        )
    )
    await db_session.commit()
    return installation_id


def _from_app(origin: str, user: dict) -> dict[str, str]:
    return {
        "Cookie": f"sAccessToken={user['token']}",
        "rid": "session",
        "Origin": origin,
    }


# -- declaring the bot ---------------------------------------------------------


async def test_an_editor_adds_the_bot_from_an_apps_page(scenario, db_session, test_app):
    """It puts nobody's credential in play, so it is not a person-only act: a
    plugin sets itself up from inside its app. Managing connectors is still
    what it takes."""
    world = await _github_world(scenario, db_session)
    await _bound(db_session, world, login=f"octo-{uuid4().hex[:6]}")
    made = await world.scenario.owner_client.post(
        f"/pods/{world.pod_id}/apps",
        json={"name": "setup_app", "public_slug": f"setup-{uuid4().hex[:6]}"},
    )
    assert made.status_code == status.HTTP_201_CREATED, made.text
    origin = f"https://{made.json()['public_slug']}.{APP_DOMAIN}"

    async with AsyncClient(
        transport=ASGITransport(app=test_app), base_url="http://testserver"
    ) as browser:
        as_member = await browser.post(
            f"/pods/{world.pod_id}/connectors",
            headers=_from_app(origin, world.alice),
            json={"auth_config_id": world.auth_config_id, "mode": "APP"},
        )
        as_editor = await browser.post(
            f"/pods/{world.pod_id}/connectors",
            headers=_from_app(origin, world.editor),
            json={"auth_config_id": world.auth_config_id, "mode": "APP"},
        )

    assert as_member.status_code == status.HTTP_403_FORBIDDEN, as_member.text
    assert as_editor.status_code == status.HTTP_201_CREATED, as_editor.text
    declared = as_editor.json()
    assert (declared["slug"], declared["mode"]) == ("github", "APP")
    assert declared["status"] == "READY"
    assert declared["shared_pod_account_id"] is None


async def test_a_lemma_has_one_bot(scenario, db_session):
    """Two APP connectors would be the same bot under two names: a second is
    refused, whether declared or changed to APP."""
    world = await _github_world(scenario, db_session)
    await _bound(db_session, world, login="acme")
    first = await world.declare_bot()
    assert first.status_code == status.HTTP_201_CREATED, first.text

    second = await world.declare_bot(slug="github-bot-two")
    per_member = await world.scenario.owner_client.post(
        f"/pods/{world.pod_id}/connectors",
        json={
            "auth_config_id": world.auth_config_id,
            "mode": "PER_MEMBER",
            "slug": "github-mine",
        },
    )
    assert per_member.status_code == status.HTTP_201_CREATED, per_member.text
    switched = await world.scenario.owner_client.patch(
        f"/pods/{world.pod_id}/connectors/github-mine", json={"mode": "APP"}
    )
    again = await world.scenario.owner_client.patch(
        f"/pods/{world.pod_id}/connectors/{first.json()['slug']}",
        json={"mode": "APP"},
    )

    for refused in (second, switched):
        assert refused.status_code == status.HTTP_400_BAD_REQUEST, refused.text
        assert refused.json()["details"]["reason"] == "app_mode_one_per_pod"
    assert again.status_code == status.HTTP_200_OK, again.text


async def test_only_github_can_be_the_bot(scenario, db_session):
    world = await _github_world(scenario, db_session)
    other = AuthConfig(
        organization_id=world.org_id,
        connector_id=f"crm-{uuid4().hex[:6]}",
        kind="http",
        config_source="SYSTEM_DEFAULT",
        status="ACTIVE",
        name=f"crm-{uuid4().hex[:6]}",
    )
    db_session.add(
        Connector(id=other.connector_id, title="CRM", kinds=[{"kind": "http"}])
    )
    db_session.add(other)
    await db_session.commit()

    refused = await world.scenario.owner_client.post(
        f"/pods/{world.pod_id}/connectors",
        json={"auth_config_id": str(other.id), "mode": "APP"},
    )

    assert refused.json()["code"] == "POD_CONNECTOR_INVALID", refused.text
    assert refused.json()["details"]["reason"] == "app_mode_github_only"


# -- calling as the bot --------------------------------------------------------


async def test_a_member_calls_as_the_bot_on_the_owners_installation(
    scenario, db_session
):
    """Whatever ``act_as`` says, and asked by a person rather than a function:
    on an APP connector every call is the App, and nobody's token is used."""
    world = await _github_world(scenario, db_session)
    login = f"octo-{uuid4().hex[:6]}"
    octo = await _bound(db_session, world, login=login)
    other = await _bound(db_session, world, login=f"acme-{uuid4().hex[:6]}")
    assert (await world.declare_bot()).status_code == status.HTTP_201_CREATED

    ran = await world.run(
        world.alice,
        world.app_operation,
        {"repository": f"{login.upper()}/widgets"},
        act_as="app",
    )
    plain = await world.run(
        world.alice, world.app_operation, {"owner": login}, act_as="user"
    )

    assert ran.status_code == status.HTTP_200_OK, ran.text
    assert ran.json()["result"] == {"token": f"ghs_{octo}"}
    assert plain.json()["result"] == {"token": f"ghs_{octo}"}
    assert other != octo


async def test_the_bot_refuses_what_it_cannot_decide_or_do(scenario, db_session):
    world = await _github_world(scenario, db_session)
    await _bound(db_session, world, login=f"octo-{uuid4().hex[:6]}")
    await _bound(db_session, world, login=f"acme-{uuid4().hex[:6]}")
    assert (await world.declare_bot()).status_code == status.HTTP_201_CREATED

    ambiguous = await world.run(world.alice, world.app_operation, {})
    elsewhere = await world.run(world.alice, world.app_operation, {"owner": "globex"})
    person_only = await world.run(world.alice, world.person_operation, {})
    viewer = await world.run(world.viewer, world.app_operation, {"owner": "globex"})

    assert ambiguous.status_code == status.HTTP_409_CONFLICT, ambiguous.text
    assert ambiguous.json()["code"] == "APP_INSTALLATION_AMBIGUOUS"
    assert len(ambiguous.json()["details"]["logins"]) == 2
    assert elsewhere.json()["code"] == "APP_NOT_INSTALLED", elsewhere.text
    assert elsewhere.json()["details"]["owner"] == "globex"
    assert person_only.json()["code"] == "APP_IDENTITY_UNAVAILABLE", person_only.text
    assert person_only.json()["details"]["reason"] == "user_only_operation"
    assert viewer.status_code == status.HTTP_403_FORBIDDEN, viewer.text


async def test_listing_the_bots_operations_leaves_out_person_only_ones(
    scenario, db_session
):
    world = await _github_world(scenario, db_session)
    await _bound(db_session, world, login=f"octo-{uuid4().hex[:6]}")
    assert (await world.declare_bot()).status_code == status.HTTP_201_CREATED

    listed = await world.scenario.async_client.get(
        f"/pods/{world.pod_id}/connectors/github/operations",
        headers=auth_headers(world.alice),
        params={"query": "probe"},
    )

    assert listed.status_code == status.HTTP_200_OK, listed.text
    names = {item["name"] for item in listed.json()["items"]}
    assert world.app_operation in names
    assert world.person_operation not in names


async def test_unproven_and_personal_installations_do_not_count(scenario, db_session):
    """An unproven binding may have been squatted on; a personal installation
    would hand one person's own repositories to the whole Lemma."""
    world = await _github_world(scenario, db_session)
    await _bound(db_session, world, login="squatted", proven=False)
    await _bound(db_session, world, login="ada-lovelace", account_type="User")
    declared = await world.declare_bot()
    assert declared.status_code == status.HTTP_201_CREATED, declared.text

    assert declared.json()["status"] == "NEEDS_INSTALLATION"
    refused = await world.run(
        world.alice, world.app_operation, {"owner": "ada-lovelace"}
    )
    assert refused.json()["code"] == "APP_NOT_INSTALLED", refused.text


_FETCHER = (
    "app.modules.connectors.services.auth.github_app_installations"
    ".fetch_app_installation"
)


async def test_a_fresh_installation_is_asked_about_before_the_bot_reads_ready(
    scenario, db_session
):
    """A binding GitHub was never asked about is asked the first time anything
    decides about the bot, and the answer kept: "Working" only when GitHub
    said it is on an organization."""
    world = await _github_world(scenario, db_session)
    installation_id = await _bound(db_session, world, login="acme", checked=False)
    asked: list[str] = []

    async def github_says_organization(installation: str):
        asked.append(installation)
        return AppInstallation(installation, "acme", "Organization", "all", True)

    with patch(_FETCHER, new=github_says_organization):
        declared = await world.declare_bot()

    assert declared.status_code == status.HTTP_201_CREATED, declared.text
    assert declared.json()["status"] == "READY"
    assert installation_id in asked
    db_session.expire_all()
    row = await db_session.scalar(
        select(ConnectorInstallation).where(
            ConnectorInstallation.external_id == installation_id
        )
    )
    assert row.details["account"]["login"] == "acme"


async def test_a_fresh_installation_github_will_not_describe_is_not_ready(
    scenario, db_session
):
    """Before, an unchecked binding read READY while every call refused
    APP_NOT_INSTALLED. Unknown is now said as not installed yet."""
    world = await _github_world(scenario, db_session)
    await _bound(db_session, world, login="acme", checked=False)

    async def github_says_nothing(installation: str):
        return None

    with patch(_FETCHER, new=github_says_nothing):
        declared = await world.declare_bot()

    assert declared.status_code == status.HTTP_201_CREATED, declared.text
    assert declared.json()["status"] == "NEEDS_INSTALLATION"


# -- nothing that needs an account gets the bot --------------------------------


async def test_what_needs_an_account_refuses_the_bot_and_the_old_route_avoids_it(
    scenario, db_session
):
    """A surface, the sandbox's git, bundle publishing all ask the contract for
    the account; the deprecated installation route serves a person's own."""
    from app.core.authorization.factory import create_authorization_data_service
    from app.modules.connectors.contracts.pod_connectors import (
        AppConnectorUnsupportedError,
        resolve_pod_connector,
    )
    from app.modules.connectors.services.pod_connector_composition import (
        build_pod_connector_resolver,
    )

    world = await _github_world(scenario, db_session)
    await _bound(db_session, world, login=f"octo-{uuid4().hex[:6]}")
    assert (await world.declare_bot()).status_code == status.HTTP_201_CREATED
    db_session.add(
        Account(
            user_id=UUID(world.alice["id"]),
            organization_id=world.org_id,
            connector_id="github",
            auth_config_id=UUID(world.auth_config_id),
            credentials={"access_token": "gho_alice"},
            is_default=True,
        )
    )
    await db_session.commit()
    uow = SqlAlchemyUnitOfWork(db_session)
    ctx = await create_authorization_data_service(uow).build_user_context(
        user_id=UUID(world.alice["id"]), pod_id=UUID(world.pod_id)
    )

    with pytest.raises(AppConnectorUnsupportedError):
        await resolve_pod_connector(uow, ctx, pod_id=UUID(world.pod_id), slug="github")
    resolver = build_pod_connector_resolver(uow)
    auth_config = await resolver.auth_configs.get(UUID(world.auth_config_id))
    assert auth_config is not None
    served = await resolver.serve_installation(
        ctx, pod_id=UUID(world.pod_id), auth_config=auth_config, account_id=None
    )

    assert served.pod_connector.mode.value == "PER_MEMBER"
    assert served.account.credentials is not None


# --------------------------------------------------------------------------
# git as the App. A sandbox gets no installation-wide token: its git asks
# Lemma for the App's token on each repository it reaches
# (`POST .../git-credential`), and `gh` gets the App's token on the
# conversation's repository alone. GitHub's mint is stood in for, and reports
# what it was asked to narrow to.


class _Mint:
    def __init__(self) -> None:
        self.asked: list[tuple[str, tuple[str, ...], dict[str, str]]] = []

    async def __call__(self, installation_id, *, repositories, permissions, **_):
        from datetime import timedelta

        from app.modules.connectors.services.auth.github_app import InstallationToken

        self.asked.append((installation_id, tuple(repositories), dict(permissions)))
        return InstallationToken(
            token=f"ghs_{installation_id}_{'_'.join(repositories)}",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )

    async def grant(self, decided):
        """Mints what the rule decided, through the rule's own minting, with
        GitHub's half stood in."""
        from app.modules.connectors.contracts.git_credentials import (
            mint_app_git_credential,
        )

        return await mint_app_git_credential(decided, mint=self)


async def _sandbox_helper(world: GitHubWorld, user: dict, *, repo=None):
    """What the bridge would set up in ``user``'s sandbox in the world's pod,
    resolved for real; only GitHub's mint and the bot's name stood in."""
    from app.core.authorization.service import AuthorizationDataService
    from app.core.infrastructure.db.session import async_session_maker
    from app.core.infrastructure.db.uow_factory import SessionUnitOfWorkFactory
    from app.modules.agent.domain.context import ToolContext
    from app.modules.agent.infrastructure.tools.workspace_cli import (
        github_credential_bridge as bridge,
    )
    from app.modules.connectors.services.auth.github_app import BotIdentity

    mint = _Mint()

    async def identify():
        return BotIdentity(login="lemma-dev[bot]", user_id="4242")

    async def as_person(uow, ctx: ToolContext):
        return await AuthorizationDataService(uow.session).build_user_context(
            user_id=ctx.user_id, pod_id=ctx.pod_id
        )

    helper = await bridge._resolve_github_credential(
        ToolContext(
            user_id=UUID(user["id"]),
            pod_id=world.pod_id,
            conversation_id=uuid4(),
            workspace_repo=repo,
        ),
        uow_factory=SessionUnitOfWorkFactory(async_session_maker),
        delegated_context=as_person,
        mint_app_git=mint.grant,
        identify_app=identify,
    )
    return helper, mint.asked


async def test_a_members_sandbox_gets_a_helper_and_gh_a_token_on_its_repository_alone(
    scenario, db_session
):
    from app.modules.agent.domain.project_repo import ProjectRepo
    from app.modules.connectors.contracts.git_app_credentials import AppGitHelper

    world = await _github_world(scenario, db_session)
    login = f"octo-{uuid4().hex[:6]}"
    octo = await _bound(db_session, world, login=login)
    await _bound(db_session, world, login=f"acme-{uuid4().hex[:6]}")
    assert (await world.declare_bot()).status_code == status.HTTP_201_CREATED

    helper, asked = await _sandbox_helper(
        world, world.alice, repo=ProjectRepo(owner=login, repo="widgets")
    )

    assert isinstance(helper, AppGitHelper), helper
    assert asked == [
        (octo, ("widgets",), {"contents": "write", "pull_requests": "write"})
    ]
    assert helper.gh is not None
    assert helper.gh.access_token.get_secret_value() == f"ghs_{octo}_widgets"
    assert helper.login == "lemma-dev[bot]"


async def test_a_sandbox_naming_no_repository_mints_nothing_however_many_installations(
    scenario, db_session
):
    """Two installations and no repository used to be refused; with git
    asking per repository there is nothing to choose, and nothing minted."""
    from app.modules.connectors.contracts.git_app_credentials import AppGitHelper

    world = await _github_world(scenario, db_session)
    await _bound(db_session, world, login=f"octo-{uuid4().hex[:6]}")
    await _bound(db_session, world, login=f"acme-{uuid4().hex[:6]}")
    assert (await world.declare_bot()).status_code == status.HTTP_201_CREATED

    helper, asked = await _sandbox_helper(world, world.alice)

    assert isinstance(helper, AppGitHelper), helper
    assert asked == []
    assert helper.gh is None


async def test_someone_who_may_not_use_the_bot_gets_no_sandbox_helper(
    scenario, db_session
):
    world = await _github_world(scenario, db_session)
    await _bound(db_session, world, login=f"octo-{uuid4().hex[:6]}")
    assert (await world.declare_bot()).status_code == status.HTTP_201_CREATED

    refused, asked = await _sandbox_helper(world, world.viewer)

    assert asked == []
    assert refused.status_code == status.HTTP_403_FORBIDDEN, refused


async def _git_credential(world: GitHubWorld, user: dict, repository: str, **body):
    """The endpoint, for a request it refuses before asking GitHub."""
    return await world.scenario.async_client.post(
        f"/pods/{world.pod_id}/connectors/github/git-credential",
        headers=auth_headers(user),
        json={"repository": repository, **body},
    )


async def _issued(world: GitHubWorld, user: dict, repository: str, access: str):
    """What the endpoint hands back, decided as ``user`` against the real
    database and authorizer; GitHub's mint stood in."""
    from app.core.authorization.service import AuthorizationDataService
    from app.core.infrastructure.db.session import async_session_maker
    from app.core.infrastructure.db.uow_factory import SessionUnitOfWorkFactory
    from app.modules.connectors.services.app_git_credential import (
        issue_app_git_credential,
    )

    mint = _Mint()

    async def as_user(uow):
        return await AuthorizationDataService(uow.session).build_user_context(
            user_id=UUID(user["id"]), pod_id=UUID(world.pod_id)
        )

    credential = await issue_app_git_credential(
        SessionUnitOfWorkFactory(async_session_maker),
        context_for=as_user,
        pod_id=UUID(world.pod_id),
        slug="github",
        repository=repository,
        access=access,
        mint=mint.grant,
    )
    return credential, mint.asked


async def test_git_gets_the_apps_token_on_the_one_repository_it_asks_for(
    scenario, db_session
):
    world = await _github_world(scenario, db_session)
    login = f"octo-{uuid4().hex[:6]}"
    octo = await _bound(db_session, world, login=login)
    assert (await world.declare_bot()).status_code == status.HTTP_201_CREATED

    credential, asked = await _issued(world, world.alice, f"{login}/widgets", "write")

    assert credential.access_token.get_secret_value() == f"ghs_{octo}_widgets"
    assert asked == [
        (octo, ("widgets",), {"contents": "write", "pull_requests": "write"})
    ]


async def test_read_access_gets_a_token_that_only_reads(scenario, db_session):
    world = await _github_world(scenario, db_session)
    login = f"octo-{uuid4().hex[:6]}"
    octo = await _bound(db_session, world, login=login)
    assert (await world.declare_bot()).status_code == status.HTTP_201_CREATED

    _, asked = await _issued(world, world.alice, f"{login}/widgets", "read")

    assert asked == [(octo, ("widgets",), {"contents": "read"})]


async def test_someone_who_may_not_use_the_bot_gets_no_git_token(scenario, db_session):
    world = await _github_world(scenario, db_session)
    login = f"octo-{uuid4().hex[:6]}"
    await _bound(db_session, world, login=login)
    assert (await world.declare_bot()).status_code == status.HTTP_201_CREATED

    response = await _git_credential(
        world, world.viewer, f"{login}/widgets", access="write"
    )

    assert response.status_code == status.HTTP_403_FORBIDDEN, response.text


async def test_a_repository_on_an_installation_this_organization_does_not_hold_gets_nothing(
    scenario, db_session
):
    """Another organization's hold, or a hold that ended, is no installation
    here: the very next git operation is refused."""
    world = await _github_world(scenario, db_session)
    await _bound(db_session, world, login=f"octo-{uuid4().hex[:6]}")
    assert (await world.declare_bot()).status_code == status.HTTP_201_CREATED

    response = await _git_credential(
        world, world.alice, "someone-else/widgets", access="write"
    )

    assert response.json().get("code") == "APP_NOT_INSTALLED", response.text


async def test_a_persons_account_token_is_never_handed_out_here(scenario, db_session):
    world = await _github_world(scenario, db_session)
    assert (
        await world.scenario.owner_client.post(
            f"/pods/{world.pod_id}/connectors",
            json={
                "auth_config_id": world.auth_config_id,
                "mode": "PER_MEMBER",
                "slug": "github",
            },
        )
    ).status_code == status.HTTP_201_CREATED

    response = await _git_credential(world, world.alice, "octo/widgets")

    assert response.status_code == status.HTTP_409_CONFLICT, response.text
    assert response.json().get("code") == "GIT_CREDENTIAL_APP_ONLY"
