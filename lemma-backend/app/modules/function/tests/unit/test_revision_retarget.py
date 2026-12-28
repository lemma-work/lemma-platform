"""A revision built for another runtime is rebuilt, once, before its run starts.

The retargeter's collaborators -- the database store, object storage, the
dependency builder and Redis -- are in-memory implementations of the ports it
is constructed with; the retargeter itself runs as shipped.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import io
from uuid import UUID, uuid4, uuid7
import zipfile

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.modules.function.application.revision_retarget import (
    ArtifactBuilderPort,
    CoordinationStore,
    RetargetStorePort,
    RevisionRetargeter,
)
from app.modules.function.domain.entities import (
    FunctionArtifact,
    FunctionArtifactManifest,
    FunctionDispatchMode,
    FunctionExecutionDispatch,
    FunctionRunEntity,
    FunctionRunStatus,
)
from app.modules.function.domain.errors import FunctionValidationError
from app.modules.function.domain.ports import FunctionStoragePort

LINUX = "lemma-function-python-3.14-linux-x86_64-1"
MAC = "lemma-function-python-3.14-macos-arm64-1"
CODE = (
    "# input_type_name: In\n# output_type_name: Out\n# function_name: run\n"
    "# dependencies: requests\n"
)
NO_MAC_WHEEL = (
    "A dependency has no build for macOS on Apple Silicon. Turn on the Linux "
    "sandbox to run this function there instead."
)


def _artifact_zip(runtime_abi: str, code: str = CODE) -> tuple[str, bytes]:
    manifest = FunctionArtifactManifest(
        runtime_abi=runtime_abi,
        builder_digest="test",
        input_model="In",
        output_model="Out",
        entrypoint="run",
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("function.py", code)
        archive.writestr("manifest.json", manifest.model_dump_json())
    content = buffer.getvalue()
    return f"sha256:{hashlib.sha256(content).hexdigest()}", content


class _Storage(FunctionStoragePort):
    def __init__(self) -> None:
        self.files: dict[str, bytes | str] = {}
        self.artifact_reads = 0

    async def read_file(self, path: str) -> bytes | str:
        if path not in self.files:
            raise FileNotFoundError(path)
        return self.files[path]

    async def read_bytes(self, path: str) -> bytes:
        self.artifact_reads += 1
        content = await self.read_file(path)
        return content if isinstance(content, bytes) else content.encode()

    async def write_file(self, path: str, content: bytes | str) -> None:
        self.files[path] = content

    async def delete_file(self, path: str) -> None:
        self.files.pop(path, None)

    async def delete_prefix(self, prefix: str) -> None:
        for path in [p for p in self.files if p.startswith(prefix)]:
            del self.files[path]

    async def list_prefix(self, prefix: str) -> tuple[str, ...]:
        return tuple(p for p in self.files if p.startswith(prefix))


class _Store(RetargetStorePort):
    """One function, its live revision, and its runs."""

    def __init__(self, revision_hash: str, code_path: str) -> None:
        self.live: tuple[str, str] = (revision_hash, code_path)
        self.generations: dict[str, UUID] = {}
        self.runs: dict[UUID, FunctionRunEntity] = {}

    async def current_revision(self, function_id: UUID) -> tuple[str, str] | None:
        return self.live

    async def artifact_generation(
        self, function_id: UUID, revision_hash: str
    ) -> UUID | None:
        return self.generations.get(revision_hash)

    async def replace_current_revision(
        self, function_id: UUID, *, stale_hash: str, artifact: FunctionArtifact
    ) -> bool:
        if self.live[0] != stale_hash:
            return False
        self.live = (artifact.revision_hash, artifact.code_path)
        self.generations[artifact.revision_hash] = artifact.generation or uuid4()
        return True

    async def rebind_pending_run(
        self,
        dispatch: FunctionExecutionDispatch,
        *,
        revision_hash: str,
        start_by: datetime,
    ) -> FunctionExecutionDispatch | FunctionRunEntity | None:
        run = self.runs[dispatch.run_id]
        if run.status != FunctionRunStatus.PENDING:
            return run
        run.revision_hash = revision_hash
        return dispatch.model_copy(
            update={
                "revision_hash": revision_hash,
                "deadline_at": max(dispatch.deadline_at, start_by),
            }
        )

    async def fail_unstarted(self, run_id: UUID, *, error: str) -> FunctionRunEntity:
        run = self.runs[run_id]
        run.status, run.error = FunctionRunStatus.FAILED, error
        return run


class _Builder(ArtifactBuilderPort):
    """Builds for the Mac, as the dependency builder does on Desktop."""

    def __init__(self, storage: _Storage, *, refuse: bool = False) -> None:
        self._storage = storage
        self._refuse = refuse
        self.builds = 0
        self.release = asyncio.Event()
        self.release.set()

    async def build(
        self, *, function_id: UUID, code: str, python_packages: tuple[str, ...]
    ) -> FunctionArtifact:
        self.builds += 1
        await self.release.wait()
        if self._refuse:
            raise FunctionValidationError(NO_MAC_WHEEL)
        revision_hash, content = _artifact_zip(MAC, code)
        artifact = FunctionArtifact(revision_hash=revision_hash, generation=uuid7())
        await self._storage.write_file(artifact.artifact_path, content)
        return artifact


class _Redis(CoordinationStore):
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    async def get_raw(self, suffix: str) -> str | None:
        return self.values.get(suffix)

    async def set_raw(
        self, suffix: str, payload: str, *, ttl_seconds: int | None = None
    ) -> None:
        self.values[suffix] = payload

    async def set_raw_if_absent(
        self, suffix: str, payload: str, *, ttl_seconds: int | None = None
    ) -> bool:
        if suffix in self.values:
            return False
        self.values[suffix] = payload
        return True

    async def delete_if_value(self, suffix: str, expected: str) -> bool:
        if self.values.get(suffix) != expected:
            return False
        del self.values[suffix]
        return True


class _Pod:
    """A function whose live revision was built for ``built_for``."""

    def __init__(self, *, built_for: str, refuse: bool = False) -> None:
        self.function_id = uuid4()
        self.storage = _Storage()
        revision_hash, content = _artifact_zip(built_for)
        generation = uuid7()
        stale = FunctionArtifact(revision_hash=revision_hash, generation=generation)
        self.storage.files[stale.artifact_path] = content
        self.storage.files[stale.code_path] = CODE
        self.store = _Store(revision_hash, stale.code_path)
        self.store.generations[revision_hash] = generation
        self.builder = _Builder(self.storage, refuse=refuse)
        self.redis = _Redis()
        self.retarget = RevisionRetargeter(
            store=self.store,
            storage_factory=lambda _function_id: self.storage,
            builder=self.builder,
            coordination=self.redis,
            target_abi=lambda: MAC,
            poll_seconds=0.01,
        )

    def run(self) -> FunctionExecutionDispatch:
        run_id = uuid4()
        revision_hash = self.store.live[0]
        self.store.runs[run_id] = FunctionRunEntity(
            id=run_id,
            function_id=self.function_id,
            revision_hash=revision_hash,
            user_id=uuid4(),
        )
        return FunctionExecutionDispatch(
            run_id=run_id,
            pod_id=uuid4(),
            function_id=self.function_id,
            function_name="probe",
            user_id=uuid4(),
            user_email=None,
            config=None,
            mode=FunctionDispatchMode.SYNCHRONOUS,
            deadline_at=datetime.now(timezone.utc) + timedelta(seconds=1),
            execution_seconds=30,
            revision_hash=revision_hash,
            input_data={},
        )


async def test_a_revision_built_for_linux_is_rebuilt_once_and_the_run_moves_to_it() -> (
    None
):
    pod = _Pod(built_for=LINUX)
    stale = pod.store.live[0]

    first = await pod.retarget(pod.run())
    second = await pod.retarget(pod.run())

    assert pod.builder.builds == 1
    assert isinstance(first, FunctionExecutionDispatch)
    assert isinstance(second, FunctionExecutionDispatch)
    rebuilt = pod.store.live[0]
    assert rebuilt != stale
    assert first.revision_hash == rebuilt == second.revision_hash
    assert pod.store.runs[first.run_id].revision_hash == rebuilt
    # The same source, kept beside the new artifact as a save keeps it.
    assert pod.storage.files[pod.store.live[1]] == CODE
    # The time the rebuild took is not taken from the run's start window.
    assert first.deadline_at > datetime.now(timezone.utc) + timedelta(seconds=5)


async def test_a_revision_built_for_here_runs_as_it_is_and_its_manifest_is_read_once() -> (
    None
):
    pod = _Pod(built_for=MAC)
    dispatches = [pod.run() for _ in range(3)]

    results = [await pod.retarget(dispatch) for dispatch in dispatches]

    assert results == dispatches
    assert pod.builder.builds == 0
    assert pod.storage.artifact_reads == 1


async def test_concurrent_calls_share_one_rebuild() -> None:
    pod = _Pod(built_for=LINUX)
    pod.builder.release.clear()
    dispatches = [pod.run() for _ in range(5)]

    calls = [asyncio.create_task(pod.retarget(d)) for d in dispatches]
    await asyncio.sleep(0.05)
    pod.builder.release.set()
    results = await asyncio.gather(*calls)

    assert pod.builder.builds == 1
    rebuilt = pod.store.live[0]
    assert {r.revision_hash for r in results} == {rebuilt}
    assert all(isinstance(r, FunctionExecutionDispatch) for r in results)


async def test_a_dependency_with_no_mac_build_fails_the_run_with_the_builders_reason() -> (
    None
):
    pod = _Pod(built_for=LINUX, refuse=True)
    pod.builder.release.clear()
    stale = pod.store.live[0]
    first, second = pod.run(), pod.run()

    calls = [asyncio.create_task(pod.retarget(d)) for d in (first, second)]
    await asyncio.sleep(0.05)
    pod.builder.release.set()
    results = await asyncio.gather(*calls)

    assert pod.builder.builds == 1
    for result in results:
        assert isinstance(result, FunctionRunEntity)
        assert result.status == FunctionRunStatus.FAILED
        assert result.error is not None and "Linux sandbox" in result.error
    assert pod.store.live[0] == stale


async def test_a_revision_that_is_no_longer_live_is_left_to_the_runtime() -> None:
    pod = _Pod(built_for=LINUX)
    dispatch = pod.run()
    newer_hash, _ = _artifact_zip(MAC, CODE + "# saved since\n")
    pod.store.live = (newer_hash, "revision-uploads/newer/function.py")

    result = await pod.retarget(dispatch)

    assert result == dispatch
    assert pod.builder.builds == 0


@pytest.mark.parametrize("built_for", [LINUX, MAC])
async def test_an_unreadable_artifact_is_not_a_reason_to_refuse(built_for) -> None:
    pod = _Pod(built_for=built_for)
    pod.storage.files.clear()
    dispatch = pod.run()

    assert await pod.retarget(dispatch) == dispatch
    assert pod.builder.builds == 0


class _NoRedis(_Redis):
    """Redis down: every coordination call fails, as on a lane without it."""

    async def get_raw(self, suffix: str) -> str | None:
        raise RedisConnectionError("Connect call failed")

    async def set_raw(
        self, suffix: str, payload: str, *, ttl_seconds: int | None = None
    ) -> None:
        raise RedisConnectionError("Connect call failed")

    async def set_raw_if_absent(
        self, suffix: str, payload: str, *, ttl_seconds: int | None = None
    ) -> bool:
        raise RedisConnectionError("Connect call failed")


async def test_without_redis_the_revision_is_still_rebuilt_and_run() -> None:
    pod = _Pod(built_for=LINUX)
    pod.retarget._coordination = _NoRedis()
    stale = pod.store.live[0]

    moved = await pod.retarget(pod.run())

    assert isinstance(moved, FunctionExecutionDispatch)
    assert moved.revision_hash == pod.store.live[0] != stale
    assert pod.builder.builds == 1
