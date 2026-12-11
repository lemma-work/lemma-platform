from __future__ import annotations

import asyncio
from collections import OrderedDict
from datetime import datetime, timezone
import os
from pathlib import Path
import signal
import sys
from typing import Callable, TypeVar
from uuid import UUID

from sandbox_runtime.tasks import create_background_task, create_inherited_task

from .run_scratch import read_run_logs, remove_run_scratch, run_scratch_root
from .runtime_models import (
    DEADLINE_MESSAGE,
    MAX_LOG_BYTES,
    WORKER_FRAME_LIMIT_BYTES,
    FunctionSchemaSet,
    RuntimeFailure,
    WorkerReady,
    WorkerRequest,
    WorkerResponse,
)

_Frame = TypeVar("_Frame")

#: A reply this large is read only while holding one of ``LARGE_FRAME_SLOTS``.
#: Reading and parsing a frame holds it about three times over at once -- the
#: reader's buffer, the bytes taken from it, the parsed reply -- so with a
#: frame per worker in flight the peak was that times every worker. Capped, it
#: is that times the slots, whatever the worker count; a frame waiting for a
#: slot stays in its worker's pipe, which blocks the worker, not the server.
LARGE_FRAME_BYTES = 1024 * 1024
LARGE_FRAME_SLOTS = 4


class RuntimeOverloaded(TimeoutError):
    """No worker came free before the invocation's deadline.

    Raised only after waiting, never on first contact with a full budget: a
    burst wider than the sandbox's workers used to fail its overflow instantly,
    though those runs had done nothing at all. The function never started, so
    the run is safe to retry, and the backend reports it in those terms. A
    ``TimeoutError`` because the deadline is what actually ran out.
    """


class WorkerBudgetExhausted(RuntimeError):
    """Every worker slot is reserved right now; the caller decides whether to wait."""


class WorkerProtocolError(RuntimeError):
    pass


async def read_frame(
    stream: asyncio.StreamReader,
    parse: Callable[[bytes], _Frame],
    *,
    large_frames: asyncio.Semaphore,
) -> _Frame | None:
    """Read one frame -- its length on a line, then that many bytes -- and parse it.

    ``None`` when the worker closed its output before a frame began. A large
    frame is read and parsed only while holding a slot of ``large_frames``.
    """

    header = await stream.readline()
    if not header:
        return None
    try:
        size = int(header)
    except ValueError:
        raise WorkerProtocolError("revision worker sent a malformed frame") from None
    if size < 0 or size > WORKER_FRAME_LIMIT_BYTES:
        raise WorkerProtocolError(
            f"revision worker reply of {size} bytes exceeds "
            f"{WORKER_FRAME_LIMIT_BYTES} bytes"
        )
    try:
        if size < LARGE_FRAME_BYTES:
            return parse(await stream.readexactly(size))
        async with large_frames:
            return parse(await stream.readexactly(size))
    except asyncio.IncompleteReadError:
        raise WorkerProtocolError("revision worker exited mid-reply") from None


_OVERLOADED_MESSAGE = (
    "no function worker came free before the deadline; the function never started"
)


