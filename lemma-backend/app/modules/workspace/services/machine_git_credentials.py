"""A GitHub credential for one process started on a machine over HTTP.

A function, an SDK script or the CLI starting ``git clone`` on a pod machine
asks for it by naming a pod connector (``git_credentials``). Which credential
that is -- whose account, or an App token narrowed to some repositories -- is
the connectors module's rule (``contracts/git_credentials``), asked as the
caller. This module puts the answer where only that process looks:

- a directory of the process's own under ``/tmp`` (never the durable disk),
  holding git's credential file, the `gh` hosts file and a git config naming
  the first; the process's environment points git and `gh` at them, and
  carries no token itself, so an `env` in a log prints none;
- the directory is removed when the process ends: its command runs under an
  ``EXIT`` trap, and ``TERM``/``HUP`` -- how a kill or a closed terminal ends
  it -- are turned into an exit so the trap runs. A ``SIGKILL`` or an
  ``exec`` gets past both, so each new one also sweeps directories older than
  any credential lives;
- a service started again after its machine paused gets a credential minted
  afresh for the same request, decided again as its starter. The request is
  kept with the service; the token never is.

A pod machine is one trust domain: every process there runs as the same user
and can read every other's files until they are gone. That is why the token
is short-lived, read-only unless asked otherwise, and removed on exit.
"""

from __future__ import annotations

import shlex
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Protocol
from uuid import UUID

from app.core.authorization.context import Context
from app.core.authorization.current import reset_current_context, set_current_context
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.log.log import get_logger
from app.modules.connectors.contracts.git_credentials import (
    GH_HOSTS_NAME,
    AppGitGrant,
    GitAccess,
    GitCredential,
    GitCredentialRefusal,
    gh_hosts,
    git_credential_source,
    git_credential_store,
    gitconfig,
    mint_app_git_credential,
)
from app.modules.workspace.domain.machine_errors import MachineGitCredentialsRefused

if TYPE_CHECKING:
    from app.modules.workspace.services.machine_processes import StartProcess
    from app.modules.workspace.services.machine_services import ServiceDefinition

logger = get_logger(__name__)

#: The parent of every process's credential directory.
PROCESS_CREDENTIALS_ROOT = "/tmp/lemma-proc"
#: Past this, a directory's credential is dead whatever it was: a GitHub App's
#: user token lives eight hours and an installation token one. Its process,
#: if still running, falls back to whatever git config the machine has.
_STALE_MINUTES = 9 * 60


class FileWriter(Protocol):
    """The machine runtime's file API, as far as placing a credential needs."""

    async def write_file(
        self, logical_id: UUID, path: str, data: bytes, *, deadline_at: datetime
    ) -> object: ...


UowFactory = Callable[[], AbstractAsyncContextManager[SqlAlchemyUnitOfWork]]
#: The caller's authorization context, built on the unit of work given.
ContextFor = Callable[[SqlAlchemyUnitOfWork], Awaitable[Context]]


@dataclass(frozen=True, slots=True)
class GitCredentialsSpec:
    """What a process asked for: kept with a service, so a restart asks again."""

    connector: str
    access: GitAccess
    pod_id: UUID
    repositories: tuple[str, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "connector": self.connector,
            "access": self.access,
            "pod_id": str(self.pod_id),
            "repositories": list(self.repositories),
        }

    @classmethod
    def from_json(cls, data: object) -> GitCredentialsSpec | None:
        if not isinstance(data, dict):
            return None
        repositories = data.get("repositories")
        access = data.get("access")
        try:
            return cls(
                connector=str(data["connector"]),
                access="write" if access == "write" else "read",
                pod_id=UUID(str(data["pod_id"])),
                repositories=tuple(str(r) for r in repositories)
                if isinstance(repositories, list)
                else (),
            )
        except KeyError, ValueError:
            return None


def process_credentials_dir(process_id: str) -> str:
    """The directory of one process's credential. Its id is a UUID we made,
    so it is a safe path segment as it is."""
    return f"{PROCESS_CREDENTIALS_ROOT}/{UUID(process_id)}"


def credential_files(credential: GitCredential, directory: str) -> dict[str, bytes]:
    """What is written into ``directory``: the token appears in two files and
    nowhere else."""
    credentials_path = f"{directory}/git-credentials"
    return {
        credentials_path: git_credential_store(credential).encode(),
        f"{directory}/gh/{GH_HOSTS_NAME}": gh_hosts(credential).encode(),
        f"{directory}/gitconfig": gitconfig(credential, credentials_path).encode(),
    }


