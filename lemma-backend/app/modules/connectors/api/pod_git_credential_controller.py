"""An App installation token for one repository, over HTTP.

What a sandbox's git credential helper calls, with the session's own
``LEMMA_TOKEN``, each time git reaches a repository on GitHub. The rule is
``services/app_git_credential``'s.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.core.api.actor_policy import refuse_app_for_person
from app.core.api.dependencies import CurrentUser, get_uow_factory
from app.core.app_pin import acts_for_an_app
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork

router = APIRouter(prefix="/pods/{pod_id}", tags=["Connectors"])


class GitCredentialCreateRequest(BaseModel):
    repository: str = Field(
        min_length=3,
        max_length=140,
        description="The one `owner/repo` the token is for.",
    )
    access: Literal["read", "write"] = Field(
        default="read",
        description=(
            "`read` needs `connector.read` and can only read code. `write` "
            "needs `connector.use` and can also push and open pull requests."
        ),
    )


class GitCredentialResponse(BaseModel):
    username: str = Field(
        description="What git sends as the user name: `x-access-token`."
    )
    token: str = Field(
        description=(
            "The App's installation token, narrowed to `repository` and "
            "`access`. Put it where only the process that needs it reads it."
        )
    )
    expires_at: datetime
    repository: str
    access: Literal["read", "write"]


@router.post(
    "/connectors/{slug}/git-credential",
    response_model=GitCredentialResponse,
    operation_id="pod.connector.git_credential.create",
    summary="Get An App Git Token For One Repository",
    description=(
        "For a connector that acts as the organization's GitHub App: an "
        "installation token on one repository, to read code or (with "
        "`write`) to push and open pull requests, lasting at most an hour. "
        "The installation is the one the organization holds on the "
        "repository's owner. A sandbox's git asks for it on every fetch and "
        "push. Typed refusals: `GIT_CREDENTIAL_APP_ONLY` (the connector runs "
        "as a person's account), `GIT_CREDENTIALS_REPOSITORY_INVALID`, "
        "`APP_NOT_INSTALLED`, `GITHUB_APP_UNAVAILABLE`."
    ),
)
async def create_git_credential(
    pod_id: UUID,
    slug: str,
    body: GitCredentialCreateRequest,
    request: Request,
    user: CurrentUser,
) -> GitCredentialResponse:
    if acts_for_an_app(request):
        # A page's script has no git to sign in; a token in it is one an
        # app author's code could send anywhere. What the page started on a
        # machine is the same: the page reads whatever it prints.
        raise refuse_app_for_person("get a git token")
    from app.core.authorization.dependencies import resolve_pod_context
    from app.modules.connectors.services.app_git_credential import (
        issue_app_git_credential,
    )

    async def context_for(uow: SqlAlchemyUnitOfWork):
        return await resolve_pod_context(
            session=uow.session, request=request, user_id=user.id, pod_id=pod_id
        )

    credential = await issue_app_git_credential(
        get_uow_factory(),
        context_for=context_for,
        pod_id=pod_id,
        slug=slug,
        repository=body.repository,
        access=body.access,
    )
    return GitCredentialResponse(
        username="x-access-token",
        token=credential.access_token.get_secret_value(),
        # An installation token always states its expiry.
        expires_at=credential.expires_at or datetime.now(UTC),
        repository=body.repository,
        access=body.access,
    )
