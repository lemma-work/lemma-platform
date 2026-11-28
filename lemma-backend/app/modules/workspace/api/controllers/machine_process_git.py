"""``git_credentials`` on a process start: the request, and its caller's answer.

The rule is the connectors module's (``contracts/git_credentials``) and the
placing is ``machine_git_credentials``'s; this reads the request -- who is
asking, in which pod -- and hands both what they need.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Literal

from fastapi import Request
from pydantic import BaseModel, Field

from app.core.authorization.context import Context
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.connectors.contracts.git_credentials import GitCredential
from app.modules.workspace.domain.machine import Machine
from app.modules.workspace.domain.machine_access import CallerKind
from app.modules.workspace.domain.machine_errors import (
    MachineAccessDenied,
    MachineGitCredentialsRefused,
)
from app.modules.workspace.services.machine_git_credentials import (
    GitCredentialsSpec,
    UowFactory,
    resolve_git_credential,
)
from app.modules.workspace.services.machine_services import TokenClaims


class GitCredentialsRequest(BaseModel):
    connector: str = Field(
        min_length=1,
        max_length=64,
        description="The pod connector whose GitHub account or App `git` and `gh` use, e.g. `github`.",
    )
    access: Literal["read", "write"] = Field(
        default="read",
        description=(
            "`read` needs `connector.read` and, for a connector that acts as "
            "the organization's GitHub App, gets a token that can only read. "
            "A connector that runs as a person's account always needs "
            "`connector.use`: its token cannot be narrowed."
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
        # As ``process_env_for`` refuses its process: an app's page starts
        # nothing on a machine, so it is given no credential to start with.
        raise MachineAccessDenied(
            "this machine", "start a process from an app's page on"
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
