"""Rebuild a function's live revision for wherever functions run now.

A revision's artifact bundles its dependencies built for one runtime ABI
(``FunctionArtifactManifest.runtime_abi``), and a runtime refuses an artifact
built for another one before importing it. A pod imported from the cloud onto
a Mac, or a Desktop that moves functions between the Mac and its Linux
sandbox, therefore holds revisions nothing here can run. Their source and
dependency list are stored, so the platform rebuilds them -- the same build a
save of the unchanged code runs -- rather than asking anyone to save again.

The check runs where every run passes before it starts: the dispatcher's
resolve, for synchronous calls and queued runs alike. A workflow step binds
its run inside the workflow's own transaction, where no build can happen, so
binding is too early a place; a PENDING run is instead moved to the rebuilt
revision before it starts, and never starts on the old one.

Knowing a revision's ABI is cheap after the first look: a revision is
immutable and named by its content hash, so ``revision_hash -> runtime_abi``
is cached in Redis. Concurrent calls rebuild once: one holds a Redis lock on
(function, target ABI) and publishes its result; the others wait for it.
"""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import io
import json
import time
from collections.abc import Callable
from typing import Protocol
from uuid import UUID, uuid4
import zipfile

from pydantic import ValidationError
from redis.exceptions import RedisError

from app.core.concurrency.offload import run_blocking
from app.core.log.log import get_logger
from app.modules.function.application.function_artifact_builder import build_target
from app.modules.function.application.function_runtime_gateway import (
    read_artifact_bytes,
)
from app.modules.function.config import start_window_seconds
from app.modules.function.domain.entities import (
    FunctionArtifact,
    FunctionArtifactManifest,
    FunctionDispatchMode,
    FunctionExecutionDispatch,
    FunctionRunEntity,
)
from app.modules.function.domain.errors import FunctionValidationError
from app.modules.function.domain.ports import FunctionStorageFactoryPort
from app.modules.function.services.function_service import parse_python_packages

logger = get_logger(__name__)

#: A revision never changes, so its ABI never does; the TTL only bounds memory.
ABI_TTL_SECONDS = 30 * 24 * 3600
#: Longer than a dependency build takes, so the lock outlives its holder only
#: when the holder died -- and then frees itself.
LOCK_TTL_SECONDS = 15 * 60
#: Long enough for every run bound to the old revision before the rebuild to
#: find the new one: no run waits to start for longer.
REBUILT_TTL_SECONDS = 24 * 3600
#: A failed rebuild is answered from here to the calls that were waiting on
#: it, and tried again after this: the package index may publish a wheel.
FAILED_TTL_SECONDS = 60
POLL_SECONDS = 0.5


class CoordinationStore(Protocol):
    """The slice of ``RedisJsonCache`` this needs."""

    async def get_raw(self, suffix: str) -> str | None: ...

    async def set_raw(
        self, suffix: str, payload: str, *, ttl_seconds: int | None = None
    ) -> None: ...

    async def set_raw_if_absent(
        self, suffix: str, payload: str, *, ttl_seconds: int | None = None
    ) -> bool: ...

    async def delete_if_value(self, suffix: str, expected: str) -> bool: ...


class RetargetStorePort(Protocol):
    async def current_revision(self, function_id: UUID) -> tuple[str, str] | None: ...

    async def artifact_generation(
        self, function_id: UUID, revision_hash: str
    ) -> UUID | None: ...

    async def replace_current_revision(
        self, function_id: UUID, *, stale_hash: str, artifact: FunctionArtifact
    ) -> bool: ...

    async def rebind_pending_run(
        self,
        dispatch: FunctionExecutionDispatch,
        *,
        revision_hash: str,
        start_by: datetime,
    ) -> FunctionExecutionDispatch | FunctionRunEntity | None: ...

    async def fail_unstarted(
        self, run_id: UUID, *, error: str
    ) -> FunctionRunEntity: ...


class ArtifactBuilderPort(Protocol):
    async def build(
        self, *, function_id: UUID, code: str, python_packages: tuple[str, ...]
    ) -> FunctionArtifact: ...


