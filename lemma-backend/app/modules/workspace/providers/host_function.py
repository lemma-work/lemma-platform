"""A pod's function runtime as a process on this Mac.

See docs/architecture/desktop-host-functions.md. Each host function sandbox
(``domain/host_functions``) is one ``lemma-function-runtime`` process, started
by this backend under its own Seatbelt profile (``host_function_launch``),
listening on a loopback socket the backend bound for it and guarded by a
credential minted for that process alone.

**Why the backend starts it.** A function runs for whoever calls it -- a
workflow, a schedule, an app, a contact -- whether or not anybody is signed in
to this Mac. The Agent Host is paired to one person, pauses while they are
signed out, and its ``op`` channel acts only for that person's runs, so it is
the wrong owner. locald supervises a fixed set of services and the backend has
no channel to ask it for one per pod. The backend is already where a
sandbox's lifecycle is decided (create, idle release, quarantine, sweep), and
it runs on this Mac, supervised by locald; a runtime is its child, tied to it
by a pipe: when the backend exits, however it exits, the runtime's stdin
closes and the runtime stops itself and every worker it started
(``runner._exit_when_stdin_closes``, ``worker._exit_when_orphaned``).

Nothing here survives a backend restart, and nothing needs to: a function
sandbox holds no files, and the next run starts a fresh runtime, which finds
the pod's artifact cache still on disk.
"""

from __future__ import annotations

import asyncio
import os
import secrets
import shutil
import signal
import socket
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import IO, NoReturn
from uuid import UUID

import httpx

from app.core.concurrency.offload import run_blocking
from app.core.log.log import get_logger
from app.modules.workspace.domain.host_functions import (
    HOST_FUNCTION_PROVIDER,
    is_host_function_sandbox_id,
)
from app.modules.workspace.domain.sandbox import SandboxKind
from app.modules.workspace.providers import naming
from app.modules.workspace.providers.base import (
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

    def __init__(self, config: HostFunctionLaunchConfig) -> None:
        self._config = config
        self._runtimes: dict[str, _Runtime] = {}
        self._locks: dict[UUID, asyncio.Lock] = {}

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
                    self._fail_exited(runtime)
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
        del deadline_at
        runtime = self._runtimes.get(name)
        if runtime is None:
            return None
        if not runtime.running:
            # Gone by itself -- a crash, or the stdin watch. Reported gone, so
            # the next ensure starts a new one.
            self._runtimes.pop(name, None)
            return None
        return self._instance(runtime)

    async def release(
        self, instance: ProviderInstance, *, kind: SandboxKind, deadline_at: datetime
    ) -> None:
        """Stop the process. The pod's folder, and its artifact cache, stay."""
        del kind, deadline_at
        runtime = self._runtimes.pop(instance.name, None)
        if runtime is not None:
            await self._stop(runtime)

    async def destroy(self, name: str, *, deadline_at: datetime) -> None:
        del deadline_at
        runtime = self._runtimes.pop(name, None)
        if runtime is not None:
            await self._stop(runtime)
        parsed = naming.parse_container_name(name)
        if parsed is not None:
            await run_blocking(shutil.rmtree, pod_root(self._config, parsed[0]), True)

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

    def _fail_exited(self, runtime: _Runtime) -> NoReturn:
        self._runtimes.pop(runtime.name, None)
        tail = _log_tail(runtime.log_path)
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
    for folder in (root, root / "home", root / "tmp", root / "cache", root / "runs"):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Run scratch belongs to the runs of the runtime that made it.
    shutil.rmtree(root / "runs", ignore_errors=True)
    (root / "runs").mkdir(mode=0o700, exist_ok=True)
    if log_path.exists() and log_path.stat().st_size > _LOG_LIMIT_BYTES:
        log_path.unlink()
    return log_path.open("ab")


def _log_tail(path: Path) -> str:
    try:
        with path.open("rb") as handle:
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
