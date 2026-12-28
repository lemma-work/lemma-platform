"""``git_credentials`` on a process start: the request, and its caller's answer.

The rule is the connectors module's (``contracts/git_credentials``) and the
placing is ``machine_git_credentials``'s; this reads the request -- who is
asking, in which pod -- and hands both what they need.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Literal
from uuid import UUID

from fastapi import Request
from pydantic import BaseModel, Field, model_validator

from app.core.authorization.context import Context
from app.core.domain.errors import DomainError
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.connectors.contracts.git_app_permissions import (
    GRANTABLE,
    refuse_ungrantable,
)
from app.modules.connectors.contracts.git_credentials import GitCredential
from app.modules.workspace.domain.machine import Machine, MachineVisibility
from app.modules.workspace.domain.machine_access import CallerKind
from app.modules.workspace.domain.machine_errors import MachineGitCredentialsRefused
from app.modules.workspace.services.machine_git_credentials import (
    GitCredentialsSpec,
    GitPrincipal,
    UowFactory,
    resolve_git_credential,
)
from app.modules.workspace.services.machine_services import TokenClaims


class GitCredentialsRequest(BaseModel):
    connector: str = Field(
        min_length=1,
        max_length=64,
        description=(
            "The pod connector whose GitHub account or App `git` and `gh` use, "
            "e.g. `github`. On a pod machine only a connector that acts as the "
            "organization's GitHub App is accepted: a person's account token "
            "would be readable by everyone who can use the machine."
        ),
    )
    access: Literal["read", "write"] = Field(
        default="read",
        description=(
            "`read` needs `connector.read` and, for a connector that acts as "
            "the organization's GitHub App, gets a token that can only read. "
            "`write` can also push and open pull requests. A connector that "
            "runs as a person's account always needs `connector.use`: its "
            "token cannot be narrowed. An App token lasts an hour and is not "
            "renewed while the process runs; a service gets a fresh one when "
            "it is started again."
        ),
    )
    repositories: list[str] | None = Field(
        default=None,
        max_length=100,
        description=(
            "`owner/repo`, one owner. Required for a connector that acts as "
            "the GitHub App: its token reaches only these."
        ),
    )
    permissions: dict[str, Literal["read", "write"]] | None = Field(
        default=None,
        max_length=len(GRANTABLE),
        description=(
            "Further permissions for a GitHub App token, beyond `contents` "
            '(and `pull_requests` to write), e.g. `{"issues": "write"}`. '
            f"Only {', '.join(f'`{one}`' for one in sorted(GRANTABLE))}; "
            "`write` needs `access: write`. Refused with "
            "`GIT_CREDENTIALS_PERMISSION_NOT_GRANTED` when the installation "
            "has not granted the App that permission. Ignored for a connector "
            "that runs as a person's account, whose token cannot be narrowed."
        ),
    )

    @model_validator(mode="after")
    def _grantable(self) -> GitCredentialsRequest:
        try:
            refuse_ungrantable(self.permissions, access=self.access)
        except DomainError as refused:
            raise ValueError(refused.message) from refused
        return self


async def git_credential_for(
    request: Request,
    uow_factory: UowFactory,
    machine: Machine,
    asked: GitCredentialsRequest,
) -> tuple[GitCredentialsSpec, GitCredential]:
    """What the process asked for and the credential its caller gets for it,
    decided as that caller in the machine's pod (or the caller's own, on a
    machine of a person's)."""
    caller = request.state.machine_caller
    if caller.kind is CallerKind.APP:
        # Its page reads what the process prints, so a credential here is one
        # handed to the page -- which ``pod_git_credential_controller`` refuses.
        raise MachineGitCredentialsRefused(
            "an app's page cannot be given one. Run git from an agent or a "
            "function of the pod.",
            code="GIT_CREDENTIALS_NOT_FOR_APPS",
            status_code=403,
        )
    pod_id = machine.pod_id or caller.pod_id
    if pod_id is None:
        raise MachineGitCredentialsRefused(
            "a pod connector is named in a pod, and this call has none. Start "
            "it on a pod machine, or from a run in the pod.",
            code="GIT_CREDENTIALS_POD_REQUIRED",
            status_code=422,
        )
    spec = GitCredentialsSpec(
        connector=asked.connector,
        access=asked.access,
        pod_id=pod_id,
        repositories=tuple(asked.repositories or ()),
        permissions=dict(asked.permissions or {}),
        # Anything others may use is shared: a pod machine, or a connected
        # one its owner shared into a pod.
        pod_machine=machine.pod_id is not None
        or machine.visibility is MachineVisibility.POD,
        principal=_principal(request, caller.user_id),
    )

    async def context_for(uow: SqlAlchemyUnitOfWork) -> Context:
        from app.core.authorization.dependencies import resolve_pod_context
        from app.core.authorization.function_run import NOBODY_USER_ID

        return await resolve_pod_context(
            session=uow.session,
            request=request,
            user_id=caller.user_id or NOBODY_USER_ID,
            pod_id=pod_id,
        )

    credential = await resolve_git_credential(
        uow_factory, spec, context_for=context_for, machine_id=machine.id
    )
    return spec, credential


def _principal(request: Request, user_id: UUID | None) -> GitPrincipal | None:
    """Who ``resolve_pod_context`` decides this request as, kept so a
    restart decides the same way. None for a function run's own token, which
    a restart cannot be minted as."""
    if user_id is None or getattr(request.state, "function_run_claims", None):
        return None
    delegation = getattr(request.state, "delegation_claims", None)
    if delegation is None:
        return GitPrincipal(user_id=user_id)
    return GitPrincipal(
        user_id=user_id,
        workload_type=str(delegation.actor_type.value),
        workload_id=delegation.actor_id,
        workload_name=delegation.actor_name,
        scope=tuple(delegation.scope),
        session_id=delegation.session_id,
    )


def claims_with_git(
    claims: TokenClaims | None, spec: GitCredentialsSpec | None
) -> TokenClaims | None:
    """The claims a service keeps, with the credential request on them so a
    restart asks for it again. None stays None: a service started with no
    Lemma token is restarted with no credential either."""
    if claims is None or spec is None:
        return claims
    return replace(claims, git_credentials=spec)


__all__ = ["GitCredentialsRequest", "claims_with_git", "git_credential_for"]
