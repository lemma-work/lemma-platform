"""A sandbox signing git in as the App: one repository at a time, never wider.

An APP pod connector has no account. The session gets no installation-wide
token: it gets a credential helper that asks Lemma for the App's token on the
one repository git reaches, and the bot's commit identity. `gh` reads no git
helper, so it gets the App's token on the conversation's repository when there
is one -- and nothing when there is none, rather than a token on every
repository of the installation.
"""

from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.modules.connectors.contracts.app_connectors import PodConnectorApp
from app.modules.connectors.contracts.git_app_credentials import (
    AppGitHelper,
    app_credential,
)
from app.modules.connectors.contracts.git_credentials import (
    AppGitGrant,
    GitCredential,
    GitCredentialRefusal,
    app_git_helper_script,
    app_gitconfig,
)
from app.modules.connectors.domain.app_installation import AppInstallation
from app.modules.connectors.services.auth.github_app import BotIdentity

ACME = AppInstallation("202", "acme", "Organization", "all", True)
PERSONAL = AppInstallation("303", "ada-lovelace", "User", "all", True)
_EXPIRES = datetime.now(timezone.utc) + timedelta(hours=1)


def _app(*installations: AppInstallation) -> PodConnectorApp:
    return PodConnectorApp(
        pod_id=uuid4(),
        slug="github",
        auth_config_id=uuid4(),
        connector_id="github",
        organization_id=uuid4(),
        installations=installations,
    )


class _Repo:
    def __init__(self, owner: str, repo: str) -> None:
        self.owner, self.repo = owner, repo


class _GitHub:
    def __init__(self) -> None:
        self.grants: list[AppGitGrant] = []

    async def mint(self, grant: AppGitGrant):
        self.grants.append(grant)
        return GitCredential(
            access_token="ghs_one_repo",
            login=None,
            email=None,
            expires_at=_EXPIRES,
            installation_id=grant.installation_id,
            connector_id="github",
        )

    async def identify(self):
        return BotIdentity(login="lemma-dev[bot]", user_id="4242")


class _UowWithoutConnection:
    """``connection_released`` needs a session; this one holds nothing."""

    session = SimpleNamespace(in_transaction=lambda: False)


async def _helper(app, repository, github):
    return await app_credential(
        _UowWithoutConnection(),
        app,
        repository,
        mint=github.mint,
        identify=github.identify,
    )


@pytest.mark.asyncio
async def test_with_no_repository_nothing_is_minted_and_git_asks_per_repository():
    github, app = _GitHub(), _app(ACME)

    helper = await _helper(app, None, github)

    assert isinstance(helper, AppGitHelper)
    assert github.grants == [], "no token on every repository of the installation"
    assert helper.gh is None
    assert (helper.pod_id, helper.slug) == (app.pod_id, "github")
    assert (helper.login, helper.user_id) == ("lemma-dev[bot]", "4242")


@pytest.mark.asyncio
async def test_gh_gets_a_write_token_on_the_conversations_repository_alone():
    github = _GitHub()

    helper = await _helper(_app(ACME), _Repo("acme", "web"), github)

    assert isinstance(helper, AppGitHelper)
    [grant] = github.grants
    assert (grant.installation_id, grant.repositories, grant.access) == (
        "202",
        ("web",),
        "write",
    )
    assert helper.gh is not None
    assert helper.expires_at == _EXPIRES


@pytest.mark.asyncio
async def test_a_repository_whose_owner_has_no_installation_here_is_refused():
    github = _GitHub()

    refused = await _helper(_app(ACME), _Repo("elsewhere", "web"), github)

    assert isinstance(refused, GitCredentialRefusal)
    assert refused.code == "APP_NOT_INSTALLED"
    assert github.grants == []


@pytest.mark.asyncio
async def test_a_personal_installation_is_never_used():
    github = _GitHub()

    refused = await _helper(_app(PERSONAL), _Repo("ada-lovelace", "notes"), github)

    assert isinstance(refused, GitCredentialRefusal)
    assert github.grants == []


def test_the_helper_holds_no_token_and_asks_for_the_repository_git_names():
    helper = AppGitHelper(
        pod_id=uuid4(), slug='git"hub', login="lemma-dev[bot]", user_id="4242"
    )

    script = app_git_helper_script(helper)
    config = app_gitconfig(helper, "/tmp/s/helper.py")

    ast.parse(script)
    assert "ghs_" not in script and "ghs_" not in config
    assert "/git-credential" in script and "LEMMA_TOKEN" in script
    assert '"git\\"hub"' in script, "embedded values are quoted"
    assert "useHttpPath = true" in config
    assert '\thelper = ""\n' in config, "an earlier helper is cleared"
    assert "!python3 -I /tmp/s/helper.py" in config
    assert "4242+lemma-dev[bot]@users.noreply.github.com" in config
