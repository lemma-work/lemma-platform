"""APP pod connectors, for the one other module that can act as the App.

An APP connector runs as the organization's GitHub App and has no account
behind it, so ``resolve_pod_connector`` and ``resolve_standing_pod_connector``
refuse it (``APP_CONNECTOR_UNSUPPORTED``). Schedules can listen as the App --
GitHub routes the App's webhooks by installation, with nobody needed -- and
ask here instead: the same resolution, handing back a ``PodConnectorApp`` for
an APP connector and the usual ``PodConnectorAccount`` for any other.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authorization.context import Context
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.connectors.contracts.pod_connectors import (
    PodConnectorAccount,
    _present,
    _resolver,
)
from app.modules.connectors.domain.app_installation import (
    AppInstallation,
    pick_installation,
    requested_owner,
)
from app.modules.connectors.domain.operation_access import ConnectorAccess
from app.modules.connectors.domain.pod_connector import PodConnectorMode
from app.modules.connectors.domain.pod_connector_errors import (
    AppConnectorUnsupportedError,
    AppInstallationAmbiguousError,
    AppNotInstalledError,
)
from app.modules.connectors.services.pod_connector_repoint import (
    lock_pod_connector_binding,
)
from app.modules.connectors.services.pod_connector_resolution import (
    ResolvedAppConnector,
    ResolvedPodConnector,
)


@dataclass(frozen=True, slots=True)
class PodConnectorApp:
    """An APP pod connector, resolved: it acts as the organization's GitHub App.

    No account and no owner. ``installations`` are the organization's proven
    App installations; which one a binding acts on is picked by the GitHub
    account it is about (``pick_app_installation``).
    """

    pod_id: UUID
    slug: str
    auth_config_id: UUID
    connector_id: str
    organization_id: UUID
    installations: tuple[AppInstallation, ...]

    @property
    def mode(self) -> PodConnectorMode:
        return PodConnectorMode.APP

    @property
    def pinned_pod_account_id(self) -> UUID | None:
        """Nothing to pin: there is no account."""
        return None


def pick_app_installation(app: PodConnectorApp, *, owner: str | None) -> str:
    """The installation id a binding about ``owner`` acts on.

    Only installations GitHub has confirmed are on a GitHub organization: a
    binding that routes deliveries decides without asking GitHub, and must
    not settle on one that may be a person's own. Refuses with
    ``APP_NOT_INSTALLED`` or ``APP_INSTALLATION_AMBIGUOUS``.
    """
    from app.modules.connectors.services.auth.github_installation import (
        install_url,
    )

    return pick_installation(
        app.installations, owner=owner, slug=app.slug, install_url=install_url()
    ).installation_id


if TYPE_CHECKING:
    from app.modules.connectors.services.auth.github_app import (
        BotIdentity,
        InstallationToken,
    )


@dataclass(frozen=True, slots=True)
class AppSandboxToken:
    """The App's token for a sandbox's `git`/`gh`, and how it signs commits."""

    #: A ``SecretStr`` so a repr, a log line or a traceback prints it masked.
    token: SecretStr
    expires_at: datetime
    installation_id: str
    #: ``{slug}[bot]``; None when the deployment does not name its App.
    login: str | None
    #: GitHub's numeric id for the bot, for the noreply commit address.
    user_id: str | None


async def _sandbox_mint(
    installation_id: str, *, repository: str | None
) -> InstallationToken:
    from app.modules.connectors.contracts.git_credentials import (
        app_token_permissions,
    )
    from app.modules.connectors.services.auth.github_app import (
        scoped_installation_token,
    )

    return await scoped_installation_token(
        installation_id,
        repositories=(repository,) if repository else (),
        permissions=app_token_permissions("write"),
    )


async def _bot_identity(token: str) -> BotIdentity:
    from app.modules.connectors.services.auth.github_app import app_bot_identity

    return await app_bot_identity(token)


async def app_sandbox_token(
    app: PodConnectorApp,
    *,
    owner: str | None,
    repository: str | None,
    mint: Callable[..., Awaitable[InstallationToken]] | None = None,
    identify: Callable[[str], Awaitable[BotIdentity]] | None = None,
) -> AppSandboxToken:
    """A token a sandbox's `git`/`gh` signs in to GitHub with, as the App.

    The installation is picked as for any APP call -- the one on ``owner``, or
    the only one there is -- so a personal GitHub account's installation is
    never put in a sandbox, and several with no owner named is refused
    (``APP_INSTALLATION_AMBIGUOUS``) rather than guessed. The token is minted
    for the sandbox alone and never cached, narrowed to what a process on a
    machine gets to write (``app_token_permissions("write")``: code and pull
    requests) and to ``repository`` when one is named.

    The caller has resolved the connector for the person acting, which is
    where ``connector.use`` was asked. Touches no database: call it with the
    connection released.
    """
    from app.modules.connectors.domain.app_identity import (
        TOKEN_REFUSED,
        AppIdentityUnavailableError,
    )
    from app.modules.connectors.services.auth.github_app import GitHubAppUnavailable

    installation_id = pick_app_installation(app, owner=owner)
    try:
        minted = await (mint or _sandbox_mint)(installation_id, repository=repository)
    except GitHubAppUnavailable as refused:
        raise AppIdentityUnavailableError(
            str(refused), code=TOKEN_REFUSED, slug=app.slug
        ) from None
    token = minted.token
    if not isinstance(token, SecretStr):
        token = SecretStr(str(token))
    identity = await (identify or _bot_identity)(token.get_secret_value())
    return AppSandboxToken(
        token=token,
        expires_at=minted.expires_at,
        installation_id=installation_id,
        login=identity.login,
        user_id=identity.user_id,
    )


def _present_app(resolved: ResolvedAppConnector) -> PodConnectorApp:
    return PodConnectorApp(
        pod_id=resolved.pod_connector.pod_id,
        slug=resolved.pod_connector.slug,
        auth_config_id=resolved.auth_config.id,
        connector_id=resolved.auth_config.connector_id,
        organization_id=resolved.auth_config.organization_id,
        installations=resolved.app_installations,
    )


def _present_any(
    resolved: ResolvedPodConnector | ResolvedAppConnector,
) -> PodConnectorAccount | PodConnectorApp:
    if isinstance(resolved, ResolvedAppConnector):
        return _present_app(resolved)
    return _present(resolved)


async def resolve_pod_connector_or_app(
    uow: SqlAlchemyUnitOfWork,
    ctx: Context,
    *,
    pod_id: UUID,
    slug: str,
    pod_account_id: UUID | None = None,
    access: ConnectorAccess = "write",
) -> PodConnectorAccount | PodConnectorApp:
    """``resolve_pod_connector``, or the App for an APP connector.

    For a caller that can act as the App (a schedule): ``connector.use`` on the
    connector is asked either way -- ``connector.read`` with ``access="read"``,
    for a caller that then keeps to reading; an APP connector asks nothing more.
    """
    resolver = _resolver(uow)
    connector = await resolver.connector(pod_id, slug)
    return _present_any(
        await resolver.resolve_any(
            ctx, connector, pod_account_id=pod_account_id, access=access
        )
    )


async def bind_pod_connector_or_app(
    uow: SqlAlchemyUnitOfWork,
    ctx: Context,
    *,
    pod_id: UUID,
    slug: str,
    pod_account_id: UUID | None = None,
    lock: Callable[
        [AsyncSession, UUID, str], Awaitable[None]
    ] = lock_pod_connector_binding,
    resolve: Callable[
        ..., Awaitable[PodConnectorAccount | PodConnectorApp]
    ] = resolve_pod_connector_or_app,
) -> PodConnectorApp | PodConnectorAccount:
    """``resolve_pod_connector_or_app`` for something that will stay bound to
    the connector -- a schedule listening through it.

    Takes the connector's binding lock first and holds it until the caller's
    transaction commits, so moving the connector to another installation
    (``pod_connector_repoint``) either sees the new binding and refuses, or
    finishes first and this resolves against where it moved. ``lock`` and
    ``resolve`` default to those two; a test passes its own to see the order.
    """
    await lock(uow.session, pod_id, slug)
    return await resolve(
        uow, ctx, pod_id=pod_id, slug=slug, pod_account_id=pod_account_id
    )


async def resolve_standing_pod_connector_or_app(
    uow: SqlAlchemyUnitOfWork,
    *,
    pod_id: UUID,
    slug: str,
    on_behalf_of: UUID | None = None,
    pod_account_id: UUID | None = None,
    record_use: bool = True,
) -> PodConnectorAccount | PodConnectorApp:
    """``resolve_standing_pod_connector``, or the App for an APP connector,
    which needs nobody behind it: a schedule on one outlives its owner."""
    resolver = _resolver(uow)
    connector = await resolver.connector(pod_id, slug)
    return _present_any(
        await resolver.resolve_standing_any(
            connector,
            on_behalf_of=on_behalf_of,
            pod_account_id=pod_account_id,
            record_use=record_use,
        )
    )


__all__ = [
    "AppConnectorUnsupportedError",
    "bind_pod_connector_or_app",
    "AppInstallationAmbiguousError",
    "AppNotInstalledError",
    "AppSandboxToken",
    "PodConnectorApp",
    "app_sandbox_token",
    "pick_app_installation",
    "resolve_pod_connector_or_app",
    "requested_owner",
    "resolve_standing_pod_connector_or_app",
]
