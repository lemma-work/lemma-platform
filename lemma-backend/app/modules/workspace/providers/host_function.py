"""A pod's function runtime as a process on this Mac.

See docs/architecture/desktop-host-functions.md. Each host function sandbox
(``domain/host_functions``) is one ``lemma-function-runtime`` process, started
by this backend under its own Seatbelt profile (``host_function_launch``),
listening on a loopback socket the backend bound for it and guarded by a
credential minted for that process alone.

**Why the backend starts it.** A function runs for whoever calls it -- a
workflow, a schedule, an app, a contact -- whether or not anybody is signed in
to this Mac. The Agent Host is paired to one person and acts only for their
runs; locald supervises a fixed set of services. The backend already decides a
sandbox's lifecycle (create, idle release, quarantine, sweep) and runs on this
Mac; a runtime is its child, tied to it by a pipe: when the backend exits,
however it exits, the runtime's stdin closes and the runtime stops itself and
every worker it started (``runner._exit_when_stdin_closes``,
``worker._exit_when_orphaned``). Nothing here survives a backend restart, and
nothing needs to: the next run finds the pod's artifact cache still on disk.
"""

from __future__ import annotations

import asyncio
import os
import secrets
import shutil
import signal
import socket
import stat
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import IO, NoReturn
from uuid import UUID

import httpx

from sandbox_runtime.function.runtime_models import RuntimeActivity
from sandbox_runtime.protocol import ProcessState

from app.core.concurrency.offload import run_blocking
from app.core.log.log import get_logger
from app.modules.workspace.domain.host_functions import (
    HOST_FUNCTION_PROVIDER,
    is_host_function_sandbox_id,
)
from app.modules.workspace.domain.sandbox import SandboxKind
from app.modules.workspace.providers import naming
from app.modules.workspace.providers.base import (
    ProcessDescriptor,
    ProviderBusy,
    ProviderCapability,
    ProviderCreateSpec,
    ProviderFailed,
    ProviderInstance,
    ProviderNotReady,
    ProviderObject,
    ProviderRejected,
    ProviderStorageKind,
    SandboxEndpoint,
)
from app.modules.workspace.providers.host_function_launch import (
    SANDBOX_EXEC,
    HostFunctionLaunchConfig,
    plan_launch,
    pod_root,
)
from app.modules.workspace.providers.lemma_listeners import watch_function_runtimes

logger = get_logger(__name__)

#: The header the runtime requires on every call but its readiness probe
#: (``sandbox_runtime.function.server.RUNTIME_TOKEN_HEADER``).
RUNTIME_TOKEN_HEADER = "X-Lemma-Runtime-Token"
#: How long a runtime gets to stop by itself -- its lifespan stops every
#: worker -- before its process group is signalled.
_STOP_GRACE_SECONDS = 5.0
_KILL_GRACE_SECONDS = 2.0
#: Each runtime's own log, in its pod's folder; replaced when it passes this.
_LOG_LIMIT_BYTES = 4 * 1024 * 1024
_LOG_TAIL_BYTES = 2000


@dataclass(slots=True)
class _Runtime:
    name: str
    sandbox_id: UUID
    epoch: int
    process: asyncio.subprocess.Process
    port: int
    token: str = field(repr=False)
    log_path: Path
    profile_digest: str | None
    #: Asked to drain, and no answer came back: it may refuse all new work.
    drain_unknown: bool = False
    drain_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    @property
    def running(self) -> bool:
        return self.process.returncode is None


