"""An App installation token for one repository, asked for by whoever needs it.

A sandbox's ``git`` signs in as the organization's GitHub App through a
credential helper the agent bridge writes into the session
(``github_credential_bridge``). git hands the helper the repository it is about
to fetch from or push to, and the helper asks this, with the session's own
``LEMMA_TOKEN``, for a token on that repository alone.

The rule is the one a process on a machine already gets
(``contracts/git_credentials.git_credential_source``):

- only a connector that acts as the App. A person's account token reaches
  every repository the account does and is lent to a sandbox only through the
  bridge, under its owner's "allow use inside sandboxes"; this never hands one
  out (``GIT_CREDENTIAL_APP_ONLY``);
- one ``owner/repo``, on the installation of its owner that this organization
  holds. Asked on every git operation, so an organization whose hold ended --
  released, lapsed, revoked by the installation's GitHub admin -- gets nothing
  from the next one on;
- ``read`` needs ``connector.read`` and reads code; ``write`` needs
  ``connector.use`` -- the gate on every operation as the App, which can
  already write code and pull requests through the API -- and can push and
  open pull requests. No ``workflows``, ``administration`` or ``secrets``;
- an hour at most, never cached.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from uuid import UUID

from app.core.authorization.context import Context
from app.core.authorization.current import reset_current_context, set_current_context
from app.core.domain.errors import DomainError
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.log.log import get_logger
from app.modules.connectors.contracts.git_credentials import (
    AppGitGrant,
    GitAccess,
    GitCredential,
    GitCredentialRefusal,
    GitSourceLookups,
    git_credential_source,
    mint_app_git_credential,
)

logger = get_logger(__name__)

UowFactory = Callable[[], AbstractAsyncContextManager[SqlAlchemyUnitOfWork]]
ContextFor = Callable[[SqlAlchemyUnitOfWork], Awaitable[Context]]


async def _no_account(*_args: object, **_kwargs: object) -> None:
    """An account's token is never resolved here, so never refreshed or
    read for nothing: the connector's mode alone refuses it."""
    return


#: The rule as a process gets it, with the account half answered by nobody.
_APP_ONLY_LOOKUPS = GitSourceLookups(credential_as=_no_account)


def app_only(slug: str) -> GitCredentialRefusal:
    return GitCredentialRefusal(
        code="GIT_CREDENTIAL_APP_ONLY",
        status_code=409,
        message=(
            f"'{slug}' runs as a person's GitHub account, whose token is not "
            "handed out here. A conversation's git signs in with it on its "
            "own; a process on a machine names it in `git_credentials`."
        ),
    )


async def issue_app_git_credential(
    uow_factory: UowFactory,
    *,
    context_for: ContextFor,
    pod_id: UUID,
    slug: str,
    repository: str,
    access: GitAccess,
    source: Callable[..., Awaitable[object]] | None = None,
    mint: Callable[[AppGitGrant], Awaitable[GitCredential | GitCredentialRefusal]]
    | None = None,
) -> GitCredential:
    """The App's token for ``repository`` at ``access``, decided as the
    caller; refused as a ``DomainError`` carrying the rule's code. Minted
    after the unit of work closes: it is a call to GitHub."""
    async with uow_factory() as uow:
        ctx = await context_for(uow)
        token = set_current_context(ctx)
        try:
            found = await (source or git_credential_source)(
                uow,
                ctx,
                pod_id=pod_id,
                slug=slug,
                access=access,
                repositories=(repository,),
                lookups=_APP_ONLY_LOOKUPS,
            )
        finally:
            reset_current_context(token)
    if isinstance(found, AppGitGrant):
        found = await (mint or mint_app_git_credential)(found)
        if isinstance(found, GitCredential):
            logger.info(
                "connectors.app_git_credential.issued",
                pod_id=str(pod_id),
                pod_connector=slug,
                access=access,
            )
            return found
    elif found is None or isinstance(found, GitCredential):
        found = app_only(slug)
    refusal = (
        found
        if isinstance(found, GitCredentialRefusal)
        else GitCredentialRefusal(
            code="GIT_CREDENTIALS_UNAVAILABLE",
            message=f"'{slug}' has no token to give.",
        )
    )
    logger.info(
        "connectors.app_git_credential.refused",
        pod_id=str(pod_id),
        pod_connector=slug,
        access=access,
        error_code=refusal.code,
    )
    raise DomainError(
        refusal.message, code=refusal.code, status_code=refusal.status_code
    )


__all__ = ["app_only", "issue_app_git_credential"]
