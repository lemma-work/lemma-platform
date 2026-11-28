from __future__ import annotations

import asyncio
import argparse
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
import importlib.util
import inspect
import io
import os
from pathlib import Path
import shutil
import signal
import sys
import tempfile
import threading
import traceback
from types import FrameType, ModuleType
from typing import Any, Iterator

from lemma_sdk import FunctionContext
from lemma_sdk.runtime import FunctionInvocationBinding, function_invocation_scope
from pydantic_core import to_json

from .run_scratch import make_run_scratch, run_scratch_root
from .runtime_models import (
    MAX_OUTPUT_BYTES,
    WORKER_FRAME_LIMIT_BYTES,
    FunctionArtifactManifest,
    FunctionSchemaSet,
    RuntimeFailure,
    WorkerReady,
    WorkerRequest,
    WorkerResponse,
)
from .types import JsonObject


_MAX_LOG_BYTES = 4 * 1024 * 1024
_MISSING_ENV = object()
#: Fixed at start: during a run ``TMPDIR`` points into that run's directory.
_SCRATCH_ROOT = run_scratch_root()
#: How long before the hard deadline a run is cancelled, so it can still answer
#: with what it logged. At most this many seconds, and at most a tenth of the
#: time the run had, so a short run is not cancelled at its start.
_SOFT_CANCEL_SECONDS = float(os.environ.get("LEMMA_FUNCTION_SOFT_CANCEL_SECONDS", "5"))
_SOFT_CANCEL_FRACTION = 0.1
_DEADLINE_MESSAGE = (
    "function was stopped at its deadline; partial output is in its logs"
)


class FunctionResultTooLarge(ValueError):
    """The function returned more than a run may carry back."""


def _soft_deadline(deadline_at: datetime | None) -> datetime | None:
    if deadline_at is None:
        return None
    remaining = (deadline_at - datetime.now(timezone.utc)).total_seconds()
    lead = min(_SOFT_CANCEL_SECONDS, max(0.0, remaining) * _SOFT_CANCEL_FRACTION)
    return deadline_at - timedelta(seconds=lead)


def _seconds_until(moment: datetime) -> float:
    return (moment - datetime.now(timezone.utc)).total_seconds()


@contextmanager
def _sync_deadline(moment: datetime | None) -> Iterator[None]:
    """Interrupt synchronous user code at ``moment`` with ``TimeoutError``.

    Synchronous code blocks the event loop, so a task cancel would never be
    seen; a signal is delivered between bytecodes and interrupts a sleep. Only
    the main thread receives signals, which is where the worker runs code.
    """

    if moment is None or threading.current_thread() is not threading.main_thread():
        yield
        return

    def _raise(_signum: int, _frame: FrameType | None) -> None:
        raise TimeoutError(_DEADLINE_MESSAGE)

    remaining = _seconds_until(moment)
    if remaining <= 0:
        raise TimeoutError(_DEADLINE_MESSAGE)
    previous = signal.signal(signal.SIGALRM, _raise)
    signal.setitimer(signal.ITIMER_REAL, remaining)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


async def _call_with_deadline(
    function: Any, context: FunctionContext, data: Any, moment: datetime | None
) -> Any:
    """Run the entrypoint, cancelling it at ``moment``.

    A coroutine is cancelled (it sees ``CancelledError``); synchronous code is
    interrupted by a signal. Either way the run fails as timed out, with the
    output it produced so far, before the hard deadline kills the worker.
    """

    if inspect.iscoroutinefunction(function):
        return await _await_with_deadline(function(context, data), moment)
    with _sync_deadline(moment):
        result = function(context, data)
    if inspect.isawaitable(result):
        return await _await_with_deadline(result, moment)
    return result


async def _await_with_deadline(awaitable: Any, moment: datetime | None) -> Any:
    if moment is None:
        return await awaitable
    loop = asyncio.get_running_loop()
    timeout = asyncio.timeout_at(loop.time() + _seconds_until(moment))
    try:
        async with timeout:
            return await awaitable
    except TimeoutError:
        if timeout.expired():
            raise TimeoutError(_DEADLINE_MESSAGE) from None
        raise


class _BoundedTextBuffer(io.TextIOBase):
    def __init__(self, limit_bytes: int = _MAX_LOG_BYTES) -> None:
        self._limit_bytes = limit_bytes
        self._data = bytearray()
        self.truncated = False

    def writable(self) -> bool:
        return True

    def write(self, value: str) -> int:
        encoded = value.encode(errors="replace")
        remaining = self._limit_bytes - len(self._data)
        if remaining > 0:
            self._data.extend(encoded[:remaining])
        if len(encoded) > remaining:
            self.truncated = True
        return len(value)

    def value(self) -> str:
        return self._data.decode(errors="replace")


