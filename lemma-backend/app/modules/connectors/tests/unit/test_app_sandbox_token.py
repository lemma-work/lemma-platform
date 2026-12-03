"""The App's token for a sandbox: which installation, how narrow, signed as whom.

An APP pod connector has no account, so a sandbox's `git`/`gh` on one signs in
as the App itself. The installation is the repository owner's, as for any APP
call; the token is minted for the sandbox alone and narrowed to code and pull
requests, and to the repository when one is named.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.modules.connectors.contracts.app_connectors import (
    PodConnectorApp,
    app_sandbox_token,
)
from app.modules.connectors.domain.app_identity import AppIdentityUnavailableError
from app.modules.connectors.domain.app_installation import AppInstallation
from app.modules.connectors.domain.pod_connector_errors import (
    AppInstallationAmbiguousError,
    AppNotInstalledError,
)
from app.modules.connectors.services.auth.github_app import (
    BotIdentity,
    GitHubAppUnavailable,
    InstallationToken,
)

LEMMA = AppInstallation("101", "lemma-platform", "Organization", "selected", True)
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


class _GitHub:
    def __init__(self, *, refuse: bool = False) -> None:
        self.minted: list[tuple[str, str | None]] = []
        self.identified: list[str] = []
        self._refuse = refuse

    async def mint(self, installation_id: str, *, repository: str | None):
        if self._refuse:
            raise GitHubAppUnavailable("GitHub refused with HTTP 422.")
        self.minted.append((installation_id, repository))
        return InstallationToken(token=f"ghs_{installation_id}", expires_at=_EXPIRES)

    async def identify(self, token: str) -> BotIdentity:
        self.identified.append(token)
        return BotIdentity(login="lemma-dev[bot]", user_id="4242")


async def _token(app, github, **kwargs):
    return await app_sandbox_token(
        app, mint=github.mint, identify=github.identify, **kwargs
    )


async def test_the_owner_of_the_repository_picks_the_installation_and_names_the_one_repository():
    github = _GitHub()

    token = await _token(_app(LEMMA, ACME), github, owner="Acme", repository="web")

    assert github.minted == [("202", "web")]
    assert token.token.get_secret_value() == "ghs_202"
    assert "ghs_202" not in repr(token)
    assert token.installation_id == "202"
    assert token.expires_at == _EXPIRES
    assert (token.login, token.user_id) == ("lemma-dev[bot]", "4242")
    assert github.identified == ["ghs_202"]


async def test_with_one_installation_and_no_repository_it_is_the_installation():
    github = _GitHub()

    await _token(_app(LEMMA), github, owner=None, repository=None)

    assert github.minted == [("101", None)]


async def test_several_installations_and_no_repository_mints_nothing():
    github = _GitHub()

    with pytest.raises(AppInstallationAmbiguousError):
        await _token(_app(LEMMA, ACME), github, owner=None, repository=None)

    assert github.minted == []


async def test_a_personal_installation_is_never_put_in_a_sandbox():
    """As for every APP call: one person's own GitHub is not the Lemma's."""
    github = _GitHub()

    with pytest.raises(AppNotInstalledError):
        await _token(_app(PERSONAL), github, owner="ada-lovelace", repository="notes")

    assert github.minted == []


async def test_a_refused_mint_is_the_apps_typed_refusal():
    with pytest.raises(AppIdentityUnavailableError) as refused:
        await _token(_app(LEMMA), _GitHub(refuse=True), owner=None, repository=None)

    assert refused.value.reason == "token_refused"