def process_git_env(directory: str) -> dict[str, str]:
    """What the process's environment carries so git and `gh` read its files.

    git includes its file from the command-line scope, read last, rather than
    replacing ``~/.gitconfig`` through ``GIT_CONFIG_GLOBAL``: the person's own
    settings stay, and an App token -- which has no commit identity -- still
    commits as whoever the machine's config names. As the agent sessions do
    (``workspace/contracts/session_config``).
    """
    return {
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "include.path",
        "GIT_CONFIG_VALUE_0": f"{directory}/gitconfig",
        "GH_CONFIG_DIR": f"{directory}/gh",
    }


def guarded_command(command: str, directory: str) -> str:
    """``command``, run so that ``directory`` goes when it ends.

    One shell script: the traps are set before the command, so an ``exit``
    in it still runs them, and a multi-line command is not the shell's last
    simple command, so bash does not ``exec`` it away from its trap. The
    sweep is in a subshell, so a failed one never fails the command.
    """
    quoted = shlex.quote(directory)
    root = shlex.quote(PROCESS_CREDENTIALS_ROOT)
    return "\n".join(
        [
            f"trap 'rm -rf -- {quoted}' EXIT",
            "trap 'exit 143' TERM",
            "trap 'exit 129' HUP",
            f"chmod -R go-rwx -- {quoted} 2>/dev/null",
            (
                f"(find {root} -mindepth 1 -maxdepth 1 -type d "
                f"-mmin +{_STALE_MINUTES} -exec rm -rf {{}} + 2>/dev/null || true)"
            ),
            command,
        ]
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

    An App token is minted after the unit of work closes: it is a call to
    GitHub, and no pooled connection is held across one.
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
            )
        finally:
            reset_current_context(token)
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


def context_from_claims(
    claims_user_id: UUID,
    *,
    pod_id: UUID,
    workload_type: str | None,
    workload_id: UUID | None,
    workload_name: str | None,
    scope: tuple[str, ...] | None,
    session_id: str | None,
) -> ContextFor:
    """The context a service's starter had, rebuilt from what was kept of it
    -- for a restart, where there is no request to read it from. The same
    principal the restart's Lemma token is minted for."""

    async def build(uow: SqlAlchemyUnitOfWork) -> Context:
        from app.core.authorization.delegation import is_pod_default_agent
        from app.core.authorization.factory import create_authorization_data_service

        authorization = create_authorization_data_service(uow)
        if workload_type is None:
            return await authorization.build_user_context(
                user_id=claims_user_id, pod_id=pod_id
            )
        return await authorization.build_delegated_workload_context(
            user_id=claims_user_id,
            principal_type=workload_type,
            principal_id=workload_id or pod_id,
            pod_id=pod_id,
            is_default_pod_agent=workload_type.lower() == "agent"
            and is_pod_default_agent(workload_id, pod_id=pod_id),
            delegation_scope=frozenset(scope) if scope is not None else None,
            delegation_session_id=session_id,
            delegation_actor_name=workload_name,
        )

    return build


async def place_git_credential(
    client: FileWriter, machine_id: UUID, process_id: str, request: StartProcess
) -> tuple[str, dict[str, str]]:
    """The request's credential written, and the command and environment
    that use it and then remove it. Written through the runtime's file API,
    so the token is in no argument list and no environment."""
    directory = process_credentials_dir(process_id)
    credential = request.git_credential
    if credential is None:
        return request.command, {}
    for path, data in credential_files(credential, directory).items():
        await client.write_file(
            machine_id,
            path,
            data,
            deadline_at=datetime.now(timezone.utc) + timedelta(seconds=30),
        )
    return guarded_command(request.command, directory), process_git_env(directory)


async def restart_git_credential(
    machine_id: UUID, definition: ServiceDefinition
) -> GitCredential | None:
    """The GitHub credential a restarted service asked for at its first
    start, decided again as its starter -- a fresh token is a fresh grant.

    Refused now (the connector changed, the account was withdrawn, the
    starter lost access): the service still starts, without one, and its
    git fails with its own auth error the way it would without the request.
    """
    from app.core.api.dependencies import get_uow_factory

    claims = definition.claims
    spec = claims.git_credentials if claims is not None else None
    if claims is None or spec is None:
        return None
    try:
        return await resolve_git_credential(
            get_uow_factory(),
            spec,
            context_for=context_from_claims(
                claims.user_id,
                pod_id=claims.pod_id or spec.pod_id,
                workload_type=claims.workload_type,
                workload_id=claims.workload_id,
                workload_name=claims.workload_name,
                scope=claims.scope,
                session_id=claims.session_id,
            ),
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
    "PROCESS_CREDENTIALS_ROOT",
    "GitCredentialsSpec",
    "context_from_claims",
    "credential_files",
    "guarded_command",
    "place_git_credential",
    "process_credentials_dir",
    "process_git_env",
    "resolve_git_credential",
    "restart_git_credential",
]
