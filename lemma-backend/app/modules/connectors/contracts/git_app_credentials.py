"""The App's half of the git credential rule: a sandbox signing in as the App.

A pod whose `github` runs as the organization's GitHub App (APP mode) has no
account to lend. Its sandbox signs in as the App, with a token minted for the
sandbox alone (``app_sandbox_token``): on the installation of the
conversation's repository owner, narrowed to that repository when there is
one, and to what a process on a machine gets to write. Whoever may use the
connector gets it -- ``connector.use``, the gate on every operation as the
App -- and commits are signed as ``{slug}[bot]``.

``git_credentials`` decides which half applies; this page is the App's. Kept
apart so neither outgrows a page.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Protocol

from app.core.domain.errors import DomainError
from app.core.infrastructure.db.transaction_locks import connection_released
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.connectors.contracts.app_connectors import (
    AppInstallationAmbiguousError,
    AppSandboxToken,
    PodConnectorApp,
    app_sandbox_token,
)
from app.modules.connectors.contracts.git_credentials import (
    GitCredential,
    GitCredentialRefusal,
    refusal_of,
)


class NamedRepository(Protocol):
    """The repository a conversation works in, as far as this rule needs it."""

    @property
    def owner(self) -> str: ...

    @property
    def repo(self) -> str: ...


#: Mints the App's sandbox token for an APP connector (``app_sandbox_token``).
MintAppToken = Callable[..., Awaitable[AppSandboxToken]]


def app_needs_a_person(slug: str) -> GitCredentialRefusal:
    return GitCredentialRefusal(
        code="APP_CONNECTOR_UNSUPPORTED",
        message=(
            f"this pod's '{slug}' connector runs as the organization's GitHub "
            "App, and this asks GitHub as a person. To work in a repository, "
            "open the conversation without one and clone it there, or ask a "
            f"pod editor for a per-member '{slug}' connector."
        ),
    )


async def app_credential(
    uow: SqlAlchemyUnitOfWork,
    app: PodConnectorApp,
    repository: NamedRepository | None,
    mint: MintAppToken | None,
) -> GitCredential | GitCredentialRefusal:
    """The App's sandbox token for an APP connector, or why there is none."""
    try:
        # Calls to GitHub and no query: the connection goes back first.
        async with connection_released(uow.session):
            minted = await (mint or app_sandbox_token)(
                app,
                owner=repository.owner if repository else None,
                repository=repository.repo if repository else None,
            )
    except AppInstallationAmbiguousError as refused:
        details = refused.details if isinstance(refused.details, dict) else {}
        logins = ", ".join(details.get("logins") or [])
        return GitCredentialRefusal(
            code=str(refused.code),
            message=(
                f"this pod's '{app.slug}' connector runs as the organization's "
                f"GitHub App, which is installed on {logins}, and this "
                "workspace names no repository to tell which one git should "
                "sign in to. Use the GitHub connector operations, naming the "
                "repository."
            ),
            status_code=refused.status_code,
        )
    except DomainError as refused:
        return refusal_of(refused)
    return GitCredential(
        access_token=minted.token,
        login=minted.login,
        email=None,
        user_id=minted.user_id,
        expires_at=minted.expires_at,
        installation_id=minted.installation_id,
        connector_id="github",
        acts_as_app=True,
    )


__all__ = [
    "MintAppToken",
    "NamedRepository",
    "app_credential",
    "app_needs_a_person",
]