class HostFunctionProvider:
    """``SandboxProvider`` for host function sandboxes, and ``reach_port``."""

    name = HOST_FUNCTION_PROVIDER
    provider_name = "This Mac"
    # The process is the whole sandbox and holds nothing a replacement loses:
    # there is no disk to adopt, and a stopped one is started again.
    storage_kind = ProviderStorageKind.SANDBOX_NATIVE
    resumes_stopped_instances = False
    capabilities = frozenset({ProviderCapability.PORT_REACH})

    def __init__(
        self,
        config: HostFunctionLaunchConfig,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        observe: Callable[[str, UUID], Awaitable[None]] | None = None,
    ) -> None:
        self._config = config
        # Seams: how a drain request travels, and a hook awaited
        # as a runtime is about to start or stop ("start" / "stop").
        self._transport = transport
        self._observe = observe
        self._runtimes: dict[str, _Runtime] = {}
        self._locks: dict[UUID, asyncio.Lock] = {}
        watch_function_runtimes(self)  # Lemma's own ports: never a preview.

    def runtime_ports(self) -> frozenset[int]:
        return frozenset(runtime.port for runtime in self._runtimes.values())

    # ---------------------------------------------------------- lifecycle

    async def create(self, spec: ProviderCreateSpec) -> ProviderInstance:
        if spec.kind is not SandboxKind.FUNCTION or not is_host_function_sandbox_id(
            spec.sandbox_id
        ):
            raise ProviderRejected("this Mac runs only host function sandboxes")
        async with self._lock(spec.sandbox_id):
            current = self._runtimes.get(spec.name)
            if current is not None and current.running:
                return self._instance(current)
            # An older epoch of the same sandbox is superseded by this one.
            for stale in [
                runtime
                for runtime in self._runtimes.values()
                if runtime.sandbox_id == spec.sandbox_id
            ]:
                self._runtimes.pop(stale.name, None)
                await self._stop(stale)
            runtime = await self._start(spec)
            self._runtimes[spec.name] = runtime
            return self._instance(runtime)

    async def wait_ready(
        self, instance: ProviderInstance, *, kind: SandboxKind, deadline_at: datetime
    ) -> None:
        del kind
        runtime = self._runtimes.get(instance.name)
        if runtime is None:
            raise ProviderNotReady("the function runtime is not running")
        delay = 0.02
        # One client per wait, not per provider: a wait happens once per
        # start, and a client held for the provider's life would be bound to
        # whichever loop first used it.
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(2.0), trust_env=False
        ) as health:
            while True:
                if not runtime.running:
                    await self._fail_exited(runtime)
                try:
                    response = await health.get(
                        f"http://127.0.0.1:{runtime.port}/healthz"
                    )
                    if response.status_code == 200:
                        return
                except httpx.TransportError:
                    pass
                remaining = (deadline_at - datetime.now(timezone.utc)).total_seconds()
                if remaining <= 0:
                    raise ProviderNotReady("the function runtime is still starting")
                await asyncio.sleep(min(delay, remaining))
                delay = min(delay * 2, 0.25)

    async def inspect(
        self, name: str, *, deadline_at: datetime
    ) -> ProviderInstance | None:
        runtime = self._runtimes.get(name)
        if runtime is None:
            return None
        if not runtime.running:
            # Gone by itself -- a crash, or the stdin watch. Reported gone, so
            # the next ensure starts a new one.
            self._runtimes.pop(name, None)
            return None
        if runtime.drain_unknown and await self._drain(runtime, deadline_at):
            # A release whose drain went unanswered: the runtime may be turning
            # every run away. Asked again -- draining is idempotent and safe --
            # it either took the drain and is stopped, so the next ensure
            # starts a new one, or it has work and never drained, and stays.
            self._runtimes.pop(name, None)
            await self._stop(runtime)
            return None
        return self._instance(runtime)

    async def release(
        self, instance: ProviderInstance, *, kind: SandboxKind, deadline_at: datetime
    ) -> None:
        """Stop an idle runtime. The pod's folder, and its artifact cache, stay.

        Only the idle sweep releases a function sandbox, and its "nothing is
        running" is a snapshot taken before this call. So the runtime is first
        asked to drain -- refuse new work, atomically, if it has none -- and a
        runtime that took work in between is left running: the next sweep asks
        again. A run turned away by a draining runtime is answered 503, which
        the invoker replays on a fresh one. ``destroy`` stops unconditionally.
        """
        del kind
        runtime = self._runtimes.get(instance.name)
        if runtime is None:
            return
        if runtime.running and not await self._drain(runtime, deadline_at):
            raise ProviderBusy("the function runtime took new work; it stays")
        self._runtimes.pop(instance.name, None)
        await self._stop(runtime)

    async def destroy(self, name: str, *, deadline_at: datetime) -> None:
        """Stop the process and remove the pod's folder -- unless a newer
        epoch of the same sandbox is running in it.

        The folder carries no epoch, so it is the replacement's too. The
        service commits a destroy before calling here, and provisions the next
        epoch without waiting for it: under the sandbox's lock, which ``create``
        takes, the stop and the removal cannot interleave with that start.
        """
        del deadline_at
        parsed = naming.parse_container_name(name)
        if parsed is None:
            runtime = self._runtimes.pop(name, None)
            if runtime is not None:
                await self._stop(runtime)
            return
        sandbox_id = parsed[0]
        async with self._lock(sandbox_id):
            runtime = self._runtimes.pop(name, None)
            if runtime is not None:
                await self._stop(runtime)
            if any(
                other.sandbox_id == sandbox_id and other.running
                for other in self._runtimes.values()
            ):
                return
            await run_blocking(shutil.rmtree, pod_root(self._config, sandbox_id), True)

    async def find_volume(
        self, *, sandbox_id: UUID, deadline_at: datetime
    ) -> str | None:
        del sandbox_id, deadline_at
        return None

    async def ensure_volume(
        self, *, sandbox_id: UUID, name: str, deadline_at: datetime
    ) -> str | None:
        del sandbox_id, name, deadline_at
        return None

    async def destroy_volume(self, name: str, *, deadline_at: datetime) -> None:
        del name, deadline_at

    async def list_objects(
        self, *, deadline_at: datetime
    ) -> tuple[ProviderObject, ...]:
        del deadline_at
        return tuple(
            ProviderObject(
                provider_id=runtime.name,
                name=runtime.name,
                sandbox_id=runtime.sandbox_id,
                epoch=runtime.epoch,
                running=runtime.running,
            )
            for runtime in self._runtimes.values()
        )

    async def close(self) -> None:
        runtimes = list(self._runtimes.values())
        self._runtimes.clear()
        await asyncio.gather(
            *(self._stop(runtime) for runtime in runtimes), return_exceptions=True
        )

    # ---------------------------------------------------------------- ops

    async def list_processes(
        self, instance: ProviderInstance, *, deadline_at: datetime
    ) -> tuple[ProcessDescriptor, ...]:
        """Each run and schema inspection the runtime has in flight.

        The idle sweep's question: idle is counted from the last lease, so a
        long run looks idle the whole time it runs, and only this keeps the
        sweep from stopping the runtime underneath it. Asked of the runtime,
        which alone knows -- an asynchronous run is accepted and then runs
        with no request open. A runtime that cannot answer raises, which the
        sweep reads as busy; a stopped one runs nothing.
        """
        runtime = self._runtimes.get(instance.name)
        if runtime is None or not runtime.running:
            return ()
        remaining = (deadline_at - datetime.now(timezone.utc)).total_seconds()
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(max(0.1, min(remaining, 5.0))),
                trust_env=False,
            ) as client:
                response = await client.get(
                    f"http://127.0.0.1:{runtime.port}/activity",
                    headers={RUNTIME_TOKEN_HEADER: runtime.token},
                )
            response.raise_for_status()
            activity = RuntimeActivity.model_validate_json(response.content)
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderNotReady(
                "the function runtime did not say what it is running"
            ) from exc
        return tuple(
            ProcessDescriptor(
                process_id=str(run_id),
                state=ProcessState.RUNNING,
                command="function run",
            )
            for run_id in activity.runs
        ) + tuple(
            ProcessDescriptor(
                process_id=f"schema-inspection-{index}",
                state=ProcessState.RUNNING,
                command="function schema inspection",
            )
            for index in range(activity.inspections)
        )

    async def _drain(self, runtime: _Runtime, deadline_at: datetime) -> bool:
        """Whether the runtime drained; unanswered, it is marked for ``inspect``
        to ask again before handing it out. One at a time: a late answer must
        never overwrite a newer one."""
        async with runtime.drain_lock:
            remaining = (deadline_at - datetime.now(timezone.utc)).total_seconds()
            runtime.drain_unknown = True
            try:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(max(0.1, min(remaining, 5.0))),
                    trust_env=False,
                    transport=self._transport,
                ) as client:
                    response = await client.post(
                        f"http://127.0.0.1:{runtime.port}/drain",
                        headers={RUNTIME_TOKEN_HEADER: runtime.token},
                    )
            except httpx.HTTPError as exc:
                raise ProviderNotReady(
                    "the function runtime did not answer whether it is idle"
                ) from exc
            runtime.drain_unknown = False
            if response.status_code == 409:
                return False
            if response.status_code != 200:
                raise ProviderNotReady(
                    f"the function runtime refused to drain ({response.status_code})"
                )
            return True

    async def reach_port(
        self, instance: ProviderInstance, *, port: int, deadline_at: datetime
    ) -> SandboxEndpoint:
        """The runtime's loopback address, and the credential it requires.

        Whatever ``port`` the caller names: a host runtime serves one port, the
        socket this backend bound for it.
        """
        del port, deadline_at
        runtime = self._runtimes.get(instance.name)
        if runtime is None or not runtime.running:
            raise ProviderNotReady("the function runtime is not running")
        return SandboxEndpoint(
            url=f"http://127.0.0.1:{runtime.port}",
            headers={RUNTIME_TOKEN_HEADER: runtime.token},
        )

    # ------------------------------------------------------------ process

    def _lock(self, sandbox_id: UUID) -> asyncio.Lock:
        return self._locks.setdefault(sandbox_id, asyncio.Lock())

    async def _start(self, spec: ProviderCreateSpec) -> _Runtime:
        if self._config.confinement == "seatbelt" and not os.path.exists(SANDBOX_EXEC):
            raise ProviderFailed(
                "Functions run on this Mac under sandbox-exec, which is missing"
            )
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(("127.0.0.1", 0))
            listener.listen(128)
            listener.set_inheritable(True)
            port = listener.getsockname()[1]
            token = secrets.token_urlsafe(32)
            launch = plan_launch(
                self._config,
                sandbox_id=spec.sandbox_id,
                token=token,
                listen_fd=listener.fileno(),
            )
            if self._observe is not None:
                await self._observe("start", spec.sandbox_id)
            log_path = launch.pod_root / "runtime.log"
            log = await run_blocking(_prepare_pod_root, launch.pod_root, log_path)
            try:
                process = await asyncio.create_subprocess_exec(
                    *launch.argv,
                    env=launch.env,
                    cwd=launch.pod_root,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=log,
                    stderr=log,
                    pass_fds=(listener.fileno(),),
                    start_new_session=True,
                )
            finally:
                log.close()
        finally:
            listener.close()
        logger.info(
            "workspace.host_function.runtime_started",
            sandbox_id=str(spec.sandbox_id),
            epoch=spec.epoch,
            pid=process.pid,
            confinement=self._config.confinement,
        )
        return _Runtime(
            name=spec.name,
            sandbox_id=spec.sandbox_id,
            epoch=spec.epoch,
            process=process,
            port=port,
            token=token,
            log_path=log_path,
            profile_digest=spec.profile_digest,
        )

    async def _stop(self, runtime: _Runtime) -> None:
        if self._observe is not None:
            await self._observe("stop", runtime.sandbox_id)
        process = runtime.process
        if process.returncode is None and process.stdin is not None:
            process.stdin.close()
        if await _exited_within(process, _STOP_GRACE_SECONDS):
            return
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(process.pid, sig)
            except ProcessLookupError:
                return
            if await _exited_within(process, _KILL_GRACE_SECONDS):
                return
        logger.warning(
            "workspace.host_function.runtime_not_stopped",
            sandbox_id=str(runtime.sandbox_id),
            pid=process.pid,
        )

    async def _fail_exited(self, runtime: _Runtime) -> NoReturn:
        self._runtimes.pop(runtime.name, None)
        tail = await run_blocking(_log_tail, runtime.log_path)
        logger.warning(
            "workspace.host_function.runtime_exited",
            sandbox_id=str(runtime.sandbox_id),
            exit_code=runtime.process.returncode,
        )
        raise ProviderFailed(
            "The function runtime on this Mac stopped before it was ready "
            f"(exit {runtime.process.returncode}): {tail}"
        )

    @staticmethod
    def _instance(runtime: _Runtime) -> ProviderInstance:
        return ProviderInstance(
            provider_id=runtime.name,
            name=runtime.name,
            running=runtime.running,
            profile_digest=runtime.profile_digest,
        )


