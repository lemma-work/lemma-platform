"""Floo sandbox provider.

Floo (https://getfloo.com) rents isolated sandboxes through its API, the
same slot E2B fills here: a deployment with no Docker socket (Render,
Railway, DigitalOcean App Platform) sets ``WORKSPACE_PROVIDER=floo`` and
sandboxes live on Floo instead of on a local daemon. The SDK is
``floo-sandbox`` on PyPI, optional and lazily imported like the E2B extra,
so a Docker-only deployment never loads it.

The shape mirrors the E2B provider, because the service above this seam
cannot tell the fabrics apart and should not have to:

*Identity is tags.* A sandbox is created tagged with
``{lemma-sandbox-id, lemma-sandbox-kind, ...}`` under one Floo app (the
deployment's namespace, ``FLOO_APP_NAME``), and found again by listing
with those tags. Create is therefore idempotent the same way E2B's is:
look before creating, and a retry after a lost response adopts the
sandbox instead of making a second one. Give every deployment its own
app name or its own Floo org: the orphan sweep destroys any sandbox it
can identify as this platform's but cannot find a row for, so two
deployments sharing an app would reap each other's workspaces, exactly
the failure ``E2B_METADATA_NAMESPACE`` exists to prevent.

*The sandbox is the disk.* A Floo sandbox keeps its files between
machines: a micro-VM attaches while a command runs and lets go when the
sandbox goes idle, and the files, env and id survive. So
``storage_kind`` is SANDBOX_NATIVE, adoption ignores the epoch, and
releasing a workspace pauses it rather than destroying anything.

*Images are registry references.* E2B builds templates; Floo pulls an
image. ``FLOO_WORKSPACE_IMAGE`` / ``FLOO_FUNCTION_IMAGE`` name the
published Lemma images (``ghcr.io/lemma-work/lemma-workspace@sha256:...``
and the function equivalent), falling back to ``WORKSPACE_IMAGE`` /
``FUNCTION_IMAGE`` when those already name a registry image. A bare
local name like ``lemma-workspace:dev`` is refused at create, because
Floo cannot pull it and failing there says so plainly.

The SDK is synchronous (with ``.aio`` variants); every call here runs in
a thread via ``asyncio.to_thread`` so the event loop never blocks on it.
Process output goes through the same Redis-backed sequenced buffer the
E2B provider uses, under its own key prefix.

What this provider does not yet do, stated rather than faked: the
``workspace-docker`` machine template has no Floo image, so it is
refused at create (and ``machine_policy`` does not offer it on this
fabric); process handles are held by the backend process that started
them, so input/terminate for a process started by another replica
answers not-found while its buffered output stays readable.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterable, AsyncIterator
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import os
import shlex
import threading
from uuid import UUID

from sandbox_runtime.errors import (
    SandboxPathConflict,
    SandboxPathNotFound,
    SandboxProcessNotFound,
)
from sandbox_runtime.protocol import (
    ByteRange,
    CreatePythonSessionRequest,
    ExecutePythonRequest,
    FileKind,
    FileStat,
    ProcessOutputChannel,
    ProcessOutputSnapshot,
    ProcessState,
    PythonExecutionState,
    PythonResult,
    PythonSessionRef,
    StartProcessRequest,
    TerminalSize,
)

from app.core.log.log import get_logger
from app.modules.workspace.domain.sandbox import SandboxKind
from app.modules.workspace.providers import naming
from app.modules.workspace.providers.base import (
    ProcessDescriptor,
    ProviderCapability,
    ProviderCreateSpec,
    ProviderFailed,
    ProviderGone,
    ProviderInstance,
    ProviderObject,
    ProviderRejected,
    ProviderStorageKind,
    SandboxEndpoint,
)
from app.modules.workspace.providers.e2b_output import E2BOutputBuffer
from app.modules.workspace.providers.e2b_python_runner import PYTHON_RUNNER
from app.modules.workspace.providers.profiles import profile_for

logger = get_logger(__name__)

# Tag keys, namespaced by the app the sandbox is created under rather
# than by a key prefix: listing is already scoped to the app.
TAG_SANDBOX_ID = "lemma-sandbox-id"
TAG_SANDBOX_KIND = "lemma-sandbox-kind"
TAG_EPOCH = "lemma-epoch"
TAG_PROFILE_DIGEST = "lemma-profile-digest"
TAG_IMAGE = "lemma-image"
TAG_STORAGE_GENERATION = "lemma-storage-generation"

_FINISHED = frozenset(
    {
        ProcessState.SUCCEEDED,
        ProcessState.FAILED,
        ProcessState.CANCELLED,
        ProcessState.TIMED_OUT,
    }
)


@dataclass(frozen=True, slots=True)
class FlooProviderConfig:
    """How this deployment talks to Floo. Decided once at startup."""

    api_key: str
    workspace_image: str
    function_image: str
    # The Floo app every sandbox is created under: this deployment's
    # namespace, and the boundary the orphan sweep can see across.
    app_name: str = "lemma"
    # For a person's API key, the org the sandboxes act in. An org key
    # needs none.
    org_id: str | None = None
    # Backstop lifetime for a sandbox nobody releases. Persistent
    # sandboxes live a day at most on Floo; the service's idle sweep is
    # the primary policy, this only bounds a leak.
    sandbox_timeout_seconds: int = 60 * 60 * 24


@dataclass(slots=True)
class _RunningProcess:
    handle: object  # floo_sandbox ContainerProcess, untyped: optional SDK
    sandbox_id: str
    cwd: str
    command: str
    tty: bool
    started_at: datetime


class FlooSandboxProvider:
    name = "floo"
    # Files live in the sandbox between machines, so the sandbox is the
    # disk and adoption is the only safe create, as on E2B.
    storage_kind = ProviderStorageKind.SANDBOX_NATIVE
    capabilities = frozenset(
        {ProviderCapability.PORT_REACH, ProviderCapability.SECRET_DELIVERY}
    )

    def __init__(
        self,
        config: FlooProviderConfig,
        *,
        output: E2BOutputBuffer | None = None,
    ) -> None:
        self._config = config
        self._output = output or E2BOutputBuffer(
            key_prefix="workspace:floo:output:v1"
        )
        self._processes: dict[str, _RunningProcess] = {}
        self._sandboxes: dict[str, object] = {}
        self._app: object | None = None
        # The SDK reads its key from the environment. Setting it here,
        # from configuration, keeps one source of truth for the secret
        # instead of asking operators to export it twice.
        os.environ["FLOO_API_KEY"] = config.api_key
        if config.org_id:
            os.environ["FLOO_ORG_ID"] = config.org_id

    # ------------------------------------------------------------------
    # SDK access, imported lazily so other deployments never load it
    # ------------------------------------------------------------------

    @property
    def _sdk(self):
        try:
            import floo_sandbox
        except ImportError as exc:  # pragma: no cover - deployment guard
            raise ProviderRejected(
                "the floo extra is not installed; install lemma-backend[floo]"
            ) from exc
        return floo_sandbox

    async def _call(self, function, *args, **kwargs):
        """Run one synchronous SDK call off the event loop, classified."""
        try:
            return await asyncio.to_thread(function, *args, **kwargs)
        except Exception as exc:  # classified below, by SDK error name
            raise self._classify(exc) from exc

    def _classify(self, exc: Exception) -> Exception:
        name = type(exc).__name__
        if name in {"NotFoundError", "SandboxTerminatedError"}:
            return ProviderGone(f"floo sandbox is gone: {exc}")
        if name in {"AuthError", "InvalidError", "ConflictError"}:
            return ProviderRejected(f"floo refused the request: {exc}")
        if name == "SandboxFilesystemNotFoundError":
            return SandboxPathNotFound(str(exc))
        return ProviderFailed(f"floo sandbox call failed: {exc}")

    async def _app_handle(self):
        if self._app is None:
            self._app = await self._call(
                self._sdk.App.lookup,
                self._config.app_name,
                create_if_missing=True,
            )
        return self._app

    async def _connect(self, provider_id: str):
        sandbox = self._sandboxes.get(provider_id)
        if sandbox is None:
            sandbox = await self._call(self._sdk.Sandbox.from_id, provider_id)
            self._sandboxes[provider_id] = sandbox
        return sandbox

    def _image_for(self, spec: ProviderCreateSpec) -> str:
        if spec.template == "workspace-docker":
            raise ProviderRejected(
                "the workspace-docker template has no Floo image; "
                "machines that run Docker need the e2b fabric"
            )
        image = (
            self._config.function_image
            if spec.kind is SandboxKind.FUNCTION
            else self._config.workspace_image
        )
        if "/" not in image:
            raise ProviderRejected(
                f"{image!r} is not a registry image Floo can pull; set "
                "FLOO_WORKSPACE_IMAGE / FLOO_FUNCTION_IMAGE to the "
                "published ghcr.io/lemma-work images, pinned by digest"
            )
        return image

    def _tags(self, spec: ProviderCreateSpec, image: str) -> dict[str, str]:
        tags = {
            TAG_SANDBOX_ID: str(spec.sandbox_id),
            TAG_SANDBOX_KIND: spec.kind.value,
            TAG_EPOCH: str(spec.epoch),
            TAG_PROFILE_DIGEST: spec.profile_digest,
            TAG_IMAGE: image,
        }
        if spec.storage_generation is not None:
            tags[TAG_STORAGE_GENERATION] = str(spec.storage_generation)
        return tags

    async def _find(self, sandbox_id: UUID) -> ProviderInstance | None:
        app = await self._app_handle()
        found = await self._call(
            lambda: list(
                self._sdk.Sandbox.list(
                    app_id=app.app_id,
                    tags={TAG_SANDBOX_ID: str(sandbox_id)},
                )
            )
        )
        for sandbox in found:
            self._sandboxes[sandbox.object_id] = sandbox
            tags = await self._call(sandbox.get_tags)
            return ProviderInstance(
                provider_id=sandbox.object_id,
                name=naming.container_name(
                    sandbox_id,
                    SandboxKind(tags.get(TAG_SANDBOX_KIND, "workspace")),
                    int(tags.get(TAG_EPOCH, "1")),
                ),
                running=True,
                storage_adopted=True,
                profile_digest=tags.get(TAG_PROFILE_DIGEST),
                template=tags.get(TAG_IMAGE),
            )
        return None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def create(self, spec: ProviderCreateSpec) -> ProviderInstance:
        """Adopt this sandbox's existing Floo sandbox, or make its first.

        Adoption ignores the epoch for the E2B reason: the sandbox holds
        the files, so replacing it to fence an epoch deletes them. Image
        drift on a workspace is recorded and adopted; a function sandbox
        owns no disk, so drift replaces it.
        """
        image = self._image_for(spec)
        existing = await self._find(spec.sandbox_id)
        if existing is not None:
            drifted = existing.template != image or (
                existing.profile_digest != spec.profile_digest
            )
            if drifted and spec.kind is SandboxKind.FUNCTION:
                await self.destroy(existing.provider_id, deadline_at=spec.deadline_at)
            else:
                if drifted:
                    logger.info(
                        "workspace.floo.drift_tolerated",
                        sandbox_id=str(spec.sandbox_id),
                        recorded=existing.template or "<unstamped>",
                        configured=image,
                    )
                return ProviderInstance(
                    provider_id=existing.provider_id,
                    name=spec.name,
                    running=True,
                    storage_adopted=True,
                    profile_digest=spec.profile_digest,
                    template=existing.template,
                )

        app = await self._app_handle()
        profile = profile_for(spec.kind)
        size: dict[str, object] = {}
        if spec.size is not None:
            size = {"cpu": spec.size.cpu_count, "memory": spec.size.memory_mb}
        sandbox = await self._call(
            self._sdk.Sandbox.create,
            app=app,
            name=f"lemma-{spec.kind.value}-{spec.sandbox_id.hex}",
            image=self._sdk.Image.from_registry(image),
            env=dict(spec.env),
            timeout=self._config.sandbox_timeout_seconds,
            encrypted_ports=list(profile.published_ports),
            _experimental_persistent=True,
            **size,
        )
        self._sandboxes[sandbox.object_id] = sandbox
        await self._call(sandbox.set_tags, self._tags(spec, image))
        return ProviderInstance(
            provider_id=sandbox.object_id,
            name=spec.name,
            running=True,
            storage_adopted=False,
            profile_digest=spec.profile_digest,
            template=image,
        )

    async def inspect(
        self, name: str, *, deadline_at: datetime
    ) -> ProviderInstance | None:
        parsed = naming.parse_container_name(name)
        if parsed is None:
            return None
        sandbox_id, _, _ = parsed
        return await self._find(sandbox_id)

    async def wait_ready(
        self,
        instance: ProviderInstance,
        *,
        kind: SandboxKind,
        deadline_at: datetime,
    ) -> None:
        """Ready means the thing this kind's operations depend on answers.

        A workspace's operations go through the provider, so one command
        through the sandbox is the honest probe. A function's go through
        its runtime HTTP server, which no Floo start command launches:
        start it if the port does not answer, then wait for it.
        """
        sandbox = await self._connect(instance.provider_id)
        if kind is SandboxKind.WORKSPACE:
            await self._run(sandbox, ["true"], timeout=60)
            return
        port = profile_for(kind).runtime_port
        deadline = deadline_at.timestamp()
        started = False
        while True:
            if await self._port_answers(sandbox, port):
                return
            if not started:
                await self._run(
                    sandbox,
                    [
                        "sh",
                        "-c",
                        "nohup lemma-function-runtime serve "
                        f"--host 0.0.0.0 --port {port} "
                        ">/tmp/lemma-function-runtime.log 2>&1 &",
                    ],
                    timeout=60,
                )
                started = True
            if datetime.now(timezone.utc).timestamp() >= deadline:
                raise ProviderFailed(
                    f"floo sandbox {instance.provider_id} function runtime "
                    f"never answered on port {port}"
                )
            await asyncio.sleep(0.5)

    async def _port_answers(self, sandbox, port: int) -> bool:
        def probe() -> bool:
            import urllib.error
            import urllib.request

            tunnels = sandbox.tunnels()
            tunnel = tunnels.get(port)
            if tunnel is None:
                return False
            try:
                with urllib.request.urlopen(tunnel.url, timeout=5) as response:
                    return response.status < 500
            except urllib.error.HTTPError as exc:
                return exc.code < 500
            except Exception:
                return False

        return await asyncio.to_thread(probe)

    async def release(
        self,
        instance: ProviderInstance,
        *,
        kind: SandboxKind,
        deadline_at: datetime,
    ) -> None:
        """Pause, keeping the files. The next ensure resumes this sandbox."""
        sandbox = await self._connect(instance.provider_id)
        await self._call(sandbox._experimental_pause)

    async def destroy(self, name: str, *, deadline_at: datetime) -> None:
        """Terminate a sandbox, addressed by container name or Floo id."""
        instance = await self.inspect(name, deadline_at=deadline_at)
        provider_id = instance.provider_id if instance is not None else None
        if provider_id is None and naming.parse_container_name(name) is None:
            provider_id = name
        if provider_id is None:
            return
        sandbox = await self._connect(provider_id)
        try:
            await self._call(sandbox.terminate)
        except ProviderGone:
            pass
        self._sandboxes.pop(provider_id, None)

    async def find_volume(
        self, *, sandbox_id: UUID, deadline_at: datetime
    ) -> str | None:
        return None

    async def destroy_volume(self, name: str, *, deadline_at: datetime) -> None:
        return

    async def list_objects(
        self, *, deadline_at: datetime
    ) -> tuple[ProviderObject, ...]:
        """Every sandbox under this deployment's app, for reclamation."""
        app = await self._app_handle()
        found = await self._call(
            lambda: list(self._sdk.Sandbox.list(app_id=app.app_id))
        )
        objects: list[ProviderObject] = []
        for sandbox in found:
            tags = await self._call(sandbox.get_tags)
            raw_id = tags.get(TAG_SANDBOX_ID)
            if raw_id is None:
                continue  # not ours to reap
            try:
                sandbox_id: UUID | None = UUID(raw_id)
                epoch: int | None = int(tags.get(TAG_EPOCH, ""))
            except ValueError:
                sandbox_id, epoch = None, None
            objects.append(
                ProviderObject(
                    provider_id=sandbox.object_id,
                    name=sandbox.object_id,
                    sandbox_id=sandbox_id,
                    epoch=epoch,
                    running=True,
                )
            )
        return tuple(objects)

    async def close(self) -> None:
        return None

    # ------------------------------------------------------------------
    # Processes
    # ------------------------------------------------------------------

    async def _run(
        self,
        sandbox,
        argv: list[str],
        *,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        timeout: int | None = None,
    ) -> tuple[int, bytes, bytes]:
        """Run one command to completion; return (exit, stdout, stderr)."""

        def run() -> tuple[int, bytes, bytes]:
            process = sandbox.exec(
                *argv, workdir=cwd, env=env, timeout=timeout, text=False
            )
            stdout = process.stdout.read()
            stderr = process.stderr.read()
            return process.wait(), stdout, stderr

        return await self._call(run)

    async def start_process(
        self,
        instance: ProviderInstance,
        request: StartProcessRequest,
        *,
        deadline_at: datetime,
    ) -> str:
        sandbox = await self._connect(instance.provider_id)
        process_id = str(request.operation_id)
        await self._output.record_start(process_id)
        argv = (
            ["sh", "-c", request.shell_command]
            if request.shell_command is not None
            else list(request.argv or ())
        )
        command = request.shell_command or " ".join(request.argv or ())
        environment = {item.name: item.value for item in request.environment}
        timeout = max(
            1, int((deadline_at - datetime.now(timezone.utc)).total_seconds())
        )
        handle = await self._call(
            sandbox.exec,
            *argv,
            workdir=request.cwd,
            env=environment,
            timeout=timeout,
            text=False,
            pty=request.tty is not None,
        )
        if request.tty is not None:
            await self._call(
                handle._experimental_resize_pty, request.tty.rows, request.tty.cols
            )
        self._processes[process_id] = _RunningProcess(
            handle=handle,
            sandbox_id=instance.provider_id,
            cwd=request.cwd,
            command=command,
            tty=request.tty is not None,
            started_at=datetime.now(timezone.utc),
        )
        if request.initial_input:
            await self.send_process_input(
                instance,
                process_id=process_id,
                data=request.initial_input,
                deadline_at=deadline_at,
            )
        loop = asyncio.get_running_loop()
        for channel, stream in (
            (
                ProcessOutputChannel.PTY
                if request.tty is not None
                else ProcessOutputChannel.STDOUT,
                handle.stdout,
            ),
            (ProcessOutputChannel.STDERR, handle.stderr),
        ):
            if request.tty is not None and channel is ProcessOutputChannel.STDERR:
                continue  # a PTY merges the streams into stdout
            threading.Thread(
                target=self._pump,
                args=(loop, process_id, channel, stream),
                daemon=True,
            ).start()
        threading.Thread(
            target=self._watch, args=(loop, process_id, handle), daemon=True
        ).start()
        return process_id

    def _pump(self, loop, process_id: str, channel, stream) -> None:
        try:
            for chunk in stream:
                if chunk:
                    asyncio.run_coroutine_threadsafe(
                        self._output.append(
                            process_id, channel=channel, data=bytes(chunk)
                        ),
                        loop,
                    ).result()
        except Exception:
            logger.warning(
                "workspace.floo.output_pump_failed.degraded",
                process_id=process_id,
                exc_info=True,
            )

    def _watch(self, loop, process_id: str, handle) -> None:
        try:
            exit_code: int | None = handle.wait()
        except Exception:
            exit_code = None
        coroutine = (
            self._output.record_unknown(process_id)
            if exit_code is None
            else self._output.record_exit(process_id, exit_code=exit_code)
        )
        asyncio.run_coroutine_threadsafe(coroutine, loop).result()

    async def read_process_output(
        self,
        instance: ProviderInstance,
        *,
        process_id: str,
        after_sequence: int,
        wait_seconds: float,
        deadline_at: datetime,
    ) -> ProcessOutputSnapshot:
        snapshot = await self._output.read(
            process_id, after_sequence=after_sequence
        )
        if snapshot.chunks or wait_seconds <= 0 or snapshot.state in _FINISHED:
            return snapshot
        loop = asyncio.get_running_loop()
        deadline = loop.time() + wait_seconds
        interval = 0.1
        while (remaining := deadline - loop.time()) > 0:
            await asyncio.sleep(min(interval, remaining))
            interval = min(interval * 2, 1.0)
            snapshot = await self._output.read(
                process_id, after_sequence=after_sequence
            )
            if snapshot.chunks or snapshot.state in _FINISHED:
                break
        return snapshot

    def _process(self, process_id: str) -> _RunningProcess:
        process = self._processes.get(process_id)
        if process is None:
            raise SandboxProcessNotFound(
                f"process {process_id} is no longer tracked"
            )
        return process

    async def send_process_input(
        self,
        instance: ProviderInstance,
        *,
        process_id: str,
        data: bytes,
        deadline_at: datetime,
    ) -> None:
        process = self._process(process_id)

        def write() -> None:
            process.handle.stdin.write(data)
            process.handle.stdin.drain()

        await self._call(write)

    async def resize_process(
        self,
        instance: ProviderInstance,
        *,
        process_id: str,
        size: TerminalSize,
        deadline_at: datetime,
    ) -> None:
        process = self._process(process_id)
        if not process.tty:
            return
        await self._call(
            process.handle._experimental_resize_pty, size.rows, size.cols
        )

    async def terminate_process(
        self,
        instance: ProviderInstance,
        *,
        process_id: str,
        grace_seconds: float,
        deadline_at: datetime,
    ) -> None:
        """Kill the process by name inside the sandbox.

        The SDK exposes no per-command kill, so termination goes through
        the sandbox itself: signal the process group the command runs
        in. Already-gone is the outcome asked for.
        """
        process = self._process(process_id)
        sandbox = await self._connect(instance.provider_id)
        await self._run(
            sandbox,
            [
                "sh",
                "-c",
                f"pkill -TERM -f {shlex.quote(process.command)} || true; "
                f"sleep {max(0.0, grace_seconds)}; "
                f"pkill -KILL -f {shlex.quote(process.command)} || true",
            ],
            timeout=int(grace_seconds) + 30,
        )
        await self._output.record_cancelled(process_id)

    async def list_processes(
        self, instance: ProviderInstance, *, deadline_at: datetime
    ) -> tuple[ProcessDescriptor, ...]:
        descriptors: list[ProcessDescriptor] = []
        for process_id, process in list(self._processes.items()):
            if process.sandbox_id != instance.provider_id:
                continue
            recorded = await self._output.read_state(process_id)
            state, exit_code = recorded or (ProcessState.UNKNOWN, None)
            descriptors.append(
                ProcessDescriptor(
                    process_id=process_id,
                    state=state,
                    exit_code=exit_code,
                    started_at=process.started_at,
                    cwd=process.cwd,
                    command=process.command,
                    tty=process.tty,
                )
            )
        return tuple(descriptors)

    # ------------------------------------------------------------------
    # Filesystem
    # ------------------------------------------------------------------

    async def stat_file(
        self, instance: ProviderInstance, *, path: str, deadline_at: datetime
    ) -> FileStat:
        sandbox = await self._connect(instance.provider_id)
        info = await self._call(sandbox.filesystem.stat, path)
        return _to_stat(info)

    async def list_files(
        self, instance: ProviderInstance, *, path: str, deadline_at: datetime
    ) -> tuple[FileStat, ...]:
        sandbox = await self._connect(instance.provider_id)
        entries = await self._call(sandbox.filesystem.list_files, path)
        return tuple(_to_stat(entry) for entry in entries)

    async def create_directory(
        self, instance: ProviderInstance, *, path: str, deadline_at: datetime
    ) -> None:
        sandbox = await self._connect(instance.provider_id)
        await self._call(sandbox.filesystem.make_directory, path)

    async def open_file(
        self,
        instance: ProviderInstance,
        *,
        path: str,
        byte_range: ByteRange,
        deadline_at: datetime,
    ) -> AsyncIterator[bytes]:
        sandbox = await self._connect(instance.provider_id)
        data = await self._call(sandbox.filesystem.read_bytes, path)
        end = (
            None
            if byte_range.length is None
            else byte_range.offset + byte_range.length
        )
        yield data[byte_range.offset : end]

    async def write_file(
        self,
        instance: ProviderInstance,
        *,
        path: str,
        data: AsyncIterable[bytes],
        expected_sha256: str | None,
        deadline_at: datetime,
    ) -> FileStat:
        sandbox = await self._connect(instance.provider_id)
        if expected_sha256 is not None:
            # A precondition on what is already at the path, as the
            # contract states and the E2B provider implements.
            wanted = expected_sha256.removeprefix("sha256:")
            try:
                current = await self._call(sandbox.filesystem.read_bytes, path)
            except SandboxPathNotFound as exc:
                raise SandboxPathConflict(
                    f"{path} does not exist, so its content cannot match"
                ) from exc
            if hashlib.sha256(current).hexdigest() != wanted:
                raise SandboxPathConflict(f"{path} content does not match")
        payload = b"".join([chunk async for chunk in data])
        await self._call(sandbox.filesystem.write_bytes, payload, path)
        info = await self._call(sandbox.filesystem.stat, path)
        return _to_stat(info)

    async def move_file(
        self,
        instance: ProviderInstance,
        *,
        source: str,
        destination: str,
        deadline_at: datetime,
    ) -> None:
        sandbox = await self._connect(instance.provider_id)
        await self._run(
            sandbox, ["mv", "--", source, destination], timeout=60
        )

    async def delete_file(
        self,
        instance: ProviderInstance,
        *,
        path: str,
        recursive: bool,
        deadline_at: datetime,
    ) -> bool:
        sandbox = await self._connect(instance.provider_id)
        try:
            await self._call(
                sandbox.filesystem.remove, path, recursive=recursive
            )
        except SandboxPathNotFound:
            return False
        return True

    # ------------------------------------------------------------------
    # Python sessions: a pickle on disk, as on E2B
    # ------------------------------------------------------------------

    async def ensure_python_session(
        self, instance: ProviderInstance, request: CreatePythonSessionRequest
    ) -> None:
        return

    async def execute_python(
        self,
        instance: ProviderInstance,
        session: PythonSessionRef,
        request: ExecutePythonRequest,
    ) -> PythonResult:
        sandbox = await self._connect(instance.provider_id)
        state_path = f"/tmp/lemma-python-{session.session_id}.pkl"
        code_path = f"/tmp/lemma-python-{request.operation_id}.code"
        result_path = f"/tmp/lemma-python-{request.operation_id}.result"
        runner_path = f"/tmp/lemma-python-{request.operation_id}.py"
        await self._call(
            sandbox.filesystem.write_bytes, request.code.encode(), code_path
        )
        await self._call(
            sandbox.filesystem.write_bytes,
            PYTHON_RUNNER.format(
                state_path=state_path,
                code_path=code_path,
                result_path=result_path,
            ).encode(),
            runner_path,
        )
        timeout = max(
            1,
            int(
                (request.deadline_at - datetime.now(timezone.utc)).total_seconds()
            ),
        )
        exit_code, stdout, stderr = await self._run(
            sandbox,
            ["python3", runner_path],
            cwd=session.cwd,
            env={item.name: item.value for item in request.environment},
            timeout=timeout,
        )
        result: str | None = None
        try:
            raw = await self._call(sandbox.filesystem.read_bytes, result_path)
            result = raw.decode() or None
        except SandboxPathNotFound:
            pass
        failed = exit_code != 0
        return PythonResult(
            operation_id=request.operation_id,
            state=(
                PythonExecutionState.FAILED
                if failed
                else PythonExecutionState.SUCCEEDED
            ),
            stdout=stdout.decode(errors="replace"),
            stderr=stderr.decode(errors="replace"),
            result=result,
            error_name="ExecutionError" if failed else None,
            error_message=(stderr.decode(errors="replace") or None)
            if failed
            else None,
            traceback=None,
            output_truncated=False,
        )

    async def delete_python_session(
        self, instance: ProviderInstance, *, session_id: str, deadline_at: datetime
    ) -> None:
        sandbox = await self._connect(instance.provider_id)
        try:
            await self._call(
                sandbox.filesystem.remove, f"/tmp/lemma-python-{session_id}.pkl"
            )
        except SandboxPathNotFound:
            pass

    # ------------------------------------------------------------------
    # Reaching in
    # ------------------------------------------------------------------

    async def reach_port(
        self, instance: ProviderInstance, *, port: int, deadline_at: datetime
    ) -> SandboxEndpoint:
        """The sandbox's public HTTPS name for a port declared at create.

        Floo forwards only the profile's published ports, each on a
        public name with no traffic token, so ``public`` says so rather
        than letting a caller assume a private address.
        """
        sandbox = await self._connect(instance.provider_id)
        tunnels = await self._call(sandbox.tunnels)
        tunnel = tunnels.get(port)
        if tunnel is None:
            raise ProviderRejected(
                f"port {port} was not declared when this sandbox was "
                "created; Floo forwards only the profile's published ports"
            )
        return SandboxEndpoint(url=tunnel.url, headers={}, public=True)

    async def deliver_secret(
        self,
        instance: ProviderInstance,
        *,
        path: str,
        value: bytes,
        deadline_at: datetime,
    ) -> None:
        """Write through the SDK, then narrow to its owner, as on E2B."""
        directory, _, name = path.rpartition("/")
        if not name:
            raise ProviderRejected(f"{path!r} does not name a file")
        sandbox = await self._connect(instance.provider_id)
        if directory:
            await self._run(
                sandbox,
                [
                    "sh",
                    "-c",
                    f"mkdir -p {shlex.quote(directory)} && "
                    f"chmod 700 {shlex.quote(directory)}",
                ],
                timeout=60,
            )
        await self._call(sandbox.filesystem.write_bytes, value, path)
        await self._run(
            sandbox, ["chmod", "600", path], timeout=60
        )


def _to_stat(info) -> FileStat:
    kind_name = str(getattr(info, "type", "")).lower()
    if "dir" in kind_name:
        kind = FileKind.DIRECTORY
    elif "link" in kind_name or "symlink" in kind_name:
        kind = FileKind.SYMLINK
    else:
        kind = FileKind.FILE
    modified = getattr(info, "modified_time", 0) or 0
    return FileStat(
        path=info.path,
        kind=kind,
        size_bytes=int(getattr(info, "size", 0) or 0),
        modified_at=datetime.fromtimestamp(modified, tz=timezone.utc),
        mode=int(
            getattr(info, "mode", 0)
            or (0o755 if kind is FileKind.DIRECTORY else 0o644)
        ),
    )
