"""A GitHub credential for `git` and `gh` on a machine, for whoever is acting.

Every other connector credential is used server-side, one HTTP call at a time,
and never leaves Lemma. `git` and `gh` are open-ended shell tools, so their
credential has to be on the machine they run on. Two callers put one there:

- the agent's credential bridge (``agent/.../workspace_cli``), into the session
  directory of a conversation's sandbox, for the run's actor;
- a process started over HTTP on a machine (``workspace``'s process routes),
  into a directory of that process's own, for its caller.

Both ask here which credential that is, so the rule is one rule:

- the pod connector's mode decides the account, through the same resolver as
  every connector operation, and its typed refusals come back as data
  (``GitCredentialRefusal``);
- an account that is somebody else's -- a SHARED connector's -- is put on a
  machine only if its owner ticked "allow use inside sandboxes": a shell
  holding it is a further thing only they can allow;
- an account's token cannot be narrowed, so it needs ``connector.use`` even
  when only reading is asked for -- whatever was asked, the token can push;
- an APP connector (the organization's GitHub App) has no account. For a
  process it mints an installation token narrowed to the repositories named
  and to ``contents: read``, or ``contents`` and ``pull_requests: write``
  (so `gh pr create` works); reading needs only ``connector.read``. For the
  agent bridge it mints the same write token (``app_sandbox_token``), on the
  installation of the conversation's repository owner and narrowed to that
  repository when there is one, else on the pod's only installation; several
  with no repository named is refused (``APP_INSTALLATION_AMBIGUOUS``). It
  needs ``connector.use``, as every operation on the App does, and signs
  commits as ``{slug}[bot]``. A caller that must ask GitHub as a person --
  the repository picker -- passes ``as_app=False`` and is refused
  (``APP_CONNECTOR_UNSUPPORTED``).

Where a credential may go is the caller's rule, not this one's: a process on
a pod machine takes only an App token (``workspace``'s
``machine_git_credentials``), because an account's token cannot be narrowed
and does not expire with the process.

This module decides; ``git_credential_files`` renders what it decided (and is
re-exported here). Writing the files is each caller's, because
where they go -- a session directory, a process directory -- is theirs.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Literal, Protocol, cast
from uuid import UUID

from pydantic import SecretStr

from app.core.authorization.context import Context
from app.core.domain.errors import DomainError
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.connectors.contracts.app_connectors import (
    PodConnectorApp,
    pick_app_installation,
    resolve_pod_connector_or_app,
    resolve_standing_pod_connector_or_app,
)
from app.modules.connectors.contracts.pod_connectors import (
    PodConnectorMode,
    PodConnectorNotFoundError,
    acting_person,
    authorize_connector_access,
    get_pod_connector,
)

# Re-exported: rendering is part of this contract, kept on a page of its own.
from app.modules.connectors.contracts.git_credential_files import (
    GH_HOSTS_NAME,
    gh_hosts,
    git_config_value,
    git_credential_store,
    gitconfig,
    noreply_email,
)

if TYPE_CHECKING:
    from app.modules.connectors.contracts.git_app_credentials import (
        MintAppToken,
        NamedRepository,
    )
    from app.modules.connectors.services.auth.github_app import InstallationToken

#: The pod connector slug the sandbox's git and gh run through by default.
GITHUB_POD_CONNECTOR_SLUG = "github"

GitAccess = Literal["read", "write"]

#: ``owner/repo`` as GitHub allows them: no slash, no whitespace, no `..`.
_REPOSITORY = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}")


class ResolvedConnector(Protocol):
    """What resolving the pod's connector hands back, as far as this rule is
    concerned: whose account it is, and the account."""

    owner_user_id: UUID
    pod_account_id: UUID
    #: The owner's "allow use inside sandboxes" on the pod account.
    allow_sandbox_use: bool
    account: object


class ResolveConnector(Protocol):
    async def __call__(
        self,
        uow: SqlAlchemyUnitOfWork,
        ctx: Context,
        *,
        pod_id: UUID,
        slug: str,
    ) -> ResolvedConnector: ...


RefreshCredentials = Callable[
    [SqlAlchemyUnitOfWork, object, UUID], Awaitable[dict[str, object] | None]
]


@dataclass(frozen=True, slots=True)
class GitCredentialRefusal:
    """Why no credential was written, for whoever asked to read.

    The pod connector's own typed answer -- connect your account, reconnect
    it, this pod declares no such connector -- carried as data so an agent or
    an HTTP caller can act on it, with the link when there is one.
    """

    code: str
    message: str
    connect_url: str | None = None
    #: The refusal's own status, for a caller that answers over HTTP.
    status_code: int = 409

    def notice(self) -> str:
        text = (
            f"[workspace notice] No GitHub credential in this workspace: {self.message}"
        )
        if self.connect_url:
            text += f" Connect it at {self.connect_url}"
        return text


@dataclass(frozen=True, slots=True)
class GitCredential:
    #: Revealed only where it is written out (``git_credential_store``,
    #: ``gh_hosts``); a ``SecretStr`` so the dataclass's repr, a log line or a
    #: traceback's locals print it masked. A plain ``str`` is accepted and
    #: wrapped, so a caller cannot hand in one that prints.
    access_token: SecretStr
    # The account's GitHub login, resolved at connect time. None for an
    # account connected before profile enrichment existed, and for the App:
    # the credential still works, there is just no commit identity to set.
    login: str | None
    email: str | None
    # GitHub's numeric account id. The noreply address needs it: the bare
    # `{login}@users.noreply.github.com` form stops associating commits with
    # the account the moment somebody renames themselves.
    user_id: str | None = None
    # When the copy written onto a machine stops working, if GitHub said.
    expires_at: datetime | None = None
    # The GitHub App installation the token is bound to: what decides which
    # repositories it reaches.
    installation_id: str | None = None
    # Set when the account is somebody else's, lent to sandboxes by its owner.
    borrowed_pod_account_id: UUID | None = None
    # The person it was lent to: whom the rule is re-run for on each use.
    borrower_user_id: UUID | None = None
    # Which connector the account is on, when the resolver said.
    connector_id: str | None = None
    # The token is the organization's GitHub App's, not a person's: an APP
    # connector, which has no account.
    acts_as_app: bool = False

    def __post_init__(self) -> None:
        token: object = self.access_token
        if not isinstance(token, SecretStr):
            object.__setattr__(self, "access_token", SecretStr(str(token)))


@dataclass(frozen=True, slots=True)
class AppGitGrant:
    """An APP connector's answer, before anything is minted.

    Decided inside the caller's unit of work; minted after it closes
    (``mint_app_git_credential``), so no pooled connection is held across a
    call to GitHub.
    """

    slug: str
    installation_id: str
    #: Names without their owner: the installation is the owner's.
    repositories: tuple[str, ...]
    access: GitAccess


async def github_credential_as(
    uow: SqlAlchemyUnitOfWork,
    auth_ctx: Context,
    *,
    pod_id: UUID,
    user_id: UUID,
    slug: str = GITHUB_POD_CONNECTOR_SLUG,
    resolve_connector: ResolveConnector | None = None,
    refresh_credentials: RefreshCredentials | None = None,
    repository: NamedRepository | None = None,
    mint_app_token: MintAppToken | None = None,
    as_app: bool = True,
) -> GitCredential | GitCredentialRefusal | None:
    """The token a machine would hold for whoever ``auth_ctx`` is.

    The rule with the caller choosing the authority: a run's tools pass the
    run's delegated context, a conversation being opened in a repository
    passes the person opening it, a process passes its caller. Bound to
    ``auth_ctx`` by the caller, who owns the unit of work. ``connector.use``
    is asked by the resolver.

    ``repository`` is the conversation's, when it has one: for an APP
    connector it picks the installation and narrows the token to it.
    ``as_app=False`` is for a caller that must ask GitHub as a person -- the
    repository picker reads ``/user/installations`` -- and refuses an APP
    connector before anything is minted.
    """
    if resolve_connector is None:
        resolve_connector = cast(ResolveConnector, resolve_pod_connector_or_app)
    if refresh_credentials is None:
        refresh_credentials = _refreshed_credentials
    try:
        resolved = await resolve_connector(uow, auth_ctx, pod_id=pod_id, slug=slug)
    except DomainError as refused:
        return refusal_of(refused)
    if isinstance(resolved, PodConnectorApp):
        # The App's half is its own page; imported here because it renders
        # into this module's types.
        from app.modules.connectors.contracts.git_app_credentials import (
            app_credential,
            app_needs_a_person,
        )

        if not as_app:
            return app_needs_a_person(slug)
        return await app_credential(uow, resolved, repository, mint_app_token)
    return await _account_credential(
        uow,
        auth_ctx,
        resolved,
        slug=slug,
        user_id=user_id,
        refresh=refresh_credentials,
    )


async def _account_credential(
    uow: SqlAlchemyUnitOfWork,
    auth_ctx: Context,
    resolved: ResolvedConnector,
    *,
    slug: str,
    user_id: UUID,
    refresh: RefreshCredentials,
) -> GitCredential | GitCredentialRefusal | None:
    """The token of the account the connector resolved to, if it may be lent."""
    borrowed = resolved.owner_user_id != acting_person(auth_ctx)
    if borrowed and not resolved.allow_sandbox_use:
        return GitCredentialRefusal(
            code="SHARED_ACCOUNT_NOT_FOR_SANDBOX",
            status_code=403,
            message=(
                f"this pod's '{slug}' connector runs as an account somebody "
                "shared with the pod, and a shared account is not put "
                "inside a workspace unless its owner allows use inside "
                "sandboxes. Use the GitHub connector operations instead, "
                "ask the account's owner to allow it, or ask a pod "
                f"editor for a per-member '{slug}' connector."
            ),
        )
    account = resolved.account
    # Refreshed if it is due, exactly like every connector operation: an
    # expired token written onto a machine is a dead one.
    try:
        credentials = await refresh(uow, account, user_id)
    except DomainError as refused:
        return refusal_of(refused)
    access_token = (credentials or {}).get("access_token")
    reveal = getattr(access_token, "get_secret_value", None)
    if callable(reveal):
        access_token = reveal()
    if not isinstance(access_token, str) or not access_token:
        return None
    installation = getattr(account, "external_ref", None)
    connector_id = getattr(resolved, "connector_id", None)
    return GitCredential(
        access_token=SecretStr(access_token),
        login=getattr(account, "display_name", None),
        email=getattr(account, "email", None),
        user_id=_github_user_id(credentials),
        expires_at=_expires_at(credentials),
        installation_id=str(installation) if installation else None,
        borrowed_pod_account_id=resolved.pod_account_id if borrowed else None,
        borrower_user_id=acting_person(auth_ctx) if borrowed else None,
        connector_id=connector_id if isinstance(connector_id, str) else None,
    )


async def _app_for_read(
    uow: SqlAlchemyUnitOfWork, ctx: Context, pod_id: UUID, slug: str
) -> object:
    """The App, once ``connector.read`` is allowed: nothing more to ask of
    an APP connector, which has no account half."""
    await authorize_connector_access(uow, ctx, pod_id=pod_id, slug=slug, access="read")
    return await resolve_standing_pod_connector_or_app(
        uow, pod_id=pod_id, slug=slug, record_use=False
    )


async def _app_for_use(
    uow: SqlAlchemyUnitOfWork, ctx: Context, pod_id: UUID, slug: str
) -> object:
    """The App, as every operation on it resolves it: ``connector.use``."""
    return await resolve_pod_connector_or_app(uow, ctx, pod_id=pod_id, slug=slug)


async def _declared_mode(
    uow: SqlAlchemyUnitOfWork, pod_id: UUID, slug: str
) -> PodConnectorMode | None:
    declared = await get_pod_connector(uow, pod_id=pod_id, slug=slug)
    return declared.mode if declared is not None else None


ResolveApp = Callable[[SqlAlchemyUnitOfWork, Context, UUID, str], Awaitable[object]]


@dataclass(frozen=True, slots=True)
class GitSourceLookups:
    """What deciding a process's credential reads, as arguments so a test of
    the decision can answer for the database and the authorizer."""

    declared_mode: Callable[
        [SqlAlchemyUnitOfWork, UUID, str], Awaitable[PodConnectorMode | None]
    ] = _declared_mode
    #: ``connector.read``, then the App. Refused as a ``DomainError``.
    app_for_read: ResolveApp = _app_for_read
    #: ``connector.use``, then the App. Refused as a ``DomainError``.
    app_for_use: ResolveApp = _app_for_use
    credential_as: Callable[
        ..., Awaitable[GitCredential | GitCredentialRefusal | None]
    ] = github_credential_as


async def git_credential_source(
    uow: SqlAlchemyUnitOfWork,
    ctx: Context,
    *,
    pod_id: UUID,
    slug: str,
    access: GitAccess,
    repositories: tuple[str, ...] = (),
    lookups: GitSourceLookups | None = None,
) -> GitCredential | AppGitGrant | GitCredentialRefusal | None:
    """What a process ``ctx`` starts gets for ``git``: an account's token, an
    App grant still to mint, a refusal, or nothing (an account with no token).

    ``repositories`` are ``owner/repo``; an APP connector needs them, because
    an installation token is narrowed to them, and they must share an owner,
    because one installation is one owner's.
    """
    lookups = lookups or GitSourceLookups()
    try:
        named = _repositories(repositories)
        mode = await lookups.declared_mode(uow, pod_id, slug)
        if mode is None:
            raise PodConnectorNotFoundError(slug)
        if mode is PodConnectorMode.APP:
            return await _app_grant(
                uow,
                ctx,
                pod_id=pod_id,
                slug=slug,
                access=access,
                repositories=named,
                resolve_app=lookups.app_for_read
                if access == "read"
                else lookups.app_for_use,
            )
    except DomainError as refused:
        return refusal_of(refused)
    # An account's token reaches whatever the account does, so reading is
    # not something it can be narrowed to: ``connector.use``, either way.
    credential = await lookups.credential_as(
        uow,
        ctx,
        pod_id=pod_id,
        user_id=acting_person(ctx) or ctx.user_id,
        slug=slug,
        # Re-declared as APP since the mode was read: refused, not minted
        # unnarrowed. The next start sees the new mode and narrows it.
        as_app=False,
    )
    if (
        isinstance(credential, GitCredential)
        and credential.connector_id is not None
        and credential.connector_id.strip().lower() != "github"
    ):
        return _not_github(slug)
    return credential


async def _app_grant(
    uow: SqlAlchemyUnitOfWork,
    ctx: Context,
    *,
    pod_id: UUID,
    slug: str,
    access: GitAccess,
    repositories: tuple[tuple[str, str], ...],
    resolve_app: ResolveApp,
) -> AppGitGrant | GitCredentialRefusal:
    if not repositories:
        return GitCredentialRefusal(
            code="GIT_CREDENTIALS_REPOSITORIES_REQUIRED",
            status_code=422,
            message=(
                f"'{slug}' acts as the organization's GitHub App, whose token "
                "is narrowed to the repositories it is for. Name them "
                "(owner/repo)."
            ),
        )
    owners = {owner.casefold() for owner, _ in repositories}
    if len(owners) > 1:
        return GitCredentialRefusal(
            code="GIT_CREDENTIALS_ONE_OWNER",
            status_code=422,
            message=(
                "Name repositories of one GitHub account or organization per "
                "process: each is reached through that owner's installation."
            ),
        )
    app = await resolve_app(uow, ctx, pod_id, slug)
    if not isinstance(app, PodConnectorApp):
        # Re-declared between the two reads; the next start sees the new mode.
        raise PodConnectorNotFoundError(slug)
    if app.connector_id.strip().lower() != "github":
        return _not_github(slug)
    owner = repositories[0][0]
    return AppGitGrant(
        slug=slug,
        installation_id=pick_app_installation(app, owner=owner),
        repositories=tuple(name for _, name in repositories),
        access=access,
    )


async def mint_app_git_credential(
    grant: AppGitGrant,
    *,
    mint: Callable[..., Awaitable[InstallationToken]] | None = None,
) -> GitCredential | GitCredentialRefusal:
    """The installation token ``grant`` decided on, narrowed to its
    repositories and to ``contents`` at its access -- and, to write, to
    ``pull_requests`` too: pushing a branch is half of what writing asks for,
    and `gh pr create` is the other. Called with no unit of work open: it is
    a call to GitHub."""
    from app.modules.connectors.services.auth.github_app import (
        GitHubAppUnavailable,
        scoped_installation_token,
    )

    try:
        minted = await (mint or scoped_installation_token)(
            grant.installation_id,
            repositories=grant.repositories,
            permissions=app_token_permissions(grant.access),
        )
    except GitHubAppUnavailable as refused:
        return GitCredentialRefusal(
            code="GITHUB_APP_UNAVAILABLE",
            status_code=502,
            message=f"'{grant.slug}' could not get a token from GitHub: {refused}",
        )
    return GitCredential(
        access_token=minted.token,
        login=None,
        email=None,
        expires_at=minted.expires_at,
        installation_id=grant.installation_id,
        connector_id="github",
    )


def app_token_permissions(access: GitAccess) -> dict[str, str]:
    """What an installation token for ``access`` may do, and nothing more."""
    if access == "write":
        return {"contents": "write", "pull_requests": "write"}
    return {"contents": "read"}


def _repositories(repositories: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    named: list[tuple[str, str]] = []
    for repository in repositories:
        text = repository.strip()
        owner, _, name = text.partition("/")
        if not _REPOSITORY.fullmatch(text) or name in (".", ".."):
            raise DomainError(
                f"'{repository}' is not a GitHub repository (owner/repo).",
                code="GIT_CREDENTIALS_REPOSITORY_INVALID",
                status_code=422,
            )
        named.append((owner, name))
    return tuple(named)


def _not_github(slug: str) -> GitCredentialRefusal:
    return GitCredentialRefusal(
        code="GIT_CREDENTIALS_NOT_GITHUB",
        status_code=422,
        message=f"'{slug}' is not a GitHub connector, so git has no use for it.",
    )


def refusal_of(refused: DomainError) -> GitCredentialRefusal:
    details = refused.details if isinstance(refused.details, dict) else {}
    connect_url = details.get("connect_url")
    return GitCredentialRefusal(
        code=str(refused.code),
        message=str(refused.message),
        connect_url=connect_url if isinstance(connect_url, str) else None,
        status_code=refused.status_code,
    )


async def _refreshed_credentials(
    uow: SqlAlchemyUnitOfWork, account: object, user_id: UUID
) -> dict[str, object] | None:
    """This account's credentials, renewed if they are due to expire.

    A collaborator rather than a direct call: building a `ConnectorService` is
    the one step here that needs a real unit of work, and a test of the rule's
    own decisions should not have to supply one.
    """
    from app.modules.connectors.contracts.credentials import (
        fresh_account_credentials,
    )

    return await fresh_account_credentials(uow, account, user_id)


def _expires_at(credentials: dict[str, object] | None) -> datetime | None:
    from app.modules.connectors.contracts.credentials import credentials_expire_at

    return credentials_expire_at(credentials)


def _github_user_id(credentials: dict[str, object] | None) -> str | None:
    """GitHub's numeric id for the account, out of the stored profile.

    `provider_account_id` is the *login* for this connector, the wrong handle
    here: the noreply address that survives a rename is keyed by the number.
    """
    user_data = (credentials or {}).get("user_data")
    if not isinstance(user_data, dict):
        return None
    profile = user_data.get("profile")
    if not isinstance(profile, dict):
        return None
    identifier = profile.get("id")
    return str(identifier) if identifier is not None else None


__all__ = [
    "GH_HOSTS_NAME",
    "GITHUB_POD_CONNECTOR_SLUG",
    "AppGitGrant",
    "GitAccess",
    "GitCredential",
    "GitCredentialRefusal",
    "GitSourceLookups",
    "ResolveConnector",
    "ResolvedConnector",
    "app_token_permissions",
    "gh_hosts",
    "git_config_value",
    "git_credential_source",
    "git_credential_store",
    "gitconfig",
    "github_credential_as",
    "mint_app_git_credential",
    "noreply_email",
    "refusal_of",
]