def _prepare_pod_root(root: Path, log_path: Path) -> IO[bytes]:
    """The pod's folder and the four inside it, as real folders.

    Everything here is the function's to write except the pod's folder entry
    itself (the profile denies that), so anything in its place that is not a
    plain folder -- a link to somewhere else above all -- is removed, never
    followed, before this unconfined backend makes or opens anything in it.
    """
    # The configured folder above is the backend's own, not the function's:
    # made on first use (a fresh install has none), with its parents.
    root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _ensure_real_folder(root)
    for name in ("home", "tmp", "cache"):
        _ensure_real_folder(root / name)
    # Run scratch belongs to the runs of the runtime that made it.
    _remove_entry(root / "runs")
    (root / "runs").mkdir(mode=0o700)
    return _open_runtime_log(log_path)


def _ensure_real_folder(path: Path) -> None:
    try:
        existing = os.lstat(path)
    except FileNotFoundError:
        existing = None
    if existing is not None and not stat.S_ISDIR(existing.st_mode):
        path.unlink()
        existing = None
    if existing is None:
        path.mkdir(mode=0o700)


def _remove_entry(path: Path) -> None:
    try:
        existing = os.lstat(path)
    except FileNotFoundError:
        return
    if stat.S_ISDIR(existing.st_mode):
        shutil.rmtree(path)
    else:
        path.unlink()


