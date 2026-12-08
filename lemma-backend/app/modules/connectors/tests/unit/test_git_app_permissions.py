"""Further permissions on a machine's App git token: asked, kept, minted.

Only the allowlist, `write` only on a token that writes, and never past what
the installation granted -- refused naming the permission an owner has to
accept rather than as GitHub's anonymous 422.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import SecretStr

from app.core.domain.errors import DomainError
from app.modules.connectors.contracts.git_app_permissions import (
    first_ungranted,
    grantable_permissions,
    merged_permissions,
    refuse_ungrantable,
)
from app.modules.connectors.contracts.git_credentials import (
    AppGitGrant,
    GitCredential,
    GitCredentialRefusal,
    mint_app_git_credential,
)
from app.modules.connectors.domain.app_installation import (
    ORGANIZATION,
    AppInstallation,
)
from app.modules.connectors.services.auth.github_app import InstallationToken
from app.modules.connectors.services.auth.github_app_installations import (
    _from_payload,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "name", ["workflows", "secrets", "members", "administration", "actions_variables"]
)
def test_a_permission_outside_the_allowlist_is_refused(name):
    with pytest.raises(DomainError) as refused:
        refuse_ungrantable({name: "read"}, access="write")

    assert refused.value.code == "GIT_CREDENTIALS_PERMISSION_NOT_ALLOWED"
    assert refused.value.details == {"permission": name}


def test_write_needs_a_token_that_writes():
    with pytest.raises(DomainError) as refused:
        refuse_ungrantable({"issues": "write"}, access="read")

    assert refused.value.code == "GIT_CREDENTIALS_PERMISSION_NEEDS_WRITE"
    assert refuse_ungrantable({"issues": "read"}, access="read") == {"issues": "read"}


def test_what_is_read_back_is_kept_to_the_allowlist():
    stored = {"issues": "write", "workflows": "write", "checks": "admin"}

    assert grantable_permissions(stored, access="write") == {"issues": "write"}
    assert grantable_permissions(stored, access="read") == {}


def test_the_higher_level_wins_when_merged():
    base = {"contents": "write", "pull_requests": "write"}

    merged = merged_permissions(base, {"pull_requests": "read", "checks": "write"})

    assert merged == {"contents": "write", "pull_requests": "write", "checks": "write"}


def test_an_unknown_grant_decides_nothing():
    assert first_ungranted({"checks": "write"}, None) is None
    assert first_ungranted({"checks": "write"}, {"checks": "read"}) == (
        "checks",
        "write",
    )
    assert first_ungranted({"checks": "read"}, {"checks": "write"}) is None


def test_the_installation_payload_keeps_its_permissions():
    found = _from_payload(
        "7",
        {
            "account": {"login": "acme", "type": "Organization"},
            "permissions": {"checks": "write", "contents": "write"},
        },
    )

    assert found.permissions == {"checks": "write", "contents": "write"}


def _grant(**permissions) -> AppGitGrant:
    return AppGitGrant(
        slug="github",
        installation_id="111",
        repositories=("site",),
        access="write",
        permissions=permissions,
    )


def _installation(**granted) -> AppInstallation:
    return AppInstallation(
        "111", "acme", ORGANIZATION, "all", True, permissions=granted
    )


async def test_a_granted_permission_is_minted_alongside_contents():
    asked: dict[str, object] = {}

    async def mint(installation_id, *, repositories, permissions):
        asked["permissions"] = permissions
        return InstallationToken(token=SecretStr("ghs_x"), expires_at=datetime.now(UTC))

    async def lookup(_installation_id):
        return _installation(contents="write", pull_requests="write", issues="write")

    credential = await mint_app_git_credential(
        _grant(issues="write"), mint=mint, installation=lookup
    )

    assert isinstance(credential, GitCredential)
    assert asked["permissions"] == {
        "contents": "write",
        "pull_requests": "write",
        "issues": "write",
    }


async def test_a_permission_the_installation_lacks_is_refused_by_name():
    async def mint(*_args, **_kwargs):
        raise AssertionError("nothing is minted for a refused permission")

    async def lookup(_installation_id):
        return _installation(contents="write", checks="read")

    refused = await mint_app_git_credential(
        _grant(checks="write"), mint=mint, installation=lookup
    )

    assert isinstance(refused, GitCredentialRefusal)
    assert refused.code == "GIT_CREDENTIALS_PERMISSION_NOT_GRANTED"
    assert refused.status_code == 409
    assert "'checks: write'" in refused.message
    assert "'acme'" in refused.message


async def test_no_extra_permission_asks_github_nothing_more():
    async def mint(*_args, **_kwargs):
        return InstallationToken(token=SecretStr("ghs_x"), expires_at=datetime.now(UTC))

    async def lookup(_installation_id):
        raise AssertionError("not asked")

    credential = await mint_app_git_credential(_grant(), mint=mint, installation=lookup)

    assert isinstance(credential, GitCredential)


async def test_the_source_carries_asked_permissions_into_the_grant():
    from app.modules.connectors.contracts.app_connectors import PodConnectorApp
    from app.modules.connectors.contracts.git_credentials import (
        GitSourceLookups,
        git_credential_source,
    )
    from app.modules.connectors.domain.pod_connector import PodConnectorMode

    pod = uuid4()

    async def declared_mode(*_):
        return PodConnectorMode.APP

    async def app(*_):
        return PodConnectorApp(
            pod_id=pod,
            slug="github",
            auth_config_id=uuid4(),
            connector_id="github",
            organization_id=uuid4(),
            installations=(_installation(),),
        )

    async def source(permissions):
        return await git_credential_source(
            None,  # type: ignore[arg-type]
            SimpleNamespace(actor=None, delegating_user_id=None, user_id=uuid4()),  # type: ignore[arg-type]
            pod_id=pod,
            slug="github",
            access="read",
            repositories=("acme/site",),
            permissions=permissions,
            lookups=GitSourceLookups(
                declared_mode=declared_mode, app_for_read=app, app_for_use=app
            ),
        )

    grant = await source({"statuses": "read"})
    assert isinstance(grant, AppGitGrant)
    assert dict(grant.permissions) == {"statuses": "read"}

    refused = await source({"workflows": "read"})
    assert isinstance(refused, GitCredentialRefusal)
    assert refused.code == "GIT_CREDENTIALS_PERMISSION_NOT_ALLOWED"