class WorkerBudget:
    """The sandbox-wide ceiling on worker processes, and a way to wait for one.

    ``reserve`` never blocks, because its caller has a cheaper option than
    waiting -- closing another revision's idle worker -- and must try that
    first. A caller that then has to wait snapshots ``generation`` *before* its
    failed attempt and hands it to ``wait_for_capacity``, so a slot freed
    between the attempt and the wait is not slept through.
    """

    def __init__(self, maximum: int) -> None:
        if maximum < 1:
            raise ValueError("function runtime worker maximum must be positive")
        self.maximum = maximum
        self._reserved = 0
        self._generation = 0
        self._changed = asyncio.Condition()
        #: Sandbox-wide, like the worker ceiling: see ``LARGE_FRAME_SLOTS``.
        self.large_frames = asyncio.Semaphore(LARGE_FRAME_SLOTS)

    @property
    def generation(self) -> int:
        return self._generation

    async def reserve(self) -> None:
        async with self._changed:
            if self._reserved >= self.maximum:
                raise WorkerBudgetExhausted(
                    "function runtime worker safety ceiling is exhausted"
                )
            self._reserved += 1

    async def release(self) -> None:
        async with self._changed:
            self._reserved = max(0, self._reserved - 1)
            self._signal_locked()

    async def worker_idle(self) -> None:
        """A busy worker went idle: reusable by its revision, reclaimable by others."""
        async with self._changed:
            self._signal_locked()

    async def wait_for_capacity(self, *, since: int, deadline_at: datetime) -> None:
        remaining = (deadline_at - datetime.now(timezone.utc)).total_seconds()
        if remaining <= 0:
            raise RuntimeOverloaded(_OVERLOADED_MESSAGE)
        async with self._changed:
            try:
                await asyncio.wait_for(
                    self._changed.wait_for(lambda: self._generation != since),
                    timeout=remaining,
                )
            except TimeoutError:
                raise RuntimeOverloaded(_OVERLOADED_MESSAGE) from None

    def _signal_locked(self) -> None:
        self._generation += 1
        self._changed.notify_all()


class RevisionWorker:
    def __init__(
        self,
        process: asyncio.subprocess.Process,
        *,
        stderr_task: asyncio.Task[None],
        budget: WorkerBudget,
        schemas: FunctionSchemaSet | None,
    ) -> None:
        self._process = process
        self._stderr_task = stderr_task
        self._budget = budget
        self._schemas = schemas
        self._closed = False

    @classmethod
    async def start(
        cls,
        root: Path,
        *,
        budget: WorkerBudget,
        deadline_at: datetime,
    ) -> RevisionWorker:
        if deadline_at <= datetime.now(timezone.utc):
            raise TimeoutError("function execution deadline elapsed")
        await budget.reserve()
        process: asyncio.subprocess.Process | None = None
        stderr_task: asyncio.Task[None] | None = None
        try:
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                # A runtime started without site-packages (the host pack's,
                # whose interpreter's site-packages are the backend's) starts
                # its workers the same way; PYTHONPATH carries the rest.
                *(("-S",) if sys.flags.no_site else ()),
                "-m",
                "sandbox_runtime.function.worker",
                "--serve",
                "--artifact-root",
                str(root),
                # Read here, before the worker exists: one that read its own
                # parent after this runtime died would watch the wrong one.
                "--runtime-pid",
                str(os.getpid()),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                start_new_session=True,
            )
            assert process.stderr is not None
            stderr_task = create_background_task(cls._discard_stderr(process.stderr))
            assert process.stdout is not None
            remaining = (deadline_at - datetime.now(timezone.utc)).total_seconds()
            ready = await asyncio.wait_for(
                read_frame(
                    process.stdout,
                    WorkerReady.model_validate_json,
                    large_frames=budget.large_frames,
                ),
                timeout=max(0.01, remaining),
            )
            if ready is None:
                raise WorkerProtocolError("revision worker exited before readiness")
            if not ready.ready:
                message = ready.error.message if ready.error is not None else "unknown"
                raise WorkerProtocolError(f"revision worker failed to load: {message}")
            return cls(
                process,
                stderr_task=stderr_task,
                budget=budget,
                schemas=ready.schemas,
            )
        except BaseException:
            if process is not None:
                await cls._stop_process(process)
            if stderr_task is not None:
                stderr_task.cancel()
                await asyncio.gather(stderr_task, return_exceptions=True)
            await budget.release()
            raise

    async def execute(
        self,
        request: WorkerRequest,
        *,
        deadline_at: datetime,
    ) -> WorkerResponse:
        if self._closed or self._process.returncode is not None:
            raise WorkerProtocolError("revision worker is not running")
        remaining = (deadline_at - datetime.now(timezone.utc)).total_seconds()
        if remaining <= 0:
            raise TimeoutError("function execution deadline elapsed")
        assert self._process.stdin is not None
        assert self._process.stdout is not None
        self._process.stdin.write(request.model_dump_json().encode() + b"\n")
        await self._process.stdin.drain()
        try:
            response = await asyncio.wait_for(
                read_frame(
                    self._process.stdout,
                    WorkerResponse.model_validate_json,
                    large_frames=self._budget.large_frames,
                ),
                timeout=remaining,
            )
        except ValueError as exc:
            # A header line past the reader's limit: not this protocol.
            raise WorkerProtocolError("revision worker sent a malformed frame") from exc
        if response is None:
            raise WorkerProtocolError("revision worker exited without a response")
        return response

    @property
    def healthy(self) -> bool:
        return not self._closed and self._process.returncode is None

    @property
    def schemas(self) -> FunctionSchemaSet:
        if self._schemas is None:
            raise WorkerProtocolError("revision worker did not return schemas")
        return self._schemas

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        await self._stop_process(self._process)
        self._stderr_task.cancel()
        await asyncio.gather(self._stderr_task, return_exceptions=True)
        await self._budget.release()

    @staticmethod
    async def _discard_stderr(stream: asyncio.StreamReader) -> None:
        while await stream.read(65536):
            pass

    @staticmethod
    async def _stop_process(process: asyncio.subprocess.Process) -> None:
        if process.returncode is not None:
            return
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        try:
            await asyncio.wait_for(process.wait(), timeout=2)
        except TimeoutError:
            if process.returncode is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await process.wait()


