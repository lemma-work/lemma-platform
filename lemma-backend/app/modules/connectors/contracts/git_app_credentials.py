"""The App's half of the git credential rule: a sandbox signing in as the App.

A pod whose `github` runs as the organization's GitHub App (APP mode) has no
account to lend. Its sandbox gets no token up front. The bridge writes a git
credential helper into the session instead (``AppGitHelper``), and each time
git reaches a repository on GitHub the helper asks Lemma -- with the session's
own ``LEMMA_TOKEN`` -- for the App's token on that one repository
(``POST /pods/{pod_id}/connectors/{slug}/git-credential``,
``services/app_git_credential``). So:

- a token never reaches more than the repository git is touching, whether or
  not the conversation names one;
- the rule is asked on every fetch and push: an organization whose hold on the
  installation ended (released, lapsed, revoked) gets nothing from the next
  one on, rather than at the end of an hour;
- writing needs ``connector.use``, the gate on every operation as the App;
  commits are signed as ``{slug}[bot]``.

`gh` reads no git helper. When the conversation works in a repository, `gh`
gets the App's write token on that repository alone (``gh``), rewritten by the
bridge before its hour is up. Otherwise it gets none, and pull requests and
comments go through the connector's operations.

``git_credentials`` decides which half applies; this page is the App's. Kept
apart so neither outgrows a page.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.core.domain.errors import DomainError
from app.core.infrastructure.db.transaction_locks import connection_released
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.connectors.contracts.app_connectors import (
    PodConnectorApp,
    pick_app_installation,
)
from app.modules.connectors.contracts.git_credentials import (
    AppGitGrant,
    GitCredential,
    GitCredentialRefusal,
    mint_app_git_credential,
    refusal_of,
)


class NamedRepository(Protocol):
    """The repository a conversation works in, as far as this rule needs it."""

    @property
    def owner(self) -> str: ...

    @property
    def repo(self) -> str: ...


@dataclass(frozen=True, slots=True)
class AppGitHelper:
    """What a session needs to sign git in as the App: where to ask for a
    token, how to sign commits, and `gh`'s token when there is a repository."""

    pod_id: UUID
    slug: str
    #: ``{slug}[bot]``; None when the deployment's App could not be named.
    login: str | None
    #: GitHub's numeric id for the bot, for the noreply commit address.
    user_id: str | None
    #: The App's write token on the conversation's repository, for `gh`.
    gh: GitCredential | None = None

    @property
    def expires_at(self):
        return self.gh.expires_at if self.gh is not None else None


#: Mints ``AppGitGrant`` (``mint_app_git_credential``).
MintAppGit = Callable[[AppGitGrant], Awaitable[GitCredential | GitCredentialRefusal]]


async def _identity():
    from app.modules.connectors.services.auth.github_app import app_bot_identity

    return await app_bot_identity()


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
    *,
    mint: MintAppGit | None = None,
    identify: Callable[[], Awaitable[object]] | None = None,
) -> AppGitHelper | GitCredentialRefusal:
    """The helper a session's git signs in with as the App, or why not.

    The caller resolved the connector for the person acting, which is where
    ``connector.use`` was asked.
    """
    grant = None
    if repository is not None:
        try:
            grant = AppGitGrant(
                slug=app.slug,
                installation_id=pick_app_installation(app, owner=repository.owner),
                repositories=(repository.repo,),
                access="write",
            )
        except DomainError as refused:
            return refusal_of(refused)
    # Calls to GitHub and no query: the connection goes back first.
    async with connection_released(uow.session):
        identity = await (identify or _identity)()
        gh = await (mint or mint_app_git_credential)(grant) if grant else None
    if isinstance(gh, GitCredentialRefusal):
        return gh
    return AppGitHelper(
        pod_id=app.pod_id,
        slug=app.slug,
        login=getattr(identity, "login", None),
        user_id=getattr(identity, "user_id", None),
        gh=gh,
    )


__all__ = [
    "AppGitHelper",
    "MintAppGit",
    "NamedRepository",
    "app_credential",
    "app_needs_a_person",
]
