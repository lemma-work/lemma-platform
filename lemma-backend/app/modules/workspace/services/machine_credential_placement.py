"""Where a process's GitHub credential is put on its machine, and its removal.

Which credential a process gets, and whether it may go on that machine, is
``machine_git_credentials``'s. This places what was decided: a directory of
the process's own under ``/tmp``, ``0700``, of ``0600`` files delivered as
secrets, removed by the process's own ``EXIT`` trap -- and, for a process
killed past its trap, by the backend (``remove_credentials``,
``sweep_credentials``).
"""

from __future__ import annotations

import shlex
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Protocol
from uuid import UUID

import httpx
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.core.domain.errors import DomainError
from app.core.log.log import get_logger
from app.modules.connectors.contracts.git_credentials import (
    GH_HOSTS_NAME,
    GitCredential,
    gh_hosts,
    git_credential_store,
    gitconfig,
)
from sandbox_runtime.protocol import FileKind, FileStat

if TYPE_CHECKING:
    from app.modules.workspace.services.machine_processes import StartProcess

logger = get_logger(__name__)

#: Where every process's credential directory lives: directly under ``/tmp``,
#: which exists on every fabric -- Docker delivers a secret's directory one
#: level under an existing one.
CREDENTIALS_PARENT = "/tmp"
_DIRECTORY_PREFIX = "lemma-proc-"
#: Each process's directory starts with this, followed by its process id.
PROCESS_CREDENTIALS_PREFIX = f"{CREDENTIALS_PARENT}/{_DIRECTORY_PREFIX}"
#: When the directory's token stops working, as Unix seconds; absent for a
#: token GitHub gave no expiry for.
EXPIRES_NAME = "expires-at"
#: A sweep leaves a directory this young alone: its process may be being
#: started right now, its files delivered and its start not yet reported.
_SWEEP_GRACE = timedelta(minutes=2)
_FILE_DEADLINE = timedelta(seconds=30)
#: What removing or listing a credential directory can fail with, left for the
#: next sweep rather than raised: the machine, its provider or its runtime
#: refusing or unreachable (all ``RuntimeError``s), the sandbox row or Redis
#: unreadable, the transport failing.
_FILE_FAILURES: tuple[type[BaseException], ...] = (
    RuntimeError,
    DomainError,
    RedisError,
    SQLAlchemyError,
    httpx.HTTPError,
    OSError,
    TimeoutError,
    ValueError,
    LookupError,
)


class CredentialFiles(Protocol):
    """The machine runtime's file API, as far as placing a credential and
    clearing it away needs."""

    async def deliver_secret(
        self, logical_id: UUID, path: str, value: bytes, *, deadline_at: datetime
    ) -> None: ...

    async def delete_file(
        self,
        logical_id: UUID,
        path: str,
        *,
        deadline_at: datetime,
        recursive: bool = False,
    ) -> None: ...

    async def list_files(
        self, logical_id: UUID, path: str, *, deadline_at: datetime
    ) -> tuple[FileStat, ...]: ...


def process_credentials_dir(process_id: str) -> str:
    """The directory of one process's credential. Its id is a UUID we made,
    so it is a safe path segment as it is."""
    return f"{PROCESS_CREDENTIALS_PREFIX}{UUID(process_id)}"


def _process_of(path: str) -> str | None:
    """The process a credential directory belongs to, or None for anything
    else under ``/tmp``."""
    name = path.rstrip("/").rpartition("/")[2]
    if not name.startswith(_DIRECTORY_PREFIX):
        return None
    try:
        return str(UUID(name.removeprefix(_DIRECTORY_PREFIX)))
    except ValueError:
        return None


def credential_files(credential: GitCredential, directory: str) -> dict[str, bytes]:
    """What is written into ``directory``: the token appears in two files and
    nowhere else."""
    credentials_path = f"{directory}/git-credentials"
    files = {
        f"{directory}/gitconfig": gitconfig(credential, credentials_path).encode(),
        f"{directory}/{GH_HOSTS_NAME}": gh_hosts(credential).encode(),
        credentials_path: git_credential_store(credential).encode(),
    }
    if credential.expires_at is not None:
        files[f"{directory}/{EXPIRES_NAME}"] = (
            f"{int(credential.expires_at.timestamp())}\n".encode()
        )
    return files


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
        "GH_CONFIG_DIR": directory,
    }