class LoadedRevision:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.manifest = FunctionArtifactManifest.model_validate_json(
            (self.root / "manifest.json").read_bytes()
        )
        dependency_path = self.manifest.dependency_path
        if dependency_path is not None:
            dependencies = (self.root / dependency_path).resolve()
            if self.root not in dependencies.parents or not dependencies.is_dir():
                raise ValueError("function dependency path is invalid")
            sys.path.insert(0, str(dependencies))
        self.module = _load_module(
            self.root,
            self.manifest.source_path,
            self.root.name,
        )
        self.input_model = getattr(self.module, self.manifest.input_model)
        self.output_model = getattr(self.module, self.manifest.output_model)
        self.function = getattr(self.module, self.manifest.entrypoint)
        self.config_model = (
            getattr(self.module, self.manifest.config_model)
            if self.manifest.config_model is not None
            else None
        )


@contextmanager
def _invocation_environment(
    request: WorkerRequest, *, scratch: Path | None = None
) -> Iterator[None]:
    """Expose the legacy function environment for one isolated worker request.

    Revision workers execute one request at a time. Temporarily setting these
    process variables therefore preserves the original function contract
    without sharing one user's delegated token with another concurrent run.
    The SDK's ContextVar binding remains the primary path for ``Pod.from_env()``
    and ``ctx.pod``; this scope also supports existing functions that read the
    documented variables directly or start a thread without copied context.
    """

    identity = request.identity
    values: dict[str, str | None] = {
        "LEMMA_TOKEN": request.lemma_token,
        "LEMMA_BASE_URL": request.lemma_base_url,
        "LEMMA_USER_ID": _optional(identity.user_id),
        "LEMMA_CONTACT_ID": _optional(identity.contact_id),
        "LEMMA_POD_ID": str(identity.pod_id),
        "LEMMA_ORG_ID": (
            str(identity.organization_id)
            if identity.organization_id is not None
            else None
        ),
        "LEMMA_USER_EMAIL": identity.user_email,
        "LEMMA_USER_NAME": identity.user_name,
        "LEMMA_FUNCTION_DEADLINE": (
            request.deadline_at.isoformat() if request.deadline_at else None
        ),
    }
    if scratch is not None:
        for name in ("TMPDIR", "TEMP", "TMP"):
            values[name] = str(scratch)
    previous: dict[str, str | object] = {
        key: os.environ.get(key, _MISSING_ENV) for key in values
    }
    previous_tempdir = tempfile.tempdir
    for key, value in values.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    if scratch is not None:
        # ``tempfile`` caches its directory on first use, so the variable alone
        # would not move a process that had already asked.
        tempfile.tempdir = str(scratch)
    try:
        yield
    finally:
        tempfile.tempdir = previous_tempdir
        for key, value in previous.items():
            if value is _MISSING_ENV:
                os.environ.pop(key, None)
            else:
                os.environ[key] = str(value)


def _optional(value: object | None) -> str | None:
    # ``str(None)`` would hand a function the id "None"; unset is honest.
    return None if value is None else str(value)


def _load_module(root: Path, source_path: str, revision_key: str) -> ModuleType:
    source = (root / source_path).resolve()
    if root not in source.parents or not source.is_file():
        raise ValueError("function artifact source path is invalid")
    name = f"_lemma_function_{revision_key.replace('-', '_')}"
    spec = importlib.util.spec_from_file_location(name, source)
    if spec is None or spec.loader is None:
        raise RuntimeError("function source cannot be imported")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


async def execute_loaded(
    request: WorkerRequest,
    revision: LoadedRevision,
    *,
    scratch: Path | None = None,
) -> JsonObject:
    root = Path(request.artifact_root).resolve()
    if root != revision.root or request.manifest != revision.manifest:
        raise ValueError("worker request does not match its loaded revision")
    identity = request.identity
    binding = FunctionInvocationBinding(
        base_url=request.lemma_base_url,
        token=request.lemma_token,
        pod_id=identity.pod_id,
        organization_id=identity.organization_id,
        run_id=request.run_id,
    )
    with (
        _invocation_environment(request, scratch=scratch),
        function_invocation_scope(binding),
    ):
        config: Any = request.config
        if revision.config_model is not None and config is not None:
            config = revision.config_model(**config)
        data = revision.input_model(**request.input_data)
        extra: dict[str, Any] = {}
        # A function may vendor its own copy of the SDK, older than this
        # runtime's; such a context has no deadline to be told.
        if "deadline" in FunctionContext.model_fields:
            extra["deadline"] = request.deadline_at
        context = FunctionContext(
            pod_id=identity.pod_id,
            function_id=str(identity.function_id),
            user_id=identity.user_id,
            user_email=identity.user_email,
            user_name=identity.user_name,
            contact_id=identity.contact_id,
            config=config,
            **extra,
        )
        result = await _call_with_deadline(
            revision.function,
            context,
            data,
            _soft_deadline(request.deadline_at),
        )
        if hasattr(result, "model_dump"):
            output = result.model_dump()
        elif isinstance(result, dict):
            output = result
        else:
            output = revision.output_model.model_validate(result).model_dump()
        output = revision.output_model(**output).model_dump()
        _check_output_size(output)
        return output


