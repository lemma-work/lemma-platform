"""Which GitHub credential a process on a machine gets, and when it gets none.

The decision alone: the database and the authorizer are answered by the test
through ``GitSourceLookups``, handed in rather than patched. What it pins:

- an APP connector gives an App grant narrowed to the named repositories, and
  only with them, of one owner;
- reading an APP connector asks ``connector.read``; writing asks
  ``connector.use``;
- an account's token cannot be narrowed, so it goes through the account rule
  (``connector.use``) whatever was asked;
- refusals come back as data carrying the connector's own code and status.
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from app.core.domain.errors import DomainError
from app.modules.connectors.contracts.app_connectors import PodConnectorApp
from app.modules.connectors.contracts.git_credentials import (
    AppGitGrant,
    GitCredential,
    GitCredentialRefusal,
    GitSourceLookups,
    git_credential_source,
    mint_app_git_credential,
)
from app.modules.connectors.domain.app_installation import (
    ORGANIZATION,
    AppInstallation,
)
from app.modules.connectors.domain.pod_connector import PodConnectorMode
from app.modules.connectors.services.auth.github_app import (
    GitHubAppUnavailable,
    InstallationToken,
)

pytestmark = pytest.mark.asyncio

POD = uuid4()
PERSON = uuid4()
CTX = SimpleNamespace(actor=None, delegating_user_id=PERSON, user_id=PERSON)


def _app(connector_id: str = "github") -> PodConnectorApp:
    return PodConnectorApp(
        pod_id=POD,
        slug="github",
        auth_config_id=uuid4(),
        connector_id=connector_id,
        organization_id=uuid4(),
        installations=(
            AppInstallation(
                installation_id="111",
                account_login="acme",
                account_type=ORGANIZATION,
                checked=True,
            ),
            AppInstallation(
                installation_id="222",
                account_login="globex",
                account_type=ORGANIZATION,
                checked=True,
            ),
        ),
    )


class _Lookups:
    """The pod as the test declares it, and which checks were asked."""

    def __init__(
        self,
        mode: PodConnectorMode | None,
        *,
        refuse_read: bool = False,
        account: GitCredential | GitCredentialRefusal | None = None,
    ) -> None:
        self.mode = mode
        self.refuse_read = refuse_read
        self.account = account
        self.asked: list[str] = []

    async def declared_mode(self, uow, pod_id: UUID, slug: str):
        return self.mode

    async def app_for_read(self, uow, ctx, pod_id: UUID, slug: str):
        self.asked.append("connector.read")
        if self.refuse_read:
            raise DomainError(
                "Not allowed", code="AUTHORIZATION_DENIED", status_code=403
            )
        return _app()

    async def app_for_use(self, uow, ctx, pod_id: UUID, slug: str):
        self.asked.append("connector.use")
        return _app()

    async def credential_as(self, uow, ctx, **kwargs):
        self.asked.append("account")
        return self.account

    def bundle(self) -> GitSourceLookups:
        return GitSourceLookups(
            declared_mode=self.declared_mode,
            app_for_read=self.app_for_read,
            app_for_use=self.app_for_use,
            credential_as=self.credential_as,
        )


async def _source(lookups: _Lookups, *, access="read", repositories=()):
    return await git_credential_source(
        None,  # type: ignore[arg-type]
        CTX,  # type: ignore[arg-type]
        pod_id=POD,
        slug="github",
        access=access,
        repositories=tuple(repositories),
        lookups=lookups.bundle(),
    )


async def test_reading_an_app_connector_asks_connector_read_and_narrows_the_grant():
    lookups = _Lookups(PodConnectorMode.APP)

    grant = await _source(lookups, repositories=["globex/api", "Globex/web"])

    assert grant == AppGitGrant(
        slug="github",
        installation_id="222",
        repositories=("api", "web"),
        access="read",
    )
    assert lookups.asked == ["connector.read"]


async def test_writing_through_an_app_connector_asks_connector_use():
    lookups = _Lookups(PodConnectorMode.APP)

    grant = await _source(lookups, access="write", repositories=["acme/site"])

    assert isinstance(grant, AppGitGrant)
    assert grant.installation_id == "111" and grant.access == "write"
    assert lookups.asked == ["connector.use"]


async def test_a_refused_read_comes_back_as_the_authorizers_refusal():
    lookups = _Lookups(PodConnectorMode.APP, refuse_read=True)

    refused = await _source(lookups, repositories=["acme/site"])

    assert isinstance(refused, GitCredentialRefusal)
    assert (refused.code, refused.status_code) == ("AUTHORIZATION_DENIED", 403)


@pytest.mark.parametrize(
    ("repositories", "code"),
    [
        ((), "GIT_CREDENTIALS_REPOSITORIES_REQUIRED"),
        (("acme/site", "globex/api"), "GIT_CREDENTIALS_ONE_OWNER"),
        (("acme",), "GIT_CREDENTIALS_REPOSITORY_INVALID"),
        (("acme/../etc",), "GIT_CREDENTIALS_REPOSITORY_INVALID"),
        (("acme/..",), "GIT_CREDENTIALS_REPOSITORY_INVALID"),
    ],
)
async def test_an_app_token_needs_repositories_of_one_owner(repositories, code):
    lookups = _Lookups(PodConnectorMode.APP)

    refused = await _source(lookups, repositories=repositories)

    assert isinstance(refused, GitCredentialRefusal)
    assert (refused.code, refused.status_code) == (code, 422)
    assert lookups.asked == [], "nothing is resolved for a request that cannot run"


async def test_an_owner_the_app_is_not_installed_on_is_refused():
    lookups = _Lookups(PodConnectorMode.APP)

    refused = await _source(lookups, repositories=["initech/api"])

    assert isinstance(refused, GitCredentialRefusal)
    assert refused.code == "APP_NOT_INSTALLED"


@pytest.mark.parametrize("access", ["read", "write"])
async def test_an_account_connector_goes_through_the_account_rule_either_way(access):
    token = GitCredential(access_token="gho_x", login="ada", email=None)
    lookups = _Lookups(PodConnectorMode.PER_MEMBER, account=token)

    found = await _source(lookups, access=access)

    assert found is token
    assert lookups.asked == ["account"]


async def test_an_account_on_another_connector_is_not_handed_to_git():
    lookups = _Lookups(
        PodConnectorMode.SHARED,
        account=GitCredential(
            access_token="xoxb", login=None, email=None, connector_id="slack"
        ),
    )

    refused = await _source(lookups)

    assert isinstance(refused, GitCredentialRefusal)
    assert refused.code == "GIT_CREDENTIALS_NOT_GITHUB"


async def test_an_undeclared_connector_is_the_connectors_own_not_found():
    refused = await _source(_Lookups(None))

    assert isinstance(refused, GitCredentialRefusal)
    assert refused.code == "POD_CONNECTOR_NOT_FOUND"


@pytest.mark.parametrize(
    ("access", "permissions"),
    [
        ("read", {"contents": "read"}),
        # Pushing a branch is half of writing; `gh pr create` is the other.
        ("write", {"contents": "write", "pull_requests": "write"}),
    ],
)
async def test_the_grant_is_minted_for_contents_at_its_access(access, permissions):
    from datetime import UTC, datetime

    from pydantic import SecretStr

    asked: dict[str, object] = {}

    async def mint(installation_id, *, repositories, permissions):
        asked.update(
            installation=installation_id,
            repositories=repositories,
            permissions=permissions,
        )
        return InstallationToken(
            token=SecretStr("ghs_narrow"), expires_at=datetime.now(UTC)
        )

    credential = await mint_app_git_credential(
        AppGitGrant(
            slug="github",
            installation_id="111",
            repositories=("site",),
            access=access,
        ),
        mint=mint,
    )

    assert isinstance(credential, GitCredential)
    assert credential.access_token.get_secret_value() == "ghs_narrow"
    assert credential.login is None
    assert asked == {
        "installation": "111",
        "repositories": ("site",),
        "permissions": permissions,
    }


async def test_github_refusing_the_mint_is_a_refusal_not_an_error():
    async def mint(installation_id, **_):
        raise GitHubAppUnavailable(
            "GitHub refused an installation token with HTTP 422."
        )

    refused = await mint_app_git_credential(
        AppGitGrant(
            slug="github", installation_id="1", repositories=("x",), access="write"
        ),
        mint=mint,
    )

    assert isinstance(refused, GitCredentialRefusal)
    assert refused.code == "GITHUB_APP_UNAVAILABLE"
