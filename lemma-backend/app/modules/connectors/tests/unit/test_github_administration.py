"""Why GitHub did, or did not, prove a claimant controls an installation.

"No" used to be one answer, and a claimant who was an admin of an
organization whose installation had not granted `members: read` was told
they were not one. Each reason is pinned here at the HTTP boundary, and the
claim's refusal for each.
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from app.modules.connectors.domain.github_administration import (
    Administration,
    AdministrationCheck,
)
from app.modules.connectors.domain.github_installation_errors import (
    GithubInstallationMissingPermissionError,
    GithubInstallationNotAdministeredError,
    not_administered_error,
)
from app.modules.connectors.services.auth import github_bindings
from app.modules.connectors.services.auth.github_installation import (
    administers,
    administration,
)

pytestmark = pytest.mark.unit

ORG = {"login": "acme", "type": "Organization", "id": 9}
ME = {"login": "ada", "type": "User", "id": 7}


@pytest.fixture
def github(monkeypatch):
    """GitHub, answering `/user/installations`, `/user` and the membership."""

    def install(
        listed,
        *,
        membership: tuple[int, object] = (404, {}),
        me: tuple[int, object] = (200, {"id": 7}),
        fail: bool = False,
    ):
        seen: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            if fail:
                raise httpx.ConnectError("down", request=request)
            path = request.url.path
            seen.append(path)
            if path == "/user/installations":
                return httpx.Response(200, json={"installations": listed})
            if path == "/user":
                return httpx.Response(me[0], json=me[1])
            if path.startswith("/user/memberships/orgs/"):
                return httpx.Response(membership[0], json=membership[1])
            return httpx.Response(404)

        async def handle(self, request: httpx.Request) -> httpx.Response:
            response = handler(request)
            response.request = request
            return response

        # At the transport, in front of the code under test: every client it
        # builds without a transport of its own ends here.
        monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)
        return seen

    return install


def _item(account, permissions=None):
    item = {"id": 42, "account": account}
    if permissions is not None:
        item["permissions"] = permissions
    return item


async def test_an_active_org_admin_administers(github):
    github(
        [_item(ORG, {"members": "read"})],
        membership=(200, {"role": "admin", "state": "active"}),
    )

    check = await administration("gho_t", "42")

    assert check == AdministrationCheck(Administration.ADMINISTERED, owner="acme")
    assert await administers("gho_t", "42") is True


async def test_the_users_own_installation_is_administered(github):
    github([_item(ME)])

    assert (await administration("gho_t", "42")).reason is Administration.ADMINISTERED


async def test_another_users_installation_is_not_administered(github):
    github([_item(ME)], me=(200, {"id": 8}))

    assert (await administration("gho_t", "42")).reason is Administration.NOT_ADMIN


async def test_an_installation_the_token_cannot_see_is_not_visible(github):
    github([])

    check = await administration("gho_t", "42")

    assert check.reason is Administration.NOT_VISIBLE
    assert await administers("gho_t", "42") is False


@pytest.mark.parametrize(
    "membership",
    [
        (200, {"role": "member", "state": "active"}),
        (200, {"role": "admin", "state": "pending"}),
        (404, {"message": "Not Found"}),
    ],
)
async def test_a_plain_member_or_a_stranger_is_not_an_admin(github, membership):
    github([_item(ORG)], membership=membership)

    check = await administration("gho_t", "42")

    assert check == AdministrationCheck(Administration.NOT_ADMIN, owner="acme")


async def test_a_listing_without_members_names_the_permission_up_front(github):
    seen = github(
        [_item(ORG, {"contents": "write", "metadata": "read"})],
        membership=(200, {"role": "admin", "state": "active"}),
    )

    check = await administration("gho_t", "42")

    assert check == AdministrationCheck(
        Administration.MISSING_MEMBERS_PERMISSION, owner="acme"
    )
    assert not [path for path in seen if "memberships" in path], (
        "a check that can only fail is not asked"
    )


async def test_the_integration_403_is_the_missing_permission(github):
    github(
        [_item(ORG)],
        membership=(403, {"message": "Resource not accessible by integration"}),
    )

    check = await administration("gho_t", "42")

    assert check.reason is Administration.MISSING_MEMBERS_PERMISSION


async def test_any_other_403_is_unverifiable(github):
    github(
        [_item(ORG)],
        membership=(403, {"message": "Resource protected by SAML enforcement"}),
    )

    assert (await administration("gho_t", "42")).reason is Administration.UNVERIFIABLE


async def test_a_failed_call_is_unverifiable_not_a_yes(github):
    github([_item(ORG)], fail=True)

    check = await administration("gho_t", "42")

    assert check.reason is Administration.UNVERIFIABLE
    assert check.administered is False


def test_the_missing_permission_refusal_names_the_permission_and_the_fix():
    refused = not_administered_error(
        AdministrationCheck(Administration.MISSING_MEMBERS_PERMISSION, owner="acme")
    )

    assert isinstance(refused, GithubInstallationMissingPermissionError)
    # Still a not-administered refusal, so callers leaving unproven
    # installations alone treat it the same.
    assert isinstance(refused, GithubInstallationNotAdministeredError)
    assert refused.code == "GITHUB_INSTALLATION_MISSING_PERMISSION"
    assert refused.details == {
        "permission": "members",
        "level": "read",
        "owner": "acme",
    }
    assert "Review request" in refused.message
    assert "acme" in refused.message


def test_not_an_admin_says_so_and_names_the_organization():
    refused = not_administered_error(
        AdministrationCheck(Administration.NOT_ADMIN, owner="acme")
    )

    assert type(refused) is GithubInstallationNotAdministeredError
    assert refused.code == "GITHUB_INSTALLATION_NOT_ADMINISTERED"
    assert "not an admin of 'acme'" in refused.message
    assert refused.details == {"reason": "NOT_ADMIN", "owner": "acme"}


def test_no_reason_keeps_the_general_refusal():
    refused = not_administered_error(None)

    assert type(refused) is GithubInstallationNotAdministeredError
    assert refused.details is None


class _NobodyHoldsIt:
    """A session whose binding read finds no row."""

    async def execute(self, _statement):
        return SimpleNamespace(first=lambda: None)

    async def scalar(self, _statement):
        return None


async def test_a_claim_without_proof_refuses_with_githubs_reason():
    account = SimpleNamespace(
        connector_id="github", organization_id=uuid4(), user_id=uuid4()
    )

    with pytest.raises(GithubInstallationMissingPermissionError):
        await github_bindings.claim_for_account(
            _NobodyHoldsIt(),  # type: ignore[arg-type]
            account,  # type: ignore[arg-type]
            "42",
            administered=False,
            refusal=AdministrationCheck(
                Administration.MISSING_MEMBERS_PERMISSION, owner="acme"
            ),
        )