def _check_output_size(output: JsonObject) -> None:
    size = len(to_json(output))
    if size > MAX_OUTPUT_BYTES:
        raise FunctionResultTooLarge(
            f"function result is {size} bytes; the limit is {MAX_OUTPUT_BYTES} "
            "bytes. Write large results to a file or table and return a "
            "reference to it."
        )


def _failure(exc: BaseException) -> RuntimeFailure:
    return RuntimeFailure(
        name=type(exc).__name__,
        message=str(exc),
        traceback=tuple(traceback.format_exc().splitlines()),
    )


async def _serve_request(
    request: WorkerRequest,
    revision: LoadedRevision,
) -> WorkerResponse:
    stdout = _BoundedTextBuffer()
    stderr = _BoundedTextBuffer()
    scratch: Path | None = None
    try:
        scratch = make_run_scratch(request.run_id, root=_SCRATCH_ROOT)
        with redirect_stdout(stdout), redirect_stderr(stderr):
            output = await execute_loaded(request, revision, scratch=scratch)
        return WorkerResponse(
            ok=True,
            output_data=output,
            stdout=stdout.value(),
            stderr=stderr.value(),
            output_truncated=stdout.truncated or stderr.truncated,
        )
    except BaseException as exc:
        return WorkerResponse(
            ok=False,
            error=_failure(exc),
            stdout=stdout.value(),
            stderr=stderr.value(),
            output_truncated=stdout.truncated or stderr.truncated,
        )
    finally:
        if scratch is not None:
            shutil.rmtree(scratch, ignore_errors=True)


def _frame(model: WorkerReady | WorkerResponse) -> bytes:
    """One protocol line, kept under the reader's limit.

    The result is capped on its own, but logs that escape badly in JSON can
    still push a line past the limit; they are cut, not the result.
    """

    line = model.model_dump_json().encode()
    while (
        isinstance(model, WorkerResponse)
        and len(line) >= WORKER_FRAME_LIMIT_BYTES
        and (model.stdout or model.stderr)
    ):
        model = model.model_copy(
            update={
                "stdout": model.stdout[: len(model.stdout) // 2],
                "stderr": model.stderr[: len(model.stderr) // 2],
                "output_truncated": True,
            }
        )
        line = model.model_dump_json().encode()
    return line + b"\n"


def _write_protocol(stream, model: WorkerReady | WorkerResponse) -> None:
    stream.write(_frame(model))
    stream.flush()


def serve(root: Path) -> int:
    protocol_out = sys.stdout.buffer
    # User/module output must never corrupt the stdout framing channel.
    sys.stdout = sys.stderr
    try:
        revision = LoadedRevision(root)
    except BaseException as exc:
        _write_protocol(protocol_out, WorkerReady(ready=False, error=_failure(exc)))
        return 1
    _write_protocol(
        protocol_out,
        WorkerReady(ready=True, schemas=_revision_schemas(revision)),
    )
    for line in sys.stdin.buffer:
        if not line.strip():
            continue
        try:
            request = WorkerRequest.model_validate_json(line)
            response = asyncio.run(_serve_request(request, revision))
        except BaseException as exc:
            response = WorkerResponse(ok=False, error=_failure(exc))
        _write_protocol(protocol_out, response)
    return 0


def _revision_schemas(revision: LoadedRevision) -> FunctionSchemaSet:
    return FunctionSchemaSet(
        input=revision.input_model.model_json_schema(),
        output=revision.output_model.model_json_schema(),
        config=(
            revision.config_model.model_json_schema()
            if revision.config_model is not None
            else None
        ),
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true", required=True)
    parser.add_argument("--artifact-root", type=Path)
    args = parser.parse_args()
    if args.artifact_root is None:
        parser.error("--artifact-root is required")
    raise SystemExit(serve(args.artifact_root))


if __name__ == "__main__":
    main()
