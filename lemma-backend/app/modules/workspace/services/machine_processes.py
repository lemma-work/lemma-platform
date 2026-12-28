"""Processes on a machine, as the API, the Processes dock and run cleanup see them.

The sandbox runtime knows what is running and nothing else: not the command a
person typed, not which agent run started it, not that it is a service meant to
outlive that run. Those are kept in Redis, one hash per machine keyed by
process id (`machine_process_registry`), and joined with what the runtime reports. A process the runtime no
longer lists is gone and its entry is dropped on the next read. A service's
definition -- what it takes to start it again -- is durable, in Postgres
(`machine_services`); Redis only says which process is running it now, and
holds no environment variable of anybody's.

Three kinds of process, by what ends them:

- an ordinary one ends when it exits, is killed, or reaches the lifetime cap;
- one tagged with a ``run_id`` is also killed when that run ends, so a pod
  machine shared by many runs does not fill with their leftovers;
- a **service** is exempt from both: not killed at run end, restarted when
  its machine resumes (``restart: on-resume``) with a freshly minted token,
  and kept to its own idle ceiling rather than the process lifetime cap.

Any may carry a GitHub credential, gone when it ends (``machine_credential_placement``):
by its own trap, or -- killed past it -- when this lists the machine and finds
it stopped, or when the machine starts again (``sweep_credentials``).
"""

from __future__ import annotations

from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable
from uuid import UUID, uuid4

from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.core.log.log import get_logger
from app.modules.connectors.contracts.git_credentials import GitCredential
from app.modules.workspace.config import workspace_settings
from app.modules.workspace.domain.machine_errors import (
    MachineAccessDenied,
    MachineConflict,
)
from app.modules.workspace.process_output import has_stopped
from app.modules.workspace.services.host_environment import with_host_addresses
from app.modules.workspace.services.my_machine import my_machine_is_this_mac
from app.modules.workspace.services.machine_process_registry import (
    MachineProcessRegistry,
    ProcessRecord,
    ProcessView,
)
from app.modules.workspace.services.machine_credential_placement import (
    CredentialFiles,
    place_git_credential,
    remove_credentials,
    sweep_credentials,
)
from app.modules.workspace.services.machine_git_credentials import (
    restart_git_credential,
)
from app.modules.workspace.providers.runtime_client import WorkspaceRuntimeError
from app.modules.workspace.services.machine_services import (
    MAX_SERVICES,
    MachineServices,
    ServiceDefinition,
    TokenClaims,
    mint_env,
)
from sandbox_runtime.errors import SandboxError
from sandbox_runtime.protocol import (
    EnvironmentVariable,
    ProcessOutputSnapshot,
    ProcessState,
    TerminalSize,
)

logger = get_logger(__name__)

#: What one service's restart can fail with without stopping the rest: the
#: machine or its runtime refusing, a mint or a decision that could not be
#: read, Redis or the database blinking.
_RESTART_FAILURES: tuple[type[BaseException], ...] = (
    SandboxError,
    WorkspaceRuntimeError,
    MachineConflict,
    MachineAccessDenied,
    RedisError,
    SQLAlchemyError,
    OSError,
    ValueError,
    LookupError,
    RuntimeError,
    TimeoutError,
)
#: A service process's hard deadline. What actually bounds a service is its
#: idle ceiling (`MACHINE_SERVICE_IDLE_SECONDS`): past it, it no longer keeps
#: its machine busy, the machine is released and the service comes back with it.
SERVICE_LIFETIME = timedelta(days=30)


@dataclass(frozen=True, slots=True)
class StartProcess:
    command: str
    cwd: str
    env: dict[str, str] = field(default_factory=dict)
    tty: TerminalSize | None = None
    timeout_seconds: int | None = None
    service: str | None = None
    restart_on_resume: bool = False
    run_id: str | None = None
    started_by: UUID | None = None
    #: What the process's token was minted for. Kept with a service, so a
    #: restart mints the same reach afresh.
    claims: TokenClaims | None = None
    #: The kept service this brings back, started only if it still is.
    restarts: ServiceDefinition | None = None
    #: Written into a directory of the process's own; never kept.
    git_credential: GitCredential | None = field(default=None, repr=False)