def _open_runtime_log(log_path: Path) -> IO[bytes]:
    """The runtime's log, opened by this unconfined backend without trusting
    what the confined function may have left at its path.

    The folder is the function's to write, so ``runtime.log`` may be a symlink
    or a hard link to any file this user can write -- a shell profile, a
    LaunchAgent -- and appending the runtime's output, which the function
    controls, through it would write outside the sandbox. Anything but a
    plain file with one link is removed, never followed, and the open refuses
    a link that appears in between (``O_NOFOLLOW``) and checks what it got.
    """
    try:
        existing = os.lstat(log_path)
    except FileNotFoundError:
        existing = None
    if existing is not None and (
        not stat.S_ISREG(existing.st_mode)
        or existing.st_nlink != 1
        or existing.st_size > _LOG_LIMIT_BYTES
    ):
        _remove_entry(log_path)
    # Non-blocking: a FIFO planted in between would otherwise hold the open.
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    descriptor = os.open(log_path, flags, 0o600)
    opened = os.fstat(descriptor)
    if not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1:
        os.close(descriptor)
        raise ProviderFailed(
            "The function runtime's log on this Mac is not a plain file"
        )
    os.set_blocking(descriptor, True)
    return os.fdopen(descriptor, "ab")


def _log_tail(path: Path) -> str:
    """The end of the runtime's log, or "no output".

    The function may have put anything at this path by now. Opened without
    following a link and without blocking -- a FIFO would otherwise hold the
    open until a writer came -- and read only if it is a plain file.
    """
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            os.close(descriptor)
            return "no output"
        with os.fdopen(descriptor, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - _LOG_TAIL_BYTES))
            return handle.read().decode(errors="replace").strip() or "no output"
    except OSError:
        return "no output"


async def _exited_within(process: asyncio.subprocess.Process, seconds: float) -> bool:
    if process.returncode is not None:
        return True
    try:
        await asyncio.wait_for(process.wait(), timeout=seconds)
    except TimeoutError:
        return False
    return True
