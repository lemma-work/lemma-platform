"""The account's half of the git credential rule: a person's token, if it
may be lent to whoever is asking.

``git_credentials`` decides which half applies; this page is the account's,
as ``git_app_credentials`` is the App's. Kept apart so none outgrows a page.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import SecretStr

from app.core.authorization.context import Context
from app.core.domain.errors import DomainError
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.connectors.contracts.git_credentials import (
    GitCredential,
    GitCredentialRefusal,
    RefreshCredentials,
    ResolvedConnector,
    refusal_of,
)
from app.modules.connectors.contracts.pod_connectors import acting_person


async def account_credential(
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


__all__ = ["account_credential"]
