"""Ending one organization's hold on a GitHub App installation, and who may.

Two people may, for different reasons:

- the organization's own installation manager (``org.installation.manage``),
  letting go of an installation it no longer wants;
- a GitHub admin of the installation, for *any* organization holding it. GitHub
  allows one installation per GitHub account, and several Lemma organizations
  may each hold it on their own proof. Without this, the installation's owner
  could end one organization's use only by uninstalling the App -- which ends
  every organization's, their own included.

Either way only that organization's row goes; the others are untouched
(``github_bindings.end_for_organization``). The person is proved on GitHub's
side the same way a claim is (``github_installation.administration``), with
the token of an account they connected, and never from a cached answer.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.core.authorization.permissions import Permissions
from app.core.infrastructure.db.transaction_locks import connection_released
from app.core.log.log import get_logger
from app.modules.connectors.domain.errors import ConnectorValidationError
from app.modules.connectors.domain.github_installation_errors import (
    GithubInstallationAdminRequiredError,
    GithubInstallationNotHeldError,
)
from app.modules.connectors.services.auth.github_bindings import (
    RELEASED,
    REVOKED,
    Ended,
    end_for_organization,
    installation_holders,
    is_github,
)
from app.modules.connectors.services.auth.github_installation import (
    administration,
)
from app.modules.connectors.services.auth.github_reconciler import (
    GithubInstallationReconciler,
)
from app.modules.connectors.services.credential_freshness import fresh_credentials

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class HolderView:
    organization_id: UUID
    #: Shown: the person asking administers the installation on GitHub, so
    #: which Lemma organizations act on it is theirs to know.
    organization_name: str | None
    bound_at: datetime
    proven: bool
    backing_checked_at: datetime | None
    #: The organization the request was made in.
    is_this_organization: bool


async def _proved_admin(connector_service, account, installation_id: str) -> None:
    """Refuse unless GitHub says this account's person controls the
    installation. Asked every time: revoking another organization's hold is
    exactly the act a stale "yes" must not authorize."""
    if not is_github(account.connector_id):
        raise ConnectorValidationError("That is not a GitHub account.")
    credentials = await fresh_credentials(
        account, account.user_id, connector_service=connector_service
    )
    token = (credentials or {}).get("access_token")
    reveal = getattr(token, "get_secret_value", None)
    if callable(reveal):
        token = reveal()
    administered = False
    if token:
        async with connection_released(connector_service.uow.session):
            administered = (
                await administration(str(token), installation_id)
            ).administered
    if not administered:
        logger.warning("connectors.github_installation_holders.not_administered.denied")
        raise GithubInstallationAdminRequiredError()


async def list_holders(
    connector_service,
    *,
    user_id: UUID,
    organization_id: UUID,
    account_id: UUID,
    installation_id: str,
) -> list[HolderView]:
    """Every Lemma organization holding the installation, for its GitHub admin."""
    account = await connector_service.get_account(account_id, user_id, organization_id)
    await _proved_admin(connector_service, account, installation_id)
    from app.modules.identity.contracts.organizations import organization_name

    uow = connector_service.uow
    return [
        HolderView(
            organization_id=one.organization_id,
            organization_name=await organization_name(uow, one.organization_id),
            bound_at=one.bound_at,
            proven=one.proven,
            backing_checked_at=one.backing_checked_at,
            is_this_organization=one.organization_id == organization_id,
        )
        for one in await installation_holders(uow.session, installation_id)
    ]


async def revoke_holder(
    connector_service,
    *,
    user_id: UUID,
    organization_id: UUID,
    account_id: UUID,
    installation_id: str,
    holder_organization_id: UUID,
) -> None:
    """A GitHub admin of the installation ends one organization's hold on it."""
    account = await connector_service.get_account(account_id, user_id, organization_id)
    await _proved_admin(connector_service, account, installation_id)
    ended = await end_for_organization(
        connector_service.uow.session,
        installation_id,
        holder_organization_id,
        reason=REVOKED,
    )
    if ended is None:
        raise GithubInstallationNotHeldError()
    logger.info(
        "connectors.github_installation_holders.revoked",
        organization_id=str(holder_organization_id),
    )
    await tell_editors_github_ended(
        connector_service.uow,
        ended,
        text=(
            "An admin of this GitHub installation on GitHub stopped this "
            "organization from using it. GitHub triggers on it are switched "
            "off. Someone who may install apps here and is an admin of that "
            "GitHub account can connect it again from the Connections page."
        ),
        key=f"github-installation-revoked:{installation_id}:{holder_organization_id}",
    )
    await connector_service.uow.commit()
    await _forget(connector_service, ended)


async def release_for_organization(
    connector_service,
    *,
    user_id: UUID,
    organization_id: UUID,
    installation_id: str,
) -> None:
    """The organization lets go of an installation it holds."""
    await connector_service._require_org_member(
        user_id=user_id,
        organization_id=organization_id,
        permission=Permissions.ORG_INSTALLATION_MANAGE,
    )
    ended = await end_for_organization(
        connector_service.uow.session,
        installation_id,
        organization_id,
        reason=RELEASED,
    )
    if ended is None:
        raise GithubInstallationNotHeldError()
    await connector_service.uow.commit()
    await _forget(connector_service, ended)


async def _forget(connector_service, ended: Ended) -> None:
    reconciler = GithubInstallationReconciler(connector_service)
    for account_id in ended.account_ids:
        await reconciler.invalidate(account_id)


async def tell_editors_github_ended(uow, ended: Ended, *, text: str, key: str) -> int:
    """Tell the editors of each pod whose GitHub triggers stood down. In the
    same transaction as the change, once per ``key``."""
    if not ended.pod_ids:
        return 0
    from app.modules.agent_surfaces.contracts.direct_messages import tell_member
    from app.modules.pod.contracts.members import pod_members_who_hold

    told = 0
    for pod_id in ended.pod_ids:
        for editor in await pod_members_who_hold(
            uow, pod_id, Permissions.POD_CONNECTOR_MANAGE
        ):
            await tell_member(
                uow, pod_id=pod_id, user_id=editor.user_id, text=text, key=key
            )
            told += 1
    return told


__all__ = [
    "HolderView",
    "list_holders",
    "release_for_organization",
    "revoke_holder",
    "tell_editors_github_ended",
]