class RevisionWorkerPool:
    def __init__(
        self,
        root: Path,
        *,
        budget: WorkerBudget,
    ) -> None:
        self._root = root
        self._budget = budget
        self._idle: list[RevisionWorker] = []
        self._workers: set[RevisionWorker] = set()
        self._bootstrap_task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()

    @property
    def root(self) -> Path:
        return self._root

    async def acquire(self, *, deadline_at: datetime) -> RevisionWorker:
        bootstrap: asyncio.Task[None] | None = None
        selected: RevisionWorker | None = None
        stale: list[RevisionWorker] = []
        async with self._lock:
            while self._idle:
                worker = self._idle.pop()
                if worker.healthy:
                    selected = worker
                    break
                self._workers.discard(worker)
                stale.append(worker)
            if selected is None and not self._workers:
                if self._bootstrap_task is None:
                    self._bootstrap_task = create_inherited_task(
                        self._bootstrap(deadline_at)
                    )
                bootstrap = self._bootstrap_task
        await asyncio.gather(*(worker.close() for worker in stale))
        if selected is not None:
            return selected
        if bootstrap is not None:
            await asyncio.shield(bootstrap)
            stale = []
            async with self._lock:
                while self._idle:
                    worker = self._idle.pop()
                    if worker.healthy:
                        selected = worker
                        break
                    self._workers.discard(worker)
                    stale.append(worker)
            await asyncio.gather(*(worker.close() for worker in stale))
            if selected is not None:
                return selected
        worker = await RevisionWorker.start(
            self._root,
            budget=self._budget,
            deadline_at=deadline_at,
        )
        async with self._lock:
            self._workers.add(worker)
        return worker

    async def release(self, worker: RevisionWorker) -> None:
        async with self._lock:
            reusable = worker in self._workers and worker.healthy
            if reusable:
                self._idle.append(worker)
            else:
                self._workers.discard(worker)
        if reusable:
            await self._budget.worker_idle()
            return
        await worker.close()

    async def discard(self, worker: RevisionWorker) -> None:
        async with self._lock:
            self._workers.discard(worker)
            if worker in self._idle:
                self._idle.remove(worker)
        await worker.close()

    async def reclaim_idle(self, *, limit: int = 1) -> int:
        """Close up to ``limit`` idle workers and return released capacity.

        Active workers are never selected. The registry uses this when another
        revision needs capacity from the sandbox-wide worker budget.
        """

        if limit < 1:
            return 0
        async with self._lock:
            selected = tuple(self._idle[-limit:])
            if selected:
                del self._idle[-len(selected) :]
                for worker in selected:
                    self._workers.discard(worker)
        await asyncio.gather(*(worker.close() for worker in selected))
        return len(selected)

    async def close(self) -> None:
        async with self._lock:
            bootstrap = self._bootstrap_task
            self._bootstrap_task = None
            workers = tuple(self._workers)
            self._workers.clear()
            self._idle.clear()
        if bootstrap is not None and not bootstrap.done():
            bootstrap.cancel()
            await asyncio.gather(bootstrap, return_exceptions=True)
        await asyncio.gather(*(worker.close() for worker in workers))

    async def _bootstrap(self, deadline_at: datetime) -> None:
        task = asyncio.current_task()
        try:
            result = await RevisionWorker.start(
                self._root,
                budget=self._budget,
                deadline_at=deadline_at,
            )
            async with self._lock:
                self._workers.add(result)
                self._idle.append(result)
        finally:
            async with self._lock:
                if self._bootstrap_task is task:
                    self._bootstrap_task = None


