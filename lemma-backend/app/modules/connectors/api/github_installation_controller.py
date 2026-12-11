"""A GitHub App installation's holders: letting go of one, and ending another's.

GitHub allows one installation per GitHub account, and each Lemma organization
working on that GitHub account holds it on its own proof
(``services/auth/github_bindings.py``). These routes end one organization's
hold and leave the others: the organization's own installation manager for
itself, or a GitHub admin of the installation for any of them -- so its owner
never has to uninstall the App for everybody to stop one.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Query

from app.core.api.dependencies import CurrentUser
from app.core.api.schemas import ErrorResponse
from app.modules.connectors.api.dependencies import ConnectorServiceDep
from app.modules.connectors.api.schemas import MessageResponseSchema
from app.modules.connectors.api.schemas.github_installation_schemas import (
    GithubInstallationHolderSchema,
    GithubInstallationHoldersSchema,
)
from app.modules.connectors.services.github_installation_holders import (
    list_holders,
    release_for_organization,
    revoke_holder,
)

router = APIRouter(
    prefix="/organizations/{organization_id}/connectors/github",
    tags=["Connectors"],
)

_NOT_HELD = {
    404: {
        "model": ErrorResponse,
        "description": "That organization does not hold that installation",
    }
}
_ACCOUNT = Query(
    description=(
        "A GitHub account of yours in this organization. GitHub is asked, with "
        "its token, whether you administer the installation."
    ),
)


@router.delete(
    "/installations/{installation_id}",
    response_model=MessageResponseSchema,
    operation_id="connector.github_installation.release",
    responses=_NOT_HELD,
    summary="Stop Using A GitHub Installation",
    description=(
        "This organization lets go of a GitHub App installation it holds. "
        "Other organizations holding the same installation keep theirs. Its "
        "accounts naming the installation forget it, and its schedules on it "
        "are switched off, with the reason. Only connecting through it again, "
        "or picking it on an account, takes it back, and that switches those "
        "schedules on again. Needs `org.installation.manage`."
    ),
    status_code=200,
)
async def release_github_installation(
    user: CurrentUser,
    organization_id: UUID,
    installation_id: str,
    connector_service: ConnectorServiceDep,
) -> MessageResponseSchema:
    await release_for_organization(
        connector_service,
        user_id=user.id,
        organization_id=organization_id,
        installation_id=installation_id,
    )
    return MessageResponseSchema(
        message="This organization no longer uses that GitHub installation.",
        success=True,
    )


@router.get(
    "/installations/{installation_id}/holders",
    response_model=GithubInstallationHoldersSchema,
    operation_id="connector.github_installation.holders",
    summary="Organizations Using A GitHub Installation",
    description=(
        "Every Lemma organization holding this GitHub App installation, for an "
        "admin of it on GitHub: its GitHub user, or an admin of the GitHub "
        "organization it is installed on. GitHub is asked with `account_id`'s "
        "token; anyone else is refused."
    ),
)
async def github_installation_holders(
    user: CurrentUser,
    organization_id: UUID,
    installation_id: str,
    connector_service: ConnectorServiceDep,
    account_id: UUID = _ACCOUNT,
) -> GithubInstallationHoldersSchema:
    found = await list_holders(
        connector_service,
        user_id=user.id,
        organization_id=organization_id,
        account_id=account_id,
        installation_id=installation_id,
    )
    return GithubInstallationHoldersSchema(
        items=[
            GithubInstallationHolderSchema(
                organization_id=one.organization_id,
                organization_name=one.organization_name,
                bound_at=one.bound_at,
                proven=one.proven,
                backing_checked_at=one.backing_checked_at,
                is_this_organization=one.is_this_organization,
            )
            for one in found
        ]
    )


@router.delete(
    "/installations/{installation_id}/holders/{holder_organization_id}",
    response_model=MessageResponseSchema,
    operation_id="connector.github_installation.revoke_holder",
    responses=_NOT_HELD,
    summary="End An Organization's Use Of A GitHub Installation",
    description=(
        "An admin of this GitHub App installation on GitHub ends one Lemma "
        "organization's use of it, without uninstalling the App: that "
        "organization's accounts forget it and its schedules on it are "
        "switched off; every other organization keeps its own. GitHub is "
        "asked with `account_id`'s token. The organization can connect it "
        "again only on fresh proof."
    ),
    status_code=200,
)
async def revoke_github_installation_holder(
    user: CurrentUser,
    organization_id: UUID,
    installation_id: str,
    holder_organization_id: UUID,
    connector_service: ConnectorServiceDep,
    account_id: UUID = _ACCOUNT,
) -> MessageResponseSchema:
    await revoke_holder(
        connector_service,
        user_id=user.id,
        organization_id=organization_id,
        account_id=account_id,
        installation_id=installation_id,
        holder_organization_id=holder_organization_id,
    )
    return MessageResponseSchema(
        message="That organization no longer uses this GitHub installation.",
        success=True,
    )
