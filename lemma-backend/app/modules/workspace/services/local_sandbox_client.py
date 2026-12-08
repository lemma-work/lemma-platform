"""A drop-in replacement for ``LocalSandboxClient``, backed by this module.

Deliberately shaped as a client rather than a new session type. The session
above it -- its output cursor, its backpressure handling, its process
collection loop, its deterministic python-session ids -- is subtle code that
works, and rewriting it to reach a different provider would have risked all of
it to change one dependency. Matching the client surface instead means the
session is untouched and only the object behind ``self.client`` differs.

``logical_id`` is the sandbox id. That equality is not a coincidence: the
migration set each backfilled default workspace's id to the user id precisely
so every existing caller keeps addressing the same sandbox.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sandbox_runtime.protocol import (
    EnvironmentVariable,
    ProcessOutputSnapshot,
    ProcessState,
    StartProcessRequest,
    TerminalSize,
)

from sandbox_runtime.protocol import (
    FunctionRuntimeLease,
    RuntimeRequestHeader,
    PortAccessGrant,
    PortProtocol,
    SandboxKey,
    WorkloadKind,
)

from app.core.config import settings
from app.core.log.log import get_logger
from app.modules.workspace.config import workspace_settings
from app.modules.workspace.providers.base import (
    ProviderFailed,
    ProviderGone,
    ProviderNotReady,
    ProviderRejected,
)
from app.modules.workspace.domain.sandbox import (
    SandboxHandle,
    SandboxKind,
    SandboxOwnerKind,
)
from app.modules.workspace.providers.base import ProviderInstance
from app.modules.workspace.providers.profiles import FUNCTION_RUNTIME_PORT
from app.modules.workspace.providers.runtime_client import RuntimeState
from app.modules.workspace.services.port_access import PortAccessSigner, PortGrant
from app.modules.workspace.services.local_sandbox_files import (
    LocalSandboxFilesMixin,
)
from app.modules.workspace.services.sandbox_service import SandboxService
from app.modules.workspace.domain.host_functions import (
    HOST_FUNCTION_SLUG,
    host_function_sandbox_id,
)
from app.modules.workspace.services.function_runtime_target import (
    function_runtime_profile,
    functions_run_on_host,
)


logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class LocalProcessRef:
    """What the session actually reads off a started process.

    Deliberately not ``sandbox_runtime.protocol.ProcessRef``: that type requires an
    allocation id, an allocation epoch, and a sandbox key, which are the exact
    concepts this module replaced with an epoch in the container name.
    Reusing it would have meant fabricating three fields to satisfy a shape
    nothing here believes in. The session never type-checks, it only reads.
    """

    operation_id: UUID
    state: ProcessState
    provider_process_id: str | None = None
    exit_code: int | None = None
    cwd: str | None = None
    tty: TerminalSize | None = None
    started_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class LocalSandboxHandle:
    """What callers read off an ensured sandbox.

    `ready` is the field that matters and the one easiest to omit: the function
    route resolver branches on it, and a handle without it raises an
    AttributeError that no handler catches, so the run fails with a generic
    message and nothing in the logs. Anything this client returns in place of
    the sandbox runtime's handle has to carry the same surface.
    """

    sandbox_id: UUID
    ready: bool
    allocation_id: UUID
    allocation_epoch: int
    storage_generation: int
    retry_after_ms: int | None = None


class LocalSandboxClient(LocalSandboxFilesMixin):
    """Speaks the sandbox client surface over the local sandbox service."""

    def __init__(self, service: SandboxService) -> None:
        self._service = service

    async def __aenter__(self) -> "LocalSandboxClient":
        return self

    async def __aexit__(self, *_args: object) -> None:
        await self.close()

    # ------------------------------------------------------------------
    # Addressing
    # ------------------------------------------------------------------

    async def _ensure_row(self, logical_id: UUID, workload_kind=None) -> UUID:
        """Make sure a sandbox row exists for what the caller is addressing.

        Workspaces are backfilled per user, but a pod's function runtime is
        created on first invocation -- there is no moment before that when the
        pod is known to need one. The id is pinned to the pod id, matching the
        logical id the sandbox runtime used, so an already-running function sandbox is
        recognised rather than duplicated.
        """
        if _is_function(workload_kind):
            if functions_run_on_host():
                # Its own row beside the sandbox fabric's, so switching where
                # functions run never adopts the other fabric's sandbox.
                sandbox = await self._service.resolve(
                    kind=SandboxKind.FUNCTION,
                    owner_kind=SandboxOwnerKind.POD,
                    owner_id=logical_id,
                    slug=HOST_FUNCTION_SLUG,
                    sandbox_id=host_function_sandbox_id(logical_id),
                )
                return sandbox.id
            sandbox = await self._service.resolve(
                kind=SandboxKind.FUNCTION,
                owner_kind=SandboxOwnerKind.POD,
                owner_id=logical_id,
                sandbox_id=logical_id,
            )
            return sandbox.id
        return logical_id

    @staticmethod
    def _addressed(workload_kind, logical_id: UUID) -> UUID:
        """The sandbox an existing-sandbox call addresses, without making a row."""
        if _is_function(workload_kind) and functions_run_on_host():
            return host_function_sandbox_id(logical_id)
        return logical_id

    async def _instance(
        self, logical_id: UUID
    ) -> tuple[SandboxHandle, ProviderInstance]:
        handle = await self._service.ensure(logical_id)
        return handle, ProviderInstance(
            provider_id=handle.provider_id, name=handle.provider_id, running=True
        )

    @property
    def _provider(self):
        return self._service._provider

    # ------------------------------------------------------------------
    # Processes
    # ------------------------------------------------------------------

    async def start_process(
        self,
        workload_kind,
        logical_id: UUID,
        *,
        operation_id: UUID,
        deadline_at: datetime,
        cwd: str,
        shell_command: str | None = None,
        argv: tuple[str, ...] | None = None,
        environment: tuple[EnvironmentVariable, ...] = (),
        tty: TerminalSize | None = None,
        output_limit_bytes: int = 1024 * 1024,
        initial_input: bytes | None = None,
    ) -> LocalProcessRef:
        del workload_kind
        handle, instance = await self._instance(logical_id)
        del handle
        request = StartProcessRequest(
            operation_id=operation_id,
            shell_command=shell_command,
            argv=argv,
            cwd=cwd,
            environment=environment,
            tty=tty,
            output_limit_bytes=output_limit_bytes,
            deadline_at=deadline_at,
            initial_input=initial_input,
        )
        try:
            provider_process_id = await self._provider.start_process(
                instance, request, deadline_at=deadline_at
            )
        except ProviderGone:
            # Definitive, and the caller's recovery is to re-ensure. Drop the
            # remembered handle first or the re-ensure hands back this same
            # dead one until the reuse window lapses.
            self._service.forget(logical_id)
            raise
        return LocalProcessRef(
            operation_id=operation_id,
            provider_process_id=provider_process_id,
            state=ProcessState.RUNNING,
            cwd=cwd,
            tty=tty,
        )

    async def read_process_output(
        self,
        workload_kind,
        logical_id: UUID,
        operation_id: UUID,
        *,
        deadline_at: datetime,
        after_sequence: int = 0,
        wait_seconds: float = 0,
    ) -> ProcessOutputSnapshot:
        del workload_kind
        _, instance = await self._instance(logical_id)
        try:
            return await self._provider.read_process_output(
                instance,
                process_id=self._process_id(logical_id, operation_id),
                after_sequence=after_sequence,
                wait_seconds=wait_seconds,
                deadline_at=deadline_at,
            )
        except ProviderGone:
            self._service.forget(logical_id)
            raise

    async def send_process_input(
        self,
        workload_kind,
        logical_id: UUID,
        operation_id: UUID,
        data: bytes,
        *,
        deadline_at: datetime,
    ) -> None:
        del workload_kind
        _, instance = await self._instance(logical_id)
        await self._provider.send_process_input(
            instance,
            process_id=self._process_id(logical_id, operation_id),
            data=data,
            deadline_at=deadline_at,
        )

    async def resize_process(
        self,
        workload_kind,
        logical_id: UUID,
        operation_id: UUID,
        size: TerminalSize,
        *,
        deadline_at: datetime,
    ) -> None:
        del workload_kind
        _, instance = await self._instance(logical_id)
        await self._provider.resize_process(
            instance,
            process_id=self._process_id(logical_id, operation_id),
            size=size,
            deadline_at=deadline_at,
        )

    async def terminate_process(
        self,
        workload_kind,
        logical_id: UUID,
        operation_id: UUID,
        *,
        deadline_at: datetime,
        grace_seconds: float = 5.0,
    ) -> LocalProcessRef:
        del workload_kind
        _, instance = await self._instance(logical_id)
        await self._provider.terminate_process(
            instance,
            process_id=self._process_id(logical_id, operation_id),
            grace_seconds=grace_seconds,
            deadline_at=deadline_at,
        )
        return LocalProcessRef(
            operation_id=operation_id,
            state=ProcessState.CANCELLED,
        )

    async def list_processes(
        self, workload_kind, logical_id: UUID
    ) -> tuple[LocalProcessRef, ...]:
        """Ask the sandbox what it is running.

        This deliberately holds no local process map. The backend builds a
        fresh client on every tool call, so anything remembered here would
        always be empty, and a second replica would answer differently from
        the first. The sandbox runtime is the only honest source.
        """
        del workload_kind
        _, instance = await self._instance(logical_id)
        running = await self._provider.list_processes(
            instance, deadline_at=_deadline(30)
        )
        return tuple(
            LocalProcessRef(
                operation_id=UUID(descriptor.process_id),
                provider_process_id=descriptor.process_id,
                state=descriptor.state,
                exit_code=descriptor.exit_code,
                started_at=descriptor.started_at,
            )
            for descriptor in running
        )

    async def runtime_state(
        self, workload_kind, logical_id: UUID
    ) -> RuntimeState | None:
        """What the sandbox's runtime is running, or None without an HTTP one.

        None on a fabric whose sandboxes serve no runtime of their own (E2B, a
        host sandbox): there is no server there to be stale.
        """
        del workload_kind
        read = getattr(self._provider, "runtime_state", None)
        if read is None:
            return None
        _, instance = await self._instance(logical_id)
        return await read(instance, deadline_at=_deadline(30))

    @staticmethod
    def _process_id(logical_id: UUID, operation_id: UUID) -> str:
        # The runtime keys a process by the operation id it was handed, so the
        # caller's id is the handle and no mapping is needed.
        del logical_id
        return str(operation_id)

    # ------------------------------------------------------------------
    # Ports
    # ------------------------------------------------------------------

    async def create_port_access(
        self,
        workload_kind,
        logical_id: UUID,
        port: int,
        *,
        protocol=None,
        expires_at: datetime,
    ) -> PortAccessGrant:
        # Ensuring first is deliberate: a grant for a sandbox that is not
        # running would hand back a URL that 502s until something else
        # happens to start it.
        await self._service.ensure(logical_id)
        token = self._signer().sign(
            PortGrant(sandbox_id=logical_id, port=port, expires_at=expires_at)
        )
        base = (workspace_settings.port_access_url or settings.api_url).rstrip("/")
        return PortAccessGrant(
            key=SandboxKey(
                workload_kind=workload_kind or WorkloadKind.WORKSPACE,
                logical_id=logical_id,
            ),
            port=port,
            protocol=protocol or PortProtocol.HTTP,
            url=f"{base}/public/machine-ports/{token}/",
            expires_at=expires_at,
        )

    async def lease_function_runtime(
        self,
        logical_id: UUID,
        *,
        required_valid_until: datetime,
        deadline_at: datetime,
    ) -> FunctionRuntimeLease:
        """Where a pod's function runtime can be reached, and for how long.

        The expiry must sit meaningfully *beyond* what the caller asked for.
        The endpoint cache subtracts a refresh headroom from the remaining
        lifetime to decide how long it may cache, so a lease expiring exactly
        at the caller's deadline leaves nothing to cache and is rejected --
        which under concurrency fails the invocations that joined the cache
        rather than minting their own.

        Being generous is safe here in a way it was not before. the sandbox runtime
        treated a lease as activity, so a long horizon kept idle function
        sandboxes alive; here activity is recorded when a sandbox is used, and
        the expiry only bounds caching.
        """
        sandbox_id = await self._ensure_row(logical_id, WorkloadKind.FUNCTION)
        handle = await self._service.ensure(sandbox_id)
        _, instance = await self._instance(sandbox_id)
        endpoint = await self._provider.reach_port(
            instance, port=FUNCTION_RUNTIME_PORT, deadline_at=deadline_at
        )
        return FunctionRuntimeLease(
            logical_id=logical_id,
            allocation_id=logical_id,
            allocation_epoch=handle.epoch,
            profile=function_runtime_profile(),
            url=endpoint.url.rstrip("/") + "/",
            # Whatever the fabric's own door needs -- an E2B traffic token, a
            # preview token -- rather than the empty tuple this always was. A
            # provider that needs no header still returns none.
            request_headers=tuple(
                RuntimeRequestHeader(name=name, value=value)
                for name, value in endpoint.headers.items()
            ),
            expires_at=max(required_valid_until, datetime.now(timezone.utc))
            + timedelta(seconds=_LEASE_HEADROOM_SECONDS),
        )

    def _signer(self) -> PortAccessSigner:
        key = workspace_settings.runtime_credential_key
        if not key:
            raise RuntimeError(
                "WORKSPACE_RUNTIME_CREDENTIAL_KEY is required to sign port access"
            )
        return PortAccessSigner(key=key.encode())

    # ------------------------------------------------------------------
    # Lifecycle passthrough
    # ------------------------------------------------------------------

    async def ensure_sandbox(
        self,
        workload_kind,
        logical_id: UUID,
        *,
        profile=None,
        admission_class=None,
        deadline_at: datetime | None = None,
        verify_ready: bool = False,
    ):
        # The profile and admission class are the manager's vocabulary. Here
        # the profile lives on the sandbox row and admission is a semaphore,
        # so both are accepted and ignored rather than reshaping every caller.
        del profile, admission_class
        sandbox_id = await self._ensure_row(logical_id, workload_kind)
        handle = await self._service.ensure(sandbox_id)
        if verify_ready:
            handle = await self._verified(
                logical_id, sandbox_id, handle, workload_kind, deadline_at=deadline_at
            )
        return LocalSandboxHandle(
            sandbox_id=handle.sandbox_id,
            ready=True,
            allocation_id=handle.sandbox_id,
            allocation_epoch=handle.epoch,
            storage_generation=handle.storage_generation,
        )

    async def _verified(
        self, logical_id, sandbox_id, handle, workload_kind, *, deadline_at
    ):
        """Prove an adopted sandbox serves, and replace it once if it does not.

        `ensure` returning a handle used to be treated as proof of readiness --
        "`ensure` only returns once the sandbox is serving, so a handle here is
        by definition ready". That holds for a sandbox it *created*. For one it
        *adopted* it does not: adoption asks the provider whether the sandbox is
        running, and on a VM the process inside can die without changing that
        answer. A function sandbox in exactly that state served 502 to every
        dispatch for 100 minutes while adoption kept accepting it.

        Only reached when the caller asks (`verify_ready`), which today is the
        function resolver on an endpoint-cache miss -- so this costs one probe
        per reuse window, not one per dispatch.

        Replaced once, not retried: the same dead sandbox would fail the same way
        forever, and a function sandbox holds no files, so rebuilding it costs a
        cold start and nothing else.

        That last clause is why the recovery branches on kind. It is only true
        of a function sandbox. A workspace owns the user's disk -- on a
        SANDBOX_NATIVE provider the sandbox *is* the disk -- so the same
        recovery would answer a twenty-second readiness failure by deleting
        everything the user had. `kind` was already computed here and simply
        never consulted, which left that one call away from happening the first
        time any caller asked a workspace to verify.
        """
        deadline = deadline_at or datetime.now(timezone.utc) + timedelta(seconds=30)
        kind = (
            SandboxKind.FUNCTION
            if _is_function(workload_kind)
            else SandboxKind.WORKSPACE
        )
        _, instance = await self._instance(sandbox_id)
        try:
            await self._provider.wait_ready(instance, kind=kind, deadline_at=deadline)
            return handle
        except (ProviderNotReady, ProviderRejected, ProviderFailed) as exc:
            logger.warning(
                "workspace.local_sandbox_client.adopted_sandbox_not_serving",
                sandbox_id=str(sandbox_id),
                error_type=type(exc).__name__,
                kind=kind.value,
            )
        self._service.forget(sandbox_id)
        if kind is not SandboxKind.FUNCTION:
            # Re-ensure without destroying. Forgetting the handle is enough to
            # send the next ensure back to the provider, which resumes a paused
            # sandbox or provisions a replacement if it has genuinely gone --
            # and if it is merely slow to answer, the disk is still there when
            # it does.
            return await self._service.ensure(sandbox_id)
        await self._service.destroy(sandbox_id)
        await self._ensure_row(logical_id, workload_kind)
        return await self._service.ensure(sandbox_id)

    async def inspect_sandbox(self, workload_kind, logical_id: UUID):
        """Report the sandbox without provisioning it.

        Returns the same handle shape as `ensure_sandbox` rather than the
        database row: callers branch on `.ready`, and handing back a row makes
        that an AttributeError far from here.
        """
        sandbox_id = self._addressed(workload_kind, logical_id)
        info = await self._service.describe(sandbox_id)
        if info is None:
            return None
        return LocalSandboxHandle(
            sandbox_id=sandbox_id,
            ready=info.status == "RUNNING",
            allocation_id=sandbox_id,
            allocation_epoch=info.allocation_epoch or 1,
            storage_generation=info.storage_generation or 1,
        )

    async def release_sandbox(
        self, workload_kind, logical_id: UUID, *, deadline_at: datetime | None = None
    ) -> None:
        del deadline_at
        await self._service.release(self._addressed(workload_kind, logical_id))

    async def destroy_sandbox(
        self,
        workload_kind,
        logical_id: UUID,
        *,
        deadline_at: datetime | None = None,
        expected_epoch: int | None = None,
    ) -> bool:
        """Destroy the sandbox, or only the incarnation at ``expected_epoch``.

        Returns False when the sandbox has already moved past that epoch, in
        which case nothing was destroyed: the caller's handle names a sandbox
        that is gone, and its replacement is not the caller's to destroy.
        """
        del deadline_at
        return await self._service.destroy(
            self._addressed(workload_kind, logical_id), expected_epoch=expected_epoch
        )

    async def close(self) -> None:
        # The provider outlives any one client; disposal is the service's job.
        return None


# Beyond whatever the caller asked for, so the endpoint cache has room to
# cache after subtracting its refresh headroom (30s by default).
_LEASE_HEADROOM_SECONDS = 300


def _is_function(workload_kind) -> bool:
    return str(getattr(workload_kind, "value", workload_kind)).lower() == "function"


def _deadline(seconds: float) -> datetime:
    return datetime.now(timezone.utc) + timedelta(seconds=seconds)