def guarded_command(
    command: str, directory: str, *, expired_under: str = PROCESS_CREDENTIALS_PREFIX
) -> str:
    """``command``, run so that ``directory`` goes when it ends.

    One shell script: the traps are set before the command, so an ``exit``
    in it still runs them, and a multi-line command is not the shell's last
    simple command, so bash does not ``exec`` it away from its trap. The
    sweep removes every directory whose token has expired -- dead, whoever's
    it was -- and is in a subshell, so a failed one never fails the command.
    ``expired_under`` is where it looks; only a test points it elsewhere.
    """
    quoted = shlex.quote(directory)
    pattern = f"{shlex.quote(expired_under)}*"
    return "\n".join(
        [
            f"trap 'rm -rf -- {quoted}' EXIT",
            "trap 'exit 143' TERM",
            "trap 'exit 129' HUP",
            # Delivered 0700/0600 already; this is for a fabric that did not.
            f"chmod -R go-rwx -- {quoted} 2>/dev/null",
            (
                "(now=$(date +%s); "
                f"for d in {pattern}; do "
                f'e=$(cat "$d/{EXPIRES_NAME}" 2>/dev/null) || continue; '
                '[ "$e" -lt "$now" ] && rm -rf -- "$d"; '
                "done) 2>/dev/null || true"
            ),
            command,
        ]
    )


async def place_git_credential(
    client: CredentialFiles, machine_id: UUID, process_id: str, request: StartProcess
) -> tuple[str, dict[str, str]]:
    """The request's credential delivered, and the command and environment
    that use it and then remove it. Delivered as secrets -- ``0600`` under a
    ``0700`` directory from the first byte -- so the token is in no argument
    list, no environment and no file anyone else could read. A delivery that
    fails takes what was already written with it."""
    directory = process_credentials_dir(process_id)
    credential = request.git_credential
    if credential is None:
        return request.command, {}
    delivered = False
    try:
        for path, data in credential_files(credential, directory).items():
            await client.deliver_secret(
                machine_id,
                path,
                data,
                deadline_at=datetime.now(timezone.utc) + _FILE_DEADLINE,
            )
        delivered = True
    finally:
        # Whatever stopped the delivery propagates; what it had written goes.
        if not delivered:
            await remove_credentials(client, machine_id, process_id)
    return guarded_command(request.command, directory), process_git_env(directory)


async def remove_credentials(
    client: CredentialFiles, machine_id: UUID, process_id: str
) -> bool:
    """One process's credential directory removed; False when that failed,
    which is logged and left for the next sweep rather than raised -- the
    caller is already cleaning up after something else."""
    try:
        await client.delete_file(
            machine_id,
            process_credentials_dir(process_id),
            recursive=True,
            deadline_at=datetime.now(timezone.utc) + _FILE_DEADLINE,
        )
    except _FILE_FAILURES as exc:
        logger.warning(
            "workspace.machine_git_credentials.removal_failed.degraded",
            sandbox_id=str(machine_id),
            error_type=type(exc).__name__,
            exc_info=True,
        )
        return False
    return True


async def sweep_credentials(
    client: CredentialFiles,
    machine_id: UUID,
    *,
    running: set[str],
    now: datetime | None = None,
) -> int:
    """Every credential directory on the machine whose process is not in
    ``running`` removed, and how many were. Run when the machine starts or
    resumes: a pause ends every process without its trap, and nothing else
    may start on it for days."""
    now = now or datetime.now(timezone.utc)
    try:
        entries = await client.list_files(
            machine_id, CREDENTIALS_PARENT, deadline_at=now + _FILE_DEADLINE
        )
    except _FILE_FAILURES as exc:
        logger.warning(
            "workspace.machine_git_credentials.removal_failed.degraded",
            sandbox_id=str(machine_id),
            error_type=type(exc).__name__,
            exc_info=True,
        )
        return 0
    removed = 0
    for entry in entries:
        process_id = _process_of(entry.path)
        if (
            process_id is None
            or entry.kind is not FileKind.DIRECTORY
            or process_id in running
            or now - entry.modified_at < _SWEEP_GRACE
        ):
            continue
        if await remove_credentials(client, machine_id, process_id):
            removed += 1
    if removed:
        logger.info(
            "workspace.machine_git_credentials.swept",
            sandbox_id=str(machine_id),
            removed_count=removed,
        )
    return removed


__all__ = [
    "CREDENTIALS_PARENT",
    "EXPIRES_NAME",
    "PROCESS_CREDENTIALS_PREFIX",
    "CredentialFiles",
    "credential_files",
    "guarded_command",
    "place_git_credential",
    "process_credentials_dir",
    "process_git_env",
    "remove_credentials",
    "sweep_credentials",
]