class RevisionWorkerRegistry:
    def __init__(
        self,
        *,
        max_workers: int = 32,
        max_cached_revisions: int = 16,
    ) -> None:
        if max_cached_revisions < 1:
            raise ValueError("function runtime revision cache maximum must be positive")
        self._budget = WorkerBudget(max_workers)
        self._max_cached_revisions = max_cached_revisions
        self._pools: OrderedDict[tuple[UUID, str], RevisionWorkerPool] = OrderedDict()
        self._pool_leases: dict[tuple[UUID, str], int] = {}
        self._active: dict[UUID, tuple[RevisionWorkerPool, RevisionWorker]] = {}
        self._lock = asyncio.Lock()
        self._scratch_root = run_scratch_root()

    def artifact_roots(self) -> frozenset[Path]:
        """Every revision a pool may still start a worker from.

        The artifact cache must not evict these: an idle pool starts its next
        worker from the same directory.
        """

        return frozenset(pool.root.resolve() for pool in tuple(self._pools.values()))

    async def execute(
        self,
        *,
        function_id: UUID,
        revision_hash: str,
        artifact_root: Path,
        run_id: UUID,
        request: WorkerRequest,
        deadline_at: datetime,
    ) -> WorkerResponse:
        key = (function_id, revision_hash)
        evicted: tuple[RevisionWorkerPool, ...] = ()
        async with self._lock:
            pool = self._pools.get(key)
            if pool is None:
                evicted = self._evict_idle_pools_locked(
                    target_size=self._max_cached_revisions - 1
                )
                pool = RevisionWorkerPool(
                    artifact_root,
                    budget=self._budget,
                )
                self._pools[key] = pool
            self._pools.move_to_end(key)
            self._pool_leases[key] = self._pool_leases.get(key, 0) + 1
        await asyncio.gather(*(item.close() for item in evicted))

        worker: RevisionWorker | None = None
        reusable = False
        try:
            worker = await self._acquire_worker(
                pool,
                deadline_at=deadline_at,
            )
            async with self._lock:
                self._active[run_id] = (pool, worker)
            try:
                response = await worker.execute(request, deadline_at=deadline_at)
            except TimeoutError:
                # The hard deadline: the function outlasted its soft cancel.
                # It is killed first, so nothing more is written, and fails
                # with what it printed, read back from the files its output
                # was written through to.
                await pool.discard(worker)
                return await self._killed_at_deadline(run_id)
            reusable = True
            return response
        finally:
            async with self._lock:
                self._active.pop(run_id, None)
            if worker is not None:
                if reusable:
                    await pool.release(worker)
                else:
                    await pool.discard(worker)
                    # A worker killed mid-run never removed its run directory.
                    await asyncio.to_thread(
                        remove_run_scratch, run_id, root=self._scratch_root
                    )
            await self._release_pool_lease(key)

    async def _killed_at_deadline(self, run_id: UUID) -> WorkerResponse:
        stdout, stderr, truncated = await asyncio.to_thread(
            read_run_logs, run_id, root=self._scratch_root, limit=MAX_LOG_BYTES
        )
        return WorkerResponse(
            ok=False,
            error=RuntimeFailure(name="TimeoutError", message=DEADLINE_MESSAGE),
            stdout=stdout,
            stderr=stderr,
            output_truncated=truncated,
        )

    async def inspect_schemas(
        self,
        *,
        function_id: UUID,
        revision_hash: str,
        artifact_root: Path,
        deadline_at: datetime,
    ) -> FunctionSchemaSet:
        """Load and retain one revision worker, returning its ready schemas."""

        key = (function_id, revision_hash)
        evicted: tuple[RevisionWorkerPool, ...] = ()
        async with self._lock:
            pool = self._pools.get(key)
            if pool is None:
                evicted = self._evict_idle_pools_locked(
                    target_size=self._max_cached_revisions - 1
                )
                pool = RevisionWorkerPool(
                    artifact_root,
                    budget=self._budget,
                )
                self._pools[key] = pool
            self._pools.move_to_end(key)
            self._pool_leases[key] = self._pool_leases.get(key, 0) + 1
        await asyncio.gather(*(item.close() for item in evicted))

        worker: RevisionWorker | None = None
        try:
            worker = await self._acquire_worker(pool, deadline_at=deadline_at)
            schemas = worker.schemas
            await pool.release(worker)
            worker = None
            return schemas
        finally:
            if worker is not None:
                await pool.discard(worker)
            await self._release_pool_lease(key)

    async def _acquire_worker(
        self,
        pool: RevisionWorkerPool,
        *,
        deadline_at: datetime,
    ) -> RevisionWorker:
        # Reclaiming another revision's idle worker is immediate, so it comes
        # first. Only when every worker is busy does the invocation wait -- for
        # one to go idle or close, or for its own deadline.
        while True:
            observed = self._budget.generation
            try:
                return await pool.acquire(deadline_at=deadline_at)
            except WorkerBudgetExhausted:
                if await self._reclaim_one_idle_worker(excluding=pool):
                    continue
                await self._budget.wait_for_capacity(
                    since=observed,
                    deadline_at=deadline_at,
                )

    async def _reclaim_one_idle_worker(
        self,
        *,
        excluding: RevisionWorkerPool,
    ) -> bool:
        # OrderedDict iteration is least-recently-used first. Snapshot under the
        # registry lock, then close outside it because process termination is I/O.
        async with self._lock:
            candidates = tuple(
                candidate
                for candidate in self._pools.values()
                if candidate is not excluding
            )
        for candidate in candidates:
            if await candidate.reclaim_idle(limit=1):
                return True
        return False

    async def cancel(self, run_id: UUID) -> bool:
        async with self._lock:
            active = self._active.get(run_id)
        if active is None:
            return False
        pool, worker = active
        await pool.discard(worker)
        return True

    async def close(self) -> None:
        async with self._lock:
            pools = tuple(self._pools.values())
            self._pools.clear()
            self._pool_leases.clear()
            self._active.clear()
        await asyncio.gather(*(pool.close() for pool in pools))

    async def _release_pool_lease(self, key: tuple[UUID, str]) -> None:
        evicted: tuple[RevisionWorkerPool, ...]
        async with self._lock:
            leases = self._pool_leases.get(key, 0)
            if leases <= 1:
                self._pool_leases.pop(key, None)
            else:
                self._pool_leases[key] = leases - 1
            evicted = self._evict_idle_pools_locked(
                target_size=self._max_cached_revisions
            )
        await asyncio.gather(*(pool.close() for pool in evicted))

    def _evict_idle_pools_locked(
        self, *, target_size: int
    ) -> tuple[RevisionWorkerPool, ...]:
        evicted: list[RevisionWorkerPool] = []
        for candidate in tuple(self._pools):
            if len(self._pools) <= target_size:
                break
            if self._pool_leases.get(candidate, 0) != 0:
                continue
            evicted.append(self._pools.pop(candidate))
            self._pool_leases.pop(candidate, None)
        return tuple(evicted)