@dataclass(frozen=True, slots=True)
class _Outcome:
    revision_hash: str | None = None
    error: str | None = None

    def dumps(self) -> str:
        return json.dumps({"revision_hash": self.revision_hash, "error": self.error})

    @classmethod
    def loads(cls, raw: str) -> _Outcome:
        value = json.loads(raw)
        return cls(revision_hash=value.get("revision_hash"), error=value.get("error"))


def _manifest_abi(artifact: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(artifact)) as archive:
        manifest = archive.read("manifest.json")
    return FunctionArtifactManifest.model_validate_json(manifest).runtime_abi


class RevisionRetargeter:
    """Hand back the dispatch to start: as it was, moved to a rebuilt
    revision, or the run failed with why it could not be rebuilt."""

    def __init__(
        self,
        *,
        store: RetargetStorePort,
        storage_factory: FunctionStorageFactoryPort,
        builder: ArtifactBuilderPort,
        coordination: CoordinationStore,
        target_abi: Callable[[], str] = lambda: build_target().runtime_abi,
        poll_seconds: float = POLL_SECONDS,
    ) -> None:
        self._store = store
        self._storage_factory = storage_factory
        self._builder = builder
        self._coordination = coordination
        self._target_abi = target_abi
        self._poll_seconds = poll_seconds

    async def __call__(
        self, dispatch: FunctionExecutionDispatch
    ) -> FunctionExecutionDispatch | FunctionRunEntity:
        target = self._target_abi()
        built_for = await self._abi_of(dispatch.function_id, dispatch.revision_hash)
        if built_for is None or built_for == target:
            return dispatch
        outcome = await self._rebuilt(dispatch, target)
        if outcome.error is not None:
            return await self._store.fail_unstarted(
                dispatch.run_id, error=outcome.error
            )
        if outcome.revision_hash is None:
            # Not the live revision (one pinned by reference, or a save landed
            # first): the runtime refuses it with the reason.
            return dispatch
        asynchronous = dispatch.mode == FunctionDispatchMode.ASYNCHRONOUS
        start_by = datetime.now(timezone.utc) + timedelta(
            seconds=start_window_seconds(asynchronous=asynchronous)
        )
        rebound = await self._store.rebind_pending_run(
            dispatch, revision_hash=outcome.revision_hash, start_by=start_by
        )
        return rebound if rebound is not None else dispatch

    # -- the ABI an artifact was built for ------------------------------------

    async def _abi_of(self, function_id: UUID, revision_hash: str) -> str | None:
        key = f"abi:{revision_hash}"
        cached = await self._get(key)
        if cached is not None:
            return cached
        abi = await self._read_manifest_abi(function_id, revision_hash)
        if abi is not None:
            await self._set(key, abi, ttl_seconds=ABI_TTL_SECONDS)
        return abi

    async def _read_manifest_abi(
        self, function_id: UUID, revision_hash: str
    ) -> str | None:
        generation = await self._store.artifact_generation(function_id, revision_hash)
        artifact = FunctionArtifact(revision_hash=revision_hash, generation=generation)
        try:
            data = await read_artifact_bytes(
                self._storage_factory, function_id, artifact
            )
            return await run_blocking(_manifest_abi, data)
        except FileNotFoundError, zipfile.BadZipFile, KeyError, ValidationError:
            # Unknown is not a reason to refuse the run: the runtime reads the
            # same manifest and says what is wrong with it.
            logger.warning(
                "function.revision_retarget.manifest_unreadable.degraded",
                function_id=str(function_id),
                revision_hash=revision_hash,
                exc_info=True,
            )
            return None

    # -- one rebuild per (function, target) ------------------------------------

    async def _rebuilt(
        self, dispatch: FunctionExecutionDispatch, target: str
    ) -> _Outcome:
        outcome_key = (
            f"rebuilt:{dispatch.function_id}:{target}:{dispatch.revision_hash}"
        )
        try:
            return await self._rebuilt_once_across_callers(
                dispatch, target, outcome_key
            )
        except RedisError:
            # Without Redis there is no lock to share: rebuild here. Two
            # callers doing so at once cannot both land -- the swap is made
            # only while the function still points at the stale revision.
            logger.warning(
                "function.revision_retarget.cache_unavailable.degraded", exc_info=True
            )
            outcome, _ttl = await self._rebuild_outcome(dispatch, target)
            return outcome

    async def _rebuilt_once_across_callers(
        self, dispatch: FunctionExecutionDispatch, target: str, outcome_key: str
    ) -> _Outcome:
        lock_key = f"lock:{dispatch.function_id}:{target}"
        owner = str(uuid4())
        give_up_at = time.monotonic() + LOCK_TTL_SECONDS
        while True:
            published = await self._coordination.get_raw(outcome_key)
            if published is not None:
                return _Outcome.loads(published)
            if await self._coordination.set_raw_if_absent(
                lock_key, owner, ttl_seconds=LOCK_TTL_SECONDS
            ):
                try:
                    return await self._rebuild_once(dispatch, target, outcome_key)
                finally:
                    await self._coordination.delete_if_value(lock_key, owner)
            if time.monotonic() >= give_up_at:
                return _Outcome()
            await asyncio.sleep(self._poll_seconds)

    async def _rebuild_once(
        self, dispatch: FunctionExecutionDispatch, target: str, outcome_key: str
    ) -> _Outcome:
        # Re-read under the lock: the holder before this one may have just
        # published, between this caller's look and its acquiring the lock.
        published = await self._coordination.get_raw(outcome_key)
        if published is not None:
            return _Outcome.loads(published)
        outcome, ttl = await self._rebuild_outcome(dispatch, target)
        await self._set(outcome_key, outcome.dumps(), ttl_seconds=ttl)
        return outcome

    async def _rebuild_outcome(
        self, dispatch: FunctionExecutionDispatch, target: str
    ) -> tuple[_Outcome, int]:
        """One rebuild, and how long its outcome may be believed."""
        try:
            revision_hash = await self._rebuild(dispatch, target)
        except FunctionValidationError as exc:
            logger.info(
                "function.revision_retarget.rebuild_refused",
                function_id=str(dispatch.function_id),
                target_abi=target,
            )
            return _Outcome(error=str(exc)), FAILED_TTL_SECONDS
        return _Outcome(revision_hash=revision_hash), REBUILT_TTL_SECONDS

    async def _rebuild(
        self, dispatch: FunctionExecutionDispatch, target: str
    ) -> str | None:
        function_id, stale = dispatch.function_id, dispatch.revision_hash
        current = await self._store.current_revision(function_id)
        if current is None or current[0] != stale:
            return None
        storage = self._storage_factory(function_id)
        source = await storage.read_file(current[1])
        code = source.decode("utf-8") if isinstance(source, bytes) else source
        artifact = await self._builder.build(
            function_id=function_id,
            code=code,
            python_packages=tuple(parse_python_packages(code)),
        )
        await storage.write_file(artifact.code_path, code)
        if not await self._store.replace_current_revision(
            function_id, stale_hash=stale, artifact=artifact
        ):
            for path in (artifact.artifact_path, artifact.code_path):
                with contextlib.suppress(FileNotFoundError):
                    await storage.delete_file(path)
            return None
        await self._set(
            f"abi:{artifact.revision_hash}", target, ttl_seconds=ABI_TTL_SECONDS
        )
        logger.info(
            "function.revision_retarget.rebuilt",
            function_id=str(function_id),
            pod_id=str(dispatch.pod_id),
            stale_revision_hash=stale,
            revision_hash=artifact.revision_hash,
            target_abi=target,
        )
        return artifact.revision_hash

    # -- the ABI cache tolerates Redis being away -------------------------------

    async def _get(self, key: str) -> str | None:
        try:
            return await self._coordination.get_raw(key)
        except RedisError:
            logger.warning(
                "function.revision_retarget.cache_unavailable.degraded", exc_info=True
            )
            return None

    async def _set(self, key: str, value: str, *, ttl_seconds: int) -> None:
        try:
            await self._coordination.set_raw(key, value, ttl_seconds=ttl_seconds)
        except RedisError:
            logger.warning(
                "function.revision_retarget.cache_unavailable.degraded", exc_info=True
            )