def _started_on(machine_id: UUID) -> dict[str, str]:
    """The Mac the calling run pinned this host sandbox to, for the record."""
    from app.modules.workspace.domain.host_execution import pinned_host_for

    pin = pinned_host_for(machine_id)
    if pin is None:
        return {}
    return {"host_id": str(pin.host_id), "host_root": pin.root}


def _on_its_host(
    machine_id: UUID, record: ProcessRecord | None
) -> AbstractContextManager[None]:
    """Route an operation on ``record`` to the Mac it was started on: a later
    run of the conversation may have chosen another."""
    from app.modules.workspace.domain.host_execution import (
        RunHostPin,
        run_pinned_host,
    )

    if record is None or record.host_id is None:
        return nullcontext()
    return run_pinned_host(
        RunHostPin(
            sandbox_id=machine_id,
            host_id=UUID(record.host_id),
            root=record.host_root or "",
        )
    )


class MachineProcesses:
    """Starting, reading and ending processes on one machine."""

    def __init__(
        self,
        registry: MachineProcessRegistry | None = None,
        *,
        services: MachineServices | None = None,
    ) -> None:
        self._registry = registry or MachineProcessRegistry()
        self._services_store = services

    @property
    def services(self) -> MachineServices:
        if self._services_store is None:
            self._services_store = MachineServices()
        return self._services_store

    @property
    def registry(self) -> MachineProcessRegistry:
        return self._registry

    def _client(self):
        from app.modules.workspace.services.sandbox_composition import (
            build_local_client,
        )

        return build_local_client()

    async def start_process(
        self, machine_id: UUID, request: StartProcess, *, base_env: dict[str, str]
    ) -> ProcessRecord:
        if not request.service:
            return await self._start(machine_id, request, base_env=base_env)
        token = str(uuid4())
        if not await self._registry.claim_start(machine_id, request.service, token):
            raise MachineConflict(
                f"A service named {request.service!r} is being started already.",
                code="MACHINE_SERVICE_RUNNING",
            )
        try:
            if request.restarts is not None:
                await self.services.require_kept(request.restarts)
            await self._refuse_a_second(machine_id, request.service)
            await self._refuse_past_the_limit(machine_id, request.service)
            return await self._start(machine_id, request, base_env=base_env)
        finally:
            await self._registry.release_start(machine_id, request.service, token)

    async def _start(
        self, machine_id: UUID, request: StartProcess, *, base_env: dict[str, str]
    ) -> ProcessRecord:
        from sandbox_runtime.protocol import WorkloadKind

        operation_id = uuid4()
        now = datetime.now(timezone.utc)
        lifetime = (
            SERVICE_LIFETIME
            if request.service
            else timedelta(
                seconds=min(
                    request.timeout_seconds
                    or workspace_settings.process_max_lifetime_seconds,
                    workspace_settings.process_max_lifetime_seconds,
                )
            )
        )
        client = self._client()
        # A GitHub credential's variables after the caller's: they asked for it.
        shell_command, git_env = await place_git_credential(
            client, machine_id, str(operation_id), request
        )
        if my_machine_is_this_mac():
            # Only My machine runs with the VM off, and it is the Mac: the
            # callback addresses are ones only the VM's containers resolve.
            base_env = with_host_addresses(base_env)
        environment = tuple(
            EnvironmentVariable(name=name, value=value)
            for name, value in {**base_env, **request.env, **git_env}.items()
        )
        started = False
        try:
            await client.start_process(
                WorkloadKind.WORKSPACE,
                machine_id,
                operation_id=operation_id,
                deadline_at=now + lifetime,
                cwd=request.cwd,
                shell_command=shell_command,
                environment=environment,
                tty=request.tty,
            )
            started = True
        finally:
            # Nothing started, so no trap will remove what was delivered; the
            # failure itself propagates.
            if git_env and not started:
                await remove_credentials(client, machine_id, str(operation_id))
        record = ProcessRecord(
            process_id=str(operation_id),
            command=request.command,
            cwd=request.cwd,
            started_at=now.isoformat(),
            started_by=str(request.started_by) if request.started_by else None,
            app_id=request.claims.app_id if request.claims else None,
            tty=request.tty is not None,
            run_id=request.run_id,
            service=request.service,
            restart_on_resume=request.restart_on_resume,
            git_credentials=bool(git_env),
            **_started_on(machine_id),
        )
        await self._registry.put(machine_id, record)
        if request.service:
            await self.services.record(
                machine_id,
                name=request.service,
                command=request.command,
                cwd=request.cwd,
                env=dict(request.env),
                claims=request.claims,
                started_by=request.started_by,
                restart_on_resume=request.restart_on_resume,
                process_id=record.process_id,
            )
        return record

    async def _refuse_a_second(self, machine_id: UUID, service: str) -> None:
        """A service is one process by its name, so a second is refused.

        Two `web` services both running left the Processes dock listing the
        same name twice, a restart-on-resume starting both, and nobody able to
        say which one a preview was pointing at. One paused under a resume
        (state unknown) is not running and does not count.
        """
        for view in await self.list(machine_id):
            if (
                view.record.service == service
                and view.state is not ProcessState.UNKNOWN
                and not has_stopped(view)
            ):
                raise MachineConflict(
                    f"A service named {service!r} is already running "
                    f"(process {view.record.process_id}). Stop it first.",
                    code="MACHINE_SERVICE_RUNNING",
                )

    async def _refuse_past_the_limit(self, machine_id: UUID, service: str) -> None:
        """A new name past ``MAX_SERVICES`` is refused, not kept: a definition
        past the limit was recorded and then never brought back."""
        if await self.services.others_kept(machine_id, service) >= MAX_SERVICES:
            raise MachineConflict(
                f"This machine already keeps {MAX_SERVICES} services. Stop one "
                "you no longer need, or reuse its name.",
                code="MACHINE_SERVICE_LIMIT",
            )

    async def forget_services(self, machine_id: UUID) -> None:
        """Every service of the machine forgotten, definitions and entries:
        the machine is gone or its disk was replaced, and a service is never
        started again on a life it was not started on."""
        await self.services.forget_all(machine_id)
        await self._registry.drop(
            machine_id,
            [
                record.process_id
                for record in await self._registry.all(machine_id)
                if record.service
            ],
        )

    async def list(self, machine_id: UUID) -> list[ProcessView]:
        """What is running, joined with what Lemma knows about each process.

        A process the registry knows and the runtime no longer lists finished
        while nobody looked; it is shown once as finished and then dropped.
        One that had a GitHub credential and has stopped, or gone, has its
        directory removed here (``_reap``): a ``SIGKILL`` or a pause ended it
        past its own trap.
        """
        from sandbox_runtime.protocol import WorkloadKind

        client = self._client()
        running = {
            str(ref.operation_id): ref
            for ref in await client.list_processes(WorkloadKind.WORKSPACE, machine_id)
        }
        views: list[ProcessView] = []
        gone: list[str] = []
        for record in await self._registry.all(machine_id):
            ref = running.pop(record.process_id, None)
            if record.git_credentials and (ref is None or has_stopped(ref)):
                record = await self._reap(client, machine_id, record)
            if ref is None:
                if record.service and record.restart_on_resume:
                    # Kept: the machine paused under it, and resuming it is
                    # what `services_to_restart` is for.
                    views.append(ProcessView(record, ProcessState.UNKNOWN, None))
                else:
                    gone.append(record.process_id)
                continue
            views.append(ProcessView(record, ref.state, ref.exit_code))
        for process_id, ref in running.items():
            # Started by something that did not register it: an agent's own
            # `exec_command`. Shown, so a person can see and stop it.
            views.append(
                ProcessView(
                    ProcessRecord(
                        process_id=process_id,
                        command="",
                        cwd="",
                        started_at=(
                            ref.started_at.isoformat() if ref.started_at else ""
                        ),
                    ),
                    ref.state,
                    ref.exit_code,
                )
            )
        await self._registry.drop(machine_id, gone)
        return views

    async def _reap(
        self, client: CredentialFiles, machine_id: UUID, record: ProcessRecord
    ) -> ProcessRecord:
        """A stopped process's credential directory removed, and its record
        no longer saying it has one -- so the next listing does not ask again.
        Left saying so when the removal failed: the next listing tries again."""
        if not await remove_credentials(client, machine_id, record.process_id):
            return record
        reaped = replace(record, git_credentials=False)
        await self._registry.put(machine_id, reaped)
        return reaped

    async def sweep_credentials(self, machine_id: UUID) -> int:
        """Every credential directory whose process is not running removed:
        for a machine that just started or resumed, where the pause ended
        processes without their traps (``machine_housekeeping``)."""
        running, _ = await self._alive(machine_id)
        return await sweep_credentials(self._client(), machine_id, running=running)

    async def output(
        self,
        machine_id: UUID,
        process_id: str,
        *,
        after_sequence: int = 0,
        wait_seconds: float = 0,
    ) -> ProcessOutputSnapshot:
        from sandbox_runtime.protocol import WorkloadKind

        return await self._client().read_process_output(
            WorkloadKind.WORKSPACE,
            machine_id,
            UUID(process_id),
            deadline_at=datetime.now(timezone.utc)
            + timedelta(seconds=wait_seconds + 30),
            after_sequence=after_sequence,
            wait_seconds=wait_seconds,
        )

    async def send_input(self, machine_id: UUID, process_id: str, data: bytes) -> None:
        from sandbox_runtime.protocol import WorkloadKind

        await self._client().send_process_input(
            WorkloadKind.WORKSPACE,
            machine_id,
            UUID(process_id),
            data,
            deadline_at=datetime.now(timezone.utc) + timedelta(seconds=30),
        )

    async def resize(
        self, machine_id: UUID, process_id: str, size: TerminalSize
    ) -> None:
        from sandbox_runtime.protocol import WorkloadKind

        await self._client().resize_process(
            WorkloadKind.WORKSPACE,
            machine_id,
            UUID(process_id),
            size,
            deadline_at=datetime.now(timezone.utc) + timedelta(seconds=30),
        )

    async def kill(self, machine_id: UUID, process_id: str) -> None:
        from sandbox_runtime.protocol import WorkloadKind

        record = await self._registry.get(machine_id, process_id)
        with _on_its_host(machine_id, record):
            await self._client().terminate_process(
                WorkloadKind.WORKSPACE,
                machine_id,
                UUID(process_id),
                deadline_at=datetime.now(timezone.utc) + timedelta(seconds=30),
            )
        if record is not None and record.service:
            # Stopped on purpose, and only once it is: not started again after
            # the next pause.
            await self.services.stopped(machine_id, process_id)

    async def end_run(self, machine_id: UUID, run_id: str) -> list[str]:
        """Kill what a finished run left running, services excepted."""
        killed: list[str] = []
        for view in await self.list(machine_id):
            record = view.record
            if record.run_id != run_id or record.service or has_stopped(view):
                continue
            await self.kill(machine_id, record.process_id)
            killed.append(record.process_id)
        return killed

    async def kill_all(self, machine_id: UUID, *, keep_services: bool) -> list[str]:
        killed: list[str] = []
        for view in await self.list(machine_id):
            if keep_services and view.record.service:
                continue
            if has_stopped(view):
                continue
            await self.kill(machine_id, view.record.process_id)
            killed.append(view.record.process_id)
        return killed

    async def _alive(self, machine_id: UUID) -> tuple[set[str], set[str]]:
        """``(running, ended_by_itself)`` among the machine's processes.

        Only a process the machine reports running counts as alive. After a
        pause E2B still lists the processes it lost, as ``unknown``, and
        reading that as alive left every service down after a resume (found
        by QA on a real E2B machine). One that exited on its own -- failed or
        done -- was not ended by the pause and is not started again: a
        service that fails at start would otherwise fail on every resume.
        """
        from sandbox_runtime.protocol import ProcessState, WorkloadKind

        running: set[str] = set()
        ended: set[str] = set()
        for ref in await self._client().list_processes(
            WorkloadKind.WORKSPACE, machine_id
        ):
            if has_stopped(ref):
                ended.add(str(ref.operation_id))
            elif str(ref.state) in (ProcessState.RUNNING, ProcessState.STARTING):
                running.add(str(ref.operation_id))
        return running, ended

    @staticmethod
    def _wants_restart(definition, running: set[str], ended: set[str]) -> bool:
        return definition.restart_on_resume and not (
            definition.process_id in running or definition.process_id in ended
        )

    async def services_to_restart(self, machine_id: UUID) -> list[ProcessRecord]:
        """Services whose process did not survive the machine pausing, from
        their durable definitions -- whatever Redis has forgotten."""
        running, ended = await self._alive(machine_id)
        return [
            ProcessRecord(
                process_id=definition.process_id or "",
                command=definition.command,
                cwd=definition.cwd,
                started_at="",
                started_by=str(definition.started_by)
                if definition.started_by
                else None,
                app_id=definition.claims.app_id if definition.claims else None,
                service=definition.name,
                restart_on_resume=True,
            )
            for definition in await self.services.running(machine_id)
            if self._wants_restart(definition, running, ended)
        ]

    async def restart_services(
        self,
        machine_id: UUID,
        *,
        may_restart: Callable[[ServiceDefinition], Awaitable[bool]],
        mint: Callable[[TokenClaims], Awaitable[dict[str, str]]] = mint_env,
        git: Callable[
            [UUID, ServiceDefinition], Awaitable[GitCredential | None]
        ] = restart_git_credential,
    ) -> list[ProcessRecord]:
        """Start again every service the last pause ended, under its own name,
        with a token minted afresh for the claims the first start used. A
        service whose claims were never recorded starts with none. A GitHub
        credential it asked for is decided and minted afresh too (``git``).

        ``may_restart`` decides again whether its starter may use the machine
        (``machine_service_starter``): a fresh token is a fresh grant. One
        whose starter no longer may is forgotten, not started. Each service
        is its own attempt: one that fails is reported and the rest still
        start."""
        running, ended = await self._alive(machine_id)
        restarted: list[ProcessRecord] = []
        for definition in await self.services.running(machine_id):
            if not self._wants_restart(definition, running, ended):
                continue
            try:
                record = await self._restart_one(
                    machine_id, definition, may_restart, mint, git
                )
            except _RESTART_FAILURES as exc:
                logger.warning(
                    "workspace.machine_processes.service_restart_failed.degraded",
                    sandbox_id=str(machine_id),
                    service_name=definition.name,
                    error_type=type(exc).__name__,
                    exc_info=True,
                )
                continue
            if record is not None:
                restarted.append(record)
        return restarted

    async def _restart_one(
        self,
        machine_id: UUID,
        definition: ServiceDefinition,
        may_restart: Callable[[ServiceDefinition], Awaitable[bool]],
        mint: Callable[[TokenClaims], Awaitable[dict[str, str]]],
        git: Callable[[UUID, ServiceDefinition], Awaitable[GitCredential | None]],
    ) -> ProcessRecord | None:
        if definition.process_id:
            await self._registry.drop(machine_id, [definition.process_id])
        if not await may_restart(definition):
            await self.services.forget(definition)
            logger.info(
                "workspace.machine_processes.service_forgotten_starter_lost_access.observed",
                sandbox_id=str(machine_id),
                service_name=definition.name,
            )
            return None
        base_env = await mint(definition.claims) if definition.claims else {}
        return await self.start_process(
            machine_id,
            StartProcess(
                command=definition.command,
                cwd=definition.cwd,
                env=definition.revealed_env(),
                service=definition.name,
                restart_on_resume=True,
                started_by=definition.started_by,
                claims=definition.claims,
                git_credential=await git(machine_id, definition),
                restarts=definition,
            ),
            base_env=base_env,
        )
