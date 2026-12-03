"""A GitHub credential for one process started on a machine over HTTP.

A function, an SDK script or the CLI starting ``git clone`` on a machine asks
for it by naming a pod connector (``git_credentials``). Which credential that
is -- whose account, or an App token narrowed to some repositories -- is the
connectors module's rule (``contracts/git_credentials``), asked as the
caller. This module decides where it may go and puts it where only that
process looks.

Where it may go:

- a **pod machine** is one trust domain: every process there runs as the same
  user, so any member or any workload holding ``machine.use`` can read every
  other process's files. It takes only an App installation token -- narrowed
  to the repositories named, to read or write, and dead an hour after it was
  minted. A person's account token is refused there
  (``GIT_CREDENTIALS_ACCOUNT_ON_POD_MACHINE``): it reaches every repository
  the account does and lives as long as the account stays connected, which
  is why ``machine_process_credentials`` will not put a person's own Lemma
  token on a pod machine either;
- a person's **own machine** runs only what they start, so their account's
  token may go there.

How it is placed (``machine_credential_placement``):

- a directory of the process's own under ``/tmp`` (never the durable disk),
  ``0700``, holding ``0600`` files: git's credential file, the `gh` hosts
  file, a git config naming the first, and when the token expires. Each file
  is delivered as a secret (``deliver_secret``), so it is never readable at
  the default mode, and the token is in no argument list. The process's
  environment points git and `gh` at the files and carries no token itself,
  so an `env` in a log prints none;
- the directory goes when the process ends: its command runs under an
  ``EXIT`` trap, and ``TERM``/``HUP`` -- how a kill or a closed terminal ends
  it -- are turned into an exit so the trap runs;
- a ``SIGKILL``, an ``exec`` or a machine pause gets past the trap, so the
  backend removes what is left without waiting for anything else to start:
  when it lists the machine's processes and finds one with a credential
  stopped or gone (``MachineProcesses.list``), and when the machine starts or
  resumes (``sweep_credentials``, from ``machine_housekeeping``). Each new
  credentialed process also removes every directory whose token has expired.

How long it lasts: an App token for an hour, and nothing renews it in place.
A service started again after its machine paused gets one minted afresh, as
the same principal its first start was decided for (``GitPrincipal``, kept
with the service; the token never is). A process that needs git for longer
than an hour should start a fresh process for its git work, or be restarted;
the Lemma token beside it lives an hour too (``machine_process_credentials``).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from uuid import UUID


from app.core.authorization.context import Context
from app.core.authorization.current import reset_current_context, set_current_context
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.log.log import get_logger
from app.modules.connectors.contracts.git_app_permissions import (
    grantable_permissions,
)
from app.modules.connectors.contracts.git_credentials import (
    AppGitGrant,
    GitAccess,
    GitCredential,
    GitCredentialRefusal,
    git_credential_source,
    mint_app_git_credential,
)
from app.modules.workspace.domain.machine_errors import MachineGitCredentialsRefused

if TYPE_CHECKING:
    from app.modules.workspace.services.machine_services import ServiceDefinition

logger = get_logger(__name__)

UowFactory = Callable[[], AbstractAsyncContextManager[SqlAlchemyUnitOfWork]]
#: The caller's authorization context, built on the unit of work given.
ContextFor = Callable[[SqlAlchemyUnitOfWork], Awaitable[Context]]


@dataclass(frozen=True, slots=True)
class GitPrincipal:
    """Who a process's credential was decided as, at its first start.

    Kept with a service so its restart decides as the same principal -- not
    as the pinned pod-agent delegation its Lemma token is minted for, which
    can answer differently. ``workload_type`` None is the person themselves.
    """

    user_id: UUID
    workload_type: str | None = None
    workload_id: UUID | None = None
    workload_name: str | None = None
    scope: tuple[str, ...] | None = None
    session_id: str | None = None

    def to_json(self) -> dict[str, object]:
        return {
            "user_id": str(self.user_id),
            "workload_type": self.workload_type,
            "workload_id": str(self.workload_id) if self.workload_id else None,
            "workload_name": self.workload_name,
            "scope": list(self.scope) if self.scope is not None else None,
            "session_id": self.session_id,
        }

    @classmethod
    def from_json(cls, data: object) -> GitPrincipal | None:
        if not isinstance(data, dict):
            return None
        scope = data.get("scope")
        workload_id = data.get("workload_id")
        try:
            return cls(
                user_id=UUID(str(data["user_id"])),
                workload_type=str(data["workload_type"])
                if data.get("workload_type")
                else None,
                workload_id=UUID(str(workload_id)) if workload_id else None,
                workload_name=str(data["workload_name"])
                if data.get("workload_name")
                else None,
                scope=tuple(str(s) for s in scope) if isinstance(scope, list) else None,
                session_id=str(data["session_id"]) if data.get("session_id") else None,
            )
        except KeyError, ValueError:
            return None


@dataclass(frozen=True, slots=True)
class GitCredentialsSpec:
    """What a process asked for, and what its first start decided: kept with a
    service, so a restart asks again the same way."""

    connector: str
    access: GitAccess
    pod_id: UUID
    repositories: tuple[str, ...] = ()
    #: Whether the machine is a pod's: only an App token goes there.
    pod_machine: bool = True
    #: Who it was decided as; None when that cannot be rebuilt, and then a
    #: restart gets no credential rather than somebody else's.
    principal: GitPrincipal | None = None
    #: Further App token permissions asked for (``git_app_permissions``).
    permissions: Mapping[str, str] = field(default_factory=dict)

    def to_json(self) -> dict[str, object]:
        return {
            "connector": self.connector,
            "access": self.access,
            "pod_id": str(self.pod_id),
            "repositories": list(self.repositories),
            "pod_machine": self.pod_machine,
            "principal": self.principal.to_json() if self.principal else None,
            "permissions": dict(self.permissions),
        }

    @classmethod
    def from_json(cls, data: object) -> GitCredentialsSpec | None:
        if not isinstance(data, dict):
            return None
        repositories = data.get("repositories")
        access = "write" if data.get("access") == "write" else "read"
        permissions = data.get("permissions")
        try:
            return cls(
                connector=str(data["connector"]),
                access=access,
                pod_id=UUID(str(data["pod_id"])),
                repositories=tuple(str(r) for r in repositories)
                if isinstance(repositories, list)
                else (),
                # Unknown reads as the stricter answer.
                pod_machine=data.get("pod_machine") is not False,
                principal=GitPrincipal.from_json(data.get("principal")),
                # Checked again on the way back in: nothing kept with a
                # service can widen the token its restart is minted.
                permissions=grantable_permissions(
                    permissions if isinstance(permissions, dict) else None,
                    access=access,
                ),
            )
        except KeyError, ValueError:
            return None


def _refuse_an_account_on_a_pod_machine(
    spec: GitCredentialsSpec,
) -> GitCredentialRefusal:
    return GitCredentialRefusal(
        code="GIT_CREDENTIALS_ACCOUNT_ON_POD_MACHINE",
        status_code=403,
        message=(
            f"'{spec.connector}' runs as a person's GitHub account, and a pod "
            "machine is shared: any member, or any agent or function that may "
            "use the machine, could read the token there, and it reaches every "
            "repository the account does. Name a connector that acts as the "
            "organization's GitHub App (its token reaches only the "
            "repositories you name and lasts an hour), or start this on your "
            "own machine."
        ),
    )


async def resolve_git_credential(
    uow_factory: UowFactory,
    spec: GitCredentialsSpec,
    *,
    context_for: ContextFor,
    machine_id: UUID,
    source: Callable[..., Awaitable[object]] | None = None,
    mint: Callable[[AppGitGrant], Awaitable[GitCredential | GitCredentialRefusal]]
    | None = None,
) -> GitCredential:
    """The credential ``spec`` names, decided as the caller ``context_for``
    builds; refused as ``MachineGitCredentialsRefused``.

    An account's token is refused on a pod machine whatever the connector's
    rule said. An App token is minted after the unit of work closes: it is a
    call to GitHub, and no pooled connection is held across one.
    """
    async with uow_factory() as uow:
        ctx = await context_for(uow)
        token = set_current_context(ctx)
        try:
            found = await (source or git_credential_source)(
                uow,
                ctx,
                pod_id=spec.pod_id,
                slug=spec.connector,
                access=spec.access,
                repositories=spec.repositories,
                permissions=spec.permissions,
            )
        finally:
            reset_current_context(token)
    if isinstance(found, GitCredential) and spec.pod_machine:
        found = _refuse_an_account_on_a_pod_machine(spec)
    if isinstance(found, AppGitGrant):
        found = await (mint or mint_app_git_credential)(found)
    if isinstance(found, GitCredential):
        logger.info(
            "workspace.machine_git_credentials.issued",
            sandbox_id=str(machine_id),
            pod_connector=spec.connector,
            access=spec.access,
            repository_count=len(spec.repositories),
            app_token=found.login is None and found.installation_id is not None,
        )
        return found
    refusal = (
        found
        if isinstance(found, GitCredentialRefusal)
        else GitCredentialRefusal(
            code="GIT_CREDENTIALS_UNAVAILABLE",
            message=(
                f"the account behind '{spec.connector}' has no token to give. "
                "Reconnect it."
            ),
        )
    )
    logger.info(
        "workspace.machine_git_credentials.refused",
        sandbox_id=str(machine_id),
        pod_connector=spec.connector,
        access=spec.access,
        error_code=refusal.code,
    )
    raise MachineGitCredentialsRefused(
        refusal.message,
        code=refusal.code,
        status_code=refusal.status_code,
        connect_url=refusal.connect_url,
    )


def context_for_principal(principal: GitPrincipal, *, pod_id: UUID) -> ContextFor:
    """The context ``principal`` had at a process's first start, rebuilt for
    a restart, where there is no request to read it from."""

    async def build(uow: SqlAlchemyUnitOfWork) -> Context:
        from app.core.authorization.delegation import (
            DEFAULT_POD_AGENT_NAME,
            is_pod_default_agent,
        )
        from app.core.authorization.factory import create_authorization_data_service

        authorization = create_authorization_data_service(uow)
        if principal.workload_type is None:
            return await authorization.build_user_context(
                user_id=principal.user_id, pod_id=pod_id
            )
        workload_id = principal.workload_id or pod_id
        return await authorization.build_delegated_workload_context(
            user_id=principal.user_id,
            principal_type=principal.workload_type,
            principal_id=workload_id,
            pod_id=pod_id,
            # As ``is_default_pod_agent_claims`` reads a request's token: the
            # id and the name both say so.
            is_default_pod_agent=principal.workload_type.lower() == "agent"
            and is_pod_default_agent(workload_id, pod_id=pod_id)
            and principal.workload_name in {None, DEFAULT_POD_AGENT_NAME},
            delegation_scope=frozenset(principal.scope)
            if principal.scope is not None
            else None,
            delegation_session_id=principal.session_id,
            delegation_actor_name=principal.workload_name,
        )

    return build


async def restart_git_credential(
    machine_id: UUID, definition: ServiceDefinition
) -> GitCredential | None:
    """The GitHub credential a restarted service asked for at its first
    start, decided again as the principal that start decided it as -- a
    fresh token is a fresh grant, and a pod machine still takes no account.

    Refused now (the connector changed, the account was withdrawn, the
    starter lost access), or never decided as anybody a restart can be: the
    service still starts, without one, and its git fails with its own auth
    error the way it would without the request.
    """
    from app.core.api.dependencies import get_uow_factory

    claims = definition.claims
    spec = claims.git_credentials if claims is not None else None
    if spec is None:
        return None
    if spec.principal is None:
        logger.warning(
            "workspace.machine_processes.service_git_credentials_refused.degraded",
            sandbox_id=str(machine_id),
            service_name=definition.name,
            error_code="GIT_CREDENTIALS_PRINCIPAL_UNKNOWN",
        )
        return None
    try:
        return await resolve_git_credential(
            get_uow_factory(),
            spec,
            context_for=context_for_principal(spec.principal, pod_id=spec.pod_id),
            machine_id=machine_id,
        )
    except MachineGitCredentialsRefused as refused:
        logger.warning(
            "workspace.machine_processes.service_git_credentials_refused.degraded",
            sandbox_id=str(machine_id),
            service_name=definition.name,
            error_code=refused.code,
        )
        return None


__all__ = [
    "GitCredentialsSpec",
    "GitPrincipal",
    "context_for_principal",
    "resolve_git_credential",
    "restart_git_credential",
]
