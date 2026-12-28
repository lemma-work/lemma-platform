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
import selectors
import shutil
import signal
import sys
import tempfile
import threading
import traceback
from types import FrameType, ModuleType
from typing import Any, BinaryIO, Iterator

from lemma_sdk import FunctionContext
from lemma_sdk.runtime import FunctionInvocationBinding, function_invocation_scope
from pydantic_core import to_json

from .run_scratch import make_run_scratch, run_log_path, run_scratch_root
from .runtime_models import (
    DEADLINE_MESSAGE,
    MAX_LOG_BYTES,
    MAX_OUTPUT_BYTES,
    WORKER_FRAME_LIMIT_BYTES,
    FunctionArtifactManifest,
    FunctionSchemaSet,
    RuntimeFailure,
    WorkerReady,
    WorkerRequest,
    WorkerResponse,
    runtime_abi,
)
from .types import JsonObject


_MISSING_ENV = object()
#: Fixed at start: during a run ``TMPDIR`` points into that run's directory.
_SCRATCH_ROOT = run_scratch_root()
#: How long before the hard deadline a run is cancelled, so it can still answer
#: with what it logged. At most this many seconds, and at most a tenth of the
#: time the run had, so a short run is not cancelled at its start.
_SOFT_CANCEL_SECONDS = float(os.environ.get("LEMMA_FUNCTION_SOFT_CANCEL_SECONDS", "5"))
_SOFT_CANCEL_FRACTION = 0.1
#: How often a run past its soft deadline is interrupted again. One alarm was
#: not enough: code that catches ``TimeoutError`` (or ``Exception``) and goes
#: on swallowed it and ran on to the hard kill.
_REARM_SECONDS = 0.5
#: How long past the soft deadline a coroutine has to take its cancellation
#: before it is interrupted where it stands -- at most, and at most half the
#: time left before the hard kill. One that blocks the event loop (a
#: ``time.sleep``, a busy loop) never sees the cancel at all.
_BLOCKED_LOOP_GRACE_SECONDS = 0.5
#: Code of the event loop itself, which an alarm must not interrupt: raising
#: there would break the loop rather than stop the function.
_EVENT_LOOP_CODE = (
    os.path.dirname(os.path.abspath(asyncio.__file__)),
    os.path.abspath(selectors.__file__),
)


class FunctionResultTooLarge(ValueError):
    """The function returned more than a run may carry back."""


def _soft_deadline(deadline_at: datetime | None) -> datetime | None:
    if deadline_at is None:
        return None
    remaining = (deadline_at - datetime.now(timezone.utc)).total_seconds()
    lead = min(_SOFT_CANCEL_SECONDS, max(0.0, remaining) * _SOFT_CANCEL_FRACTION)
    return deadline_at - timedelta(seconds=lead)


def _blocked_loop_grace(soft: datetime | None, hard: datetime | None) -> float:
    if soft is None or hard is None:
        return 0.0
    return min(_BLOCKED_LOOP_GRACE_SECONDS, (hard - soft).total_seconds() / 2)


def _seconds_until(moment: datetime) -> float:
    return (moment - datetime.now(timezone.utc)).total_seconds()


def _in_event_loop(frame: FrameType | None) -> bool:
    """Whether an alarm arrived in the event loop rather than in code it runs.

    An idle loop waits in ``selectors``; the rest of it is ``asyncio``.
    """

    if frame is None:
        return True
    filename = os.path.abspath(frame.f_code.co_filename)
    loop_dir, selectors_file = _EVENT_LOOP_CODE
    return filename == selectors_file or os.path.dirname(filename) == loop_dir


@contextmanager
def _deadline_alarm(
    moment: datetime | None, *, spare_event_loop: bool = False, grace: float = 0.0
) -> Iterator[None]:
    """Raise ``TimeoutError`` in the running code from ``moment + grace`` on.

    A signal is delivered between bytecodes and interrupts a sleep, so it stops
    code that never returns to the event loop. It fires again every
    ``_REARM_SECONDS`` until the block ends, so code that catches the error
    and carries on is interrupted again; code that outlasts all of them is
    killed at the hard deadline by the server. Only the main thread receives
    signals, which is where the worker runs code.

    ``spare_event_loop`` is for a coroutine: an alarm that finds the loop
    itself running (it is idle, or doing its own work) does nothing, because
    the loop's own timeout cancels the coroutine there.
    """

    if moment is None or threading.current_thread() is not threading.main_thread():
        yield
        return

    def _raise(_signum: int, frame: FrameType | None) -> None:
        if spare_event_loop and _in_event_loop(frame):
            return
        raise TimeoutError(DEADLINE_MESSAGE)

    first = _seconds_until(moment) + grace
    if first <= 0 and not spare_event_loop:
        raise TimeoutError(DEADLINE_MESSAGE)
    previous = signal.signal(signal.SIGALRM, _raise)
    signal.setitimer(signal.ITIMER_REAL, max(first, 0.001), _REARM_SECONDS)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


async def _call_with_deadline(
    function: Any,
    context: FunctionContext,
    data: Any,
    moment: datetime | None,
    *,
    grace: float = 0.0,
) -> Any:
    """Run the entrypoint, stopping it at ``moment``.

    A coroutine is cancelled (it sees ``CancelledError``); one that blocks the
    loop, and synchronous code, are interrupted by a signal. Either way the run
    fails as timed out, with the output it produced so far, before the hard
    deadline kills the worker.
    """

    if inspect.iscoroutinefunction(function):
        return await _await_with_deadline(function(context, data), moment, grace)
    with _deadline_alarm(moment):
        result = function(context, data)
    if inspect.isawaitable(result):
        return await _await_with_deadline(result, moment, grace)
    return result


async def _await_with_deadline(
    awaitable: Any, moment: datetime | None, grace: float
) -> Any:
    if moment is None:
        return await awaitable
    loop = asyncio.get_running_loop()
    timeout = asyncio.timeout_at(loop.time() + _seconds_until(moment))
    try:
        with _deadline_alarm(moment, spare_event_loop=True, grace=grace):
            async with timeout:
                return await awaitable
    except TimeoutError:
        if timeout.expired():
            raise TimeoutError(DEADLINE_MESSAGE) from None
        raise


class _LogBudget:
    """What is left of the bytes a run's stdout and stderr may keep together."""

    def __init__(self, limit_bytes: int = MAX_LOG_BYTES) -> None:
        self.remaining = limit_bytes


class _BoundedTextBuffer(io.TextIOBase):
    """One stream of a run's output, kept up to the run's shared log budget.

    With ``spill``, what is kept is also written straight through to that
    file: a worker killed at the hard deadline loses this buffer, and the
    server reads the file instead (``run_scratch.read_run_logs``).
    """

    def __init__(self, budget: _LogBudget, spill: Path | None = None) -> None:
        self._budget = budget
        self._data = bytearray()
        self.truncated = False
        self._spill_fd: int | None = None
        if spill is not None:
            try:
                self._spill_fd = os.open(
                    spill, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_APPEND, 0o600
                )
            except OSError:
                # Logs still come back in the reply; only a hard kill loses them.
                self._spill_fd = None

    def writable(self) -> bool:
        return True

    def write(self, value: str) -> int:
        encoded = value.encode(errors="replace")
        kept = encoded[: max(0, self._budget.remaining)]
        if kept:
            self._data.extend(kept)
            self._budget.remaining -= len(kept)
            self._spill(kept)
        if len(kept) < len(encoded):
            self.truncated = True
        return len(value)

    def _spill(self, data: bytes) -> None:
        if self._spill_fd is None:
            return
        view = memoryview(data)
        try:
            while view:
                view = view[os.write(self._spill_fd, view) :]
        except OSError:
            self.close_spill()

    def close_spill(self) -> None:
        if self._spill_fd is not None:
            try:
                os.close(self._spill_fd)
            except OSError:
                pass
            self._spill_fd = None

    def value(self) -> str:
        return self._data.decode(errors="replace")


def _run_output(run_id: Any) -> tuple[_BoundedTextBuffer, _BoundedTextBuffer]:
    budget = _LogBudget()
    try:
        _SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return (
        _BoundedTextBuffer(budget, run_log_path(run_id, "stdout", root=_SCRATCH_ROOT)),
        _BoundedTextBuffer(budget, run_log_path(run_id, "stderr", root=_SCRATCH_ROOT)),
    )


def _end_run_output(
    run_id: Any, stdout: _BoundedTextBuffer, stderr: _BoundedTextBuffer
) -> None:
    for stream, buffer in (("stdout", stdout), ("stderr", stderr)):
        buffer.close_spill()
        try:
            run_log_path(run_id, stream, root=_SCRATCH_ROOT).unlink(missing_ok=True)
        except OSError:
            pass


class RevisionBuiltForAnotherRuntime(ValueError):
    """An artifact whose dependencies were built for another platform."""


def _exit_when_orphaned(runtime_pid: int | None) -> None:
    """Kill this worker's process group once the runtime that started it dies.

    A worker reads its requests from the runtime, so it notices the runtime
    has gone only after the call it is running returns -- never, for a call
    that does not. Its parent changes when the runtime dies; this checks.

    Against the pid the runtime passed, not one read here: a runtime that died
    before this line ran has already been replaced as the parent, and reading
    it now would watch the replacement. Checked once before the artifact is
    imported -- whose top level may never return -- and then every second.
    """
    parent = runtime_pid if runtime_pid is not None else os.getppid()

    def orphaned() -> bool:
        return os.getppid() != parent

    def kill_group() -> None:
        os.killpg(os.getpgid(0), signal.SIGKILL)

    if orphaned():
        kill_group()

    def watch() -> None:
        while True:
            threading.Event().wait(1.0)
            if orphaned():
                kill_group()

    threading.Thread(target=watch, name="parent-watch", daemon=True).start()


class LoadedRevision:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.manifest = FunctionArtifactManifest.model_validate_json(
            (self.root / "manifest.json").read_bytes()
        )
        expected_abi = runtime_abi()
        if self.manifest.runtime_abi != expected_abi:
            # Before anything is imported: a dependency's compiled extension
            # built for another platform fails to load with a message about
            # the extension, not about where the function was built.
            raise RevisionBuiltForAnotherRuntime(
                f"This revision was built for {self.manifest.runtime_abi}, and "
                f"functions here run on {expected_abi}. A function's current "
                "revision is rebuilt for where functions run when it is "
                "called; an earlier revision run by reference runs only where "
                "it was built."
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
    request: WorkerRequest,
    *,
    scratch: Path | None = None,
    deadline: datetime | None = None,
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
        "LEMMA_FUNCTION_DEADLINE": deadline.isoformat() if deadline else None,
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
    previous_cwd: str | None = None
    if scratch is not None:
        # ``tempfile`` caches its directory on first use, so the variable alone
        # would not move a process that had already asked.
        tempfile.tempdir = str(scratch)
        # A relative path is a temporary file too: ``open("out.csv", "w")``
        # goes with the run, not into the directory every later run inherits.
        previous_cwd = os.getcwd()
        os.chdir(scratch)
    try:
        yield
    finally:
        if previous_cwd is not None:
            _restore_cwd(previous_cwd)
        tempfile.tempdir = previous_tempdir
        for key, value in previous.items():
            if value is _MISSING_ENV:
                os.environ.pop(key, None)
            else:
                os.environ[key] = str(value)


def _restore_cwd(previous: str) -> None:
    # Even after a function's own chdir: the next run on this worker must not
    # start wherever this one left it, nor inside a scratch about to go.
    try:
        os.chdir(previous)
    except OSError:
        os.chdir(_SCRATCH_ROOT)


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
    # The deadline the function is told is the one it is held to: the soft
    # one, when it is cancelled. The hard kill a few seconds later is the
    # server's backstop, not time the function has.
    deadline = _soft_deadline(request.deadline_at)
    binding = FunctionInvocationBinding(
        base_url=request.lemma_base_url,
        token=request.lemma_token,
        pod_id=identity.pod_id,
        organization_id=identity.organization_id,
        run_id=request.run_id,
    )
    with (
        _invocation_environment(request, scratch=scratch, deadline=deadline),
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
            extra["deadline"] = deadline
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
            deadline,
            grace=_blocked_loop_grace(deadline, request.deadline_at),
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
    stdout: _BoundedTextBuffer,
    stderr: _BoundedTextBuffer,
) -> WorkerResponse:
    scratch: Path | None = None
    try:
        scratch = make_run_scratch(request.run_id, root=_SCRATCH_ROOT)
        with redirect_stdout(stdout), redirect_stderr(stderr):
            output = await execute_loaded(request, revision, scratch=scratch)
        return _response(stdout, stderr, output=output)
    except BaseException as exc:
        return _response(stdout, stderr, error=_failure(exc))
    finally:
        if scratch is not None:
            shutil.rmtree(scratch, ignore_errors=True)


def _response(
    stdout: _BoundedTextBuffer | None,
    stderr: _BoundedTextBuffer | None,
    *,
    output: JsonObject | None = None,
    error: RuntimeFailure | None = None,
) -> WorkerResponse:
    """The reply for a run, with what it printed."""
    return WorkerResponse(
        ok=error is None,
        output_data=output,
        error=error,
        stdout=stdout.value() if stdout is not None else "",
        stderr=stderr.value() if stderr is not None else "",
        output_truncated=bool(
            (stdout is not None and stdout.truncated)
            or (stderr is not None and stderr.truncated)
        ),
    )


def _frame(model: WorkerReady | WorkerResponse) -> bytes:
    """One protocol frame's body, kept under the reader's limit.

    The result is capped on its own, but logs that escape badly in JSON can
    still push a frame past the limit; they are cut, not the result. Serialised
    straight to bytes: the ``str`` a ``model_dump_json`` makes first was one
    more copy of a frame that may be megabytes.
    """

    body = model.__pydantic_serializer__.to_json(model)
    while (
        isinstance(model, WorkerResponse)
        and len(body) > WORKER_FRAME_LIMIT_BYTES
        and (model.stdout or model.stderr)
    ):
        model = model.model_copy(
            update={
                "stdout": model.stdout[: len(model.stdout) // 2],
                "stderr": model.stderr[: len(model.stderr) // 2],
                "output_truncated": True,
            }
        )
        body = model.__pydantic_serializer__.to_json(model)
    return body


def _write_protocol(stream: BinaryIO, model: WorkerReady | WorkerResponse) -> None:
    """A frame is its length on a line of its own, then that many bytes.

    The length comes first so the server can decide, before it holds any of a
    large frame, whether it may read one now (``worker_pool.read_frame``).
    """

    body = _frame(model)
    stream.write(b"%d\n" % len(body))
    stream.write(body)
    stream.flush()


def serve(root: Path, *, runtime_pid: int | None = None) -> int:
    protocol_out = sys.stdout.buffer
    # User/module output must never corrupt the stdout framing channel.
    sys.stdout = sys.stderr
    _exit_when_orphaned(runtime_pid)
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
        request: WorkerRequest | None = None
        stdout: _BoundedTextBuffer | None = None
        stderr: _BoundedTextBuffer | None = None
        try:
            request = WorkerRequest.model_validate_json(line)
            stdout, stderr = _run_output(request.run_id)
            response = asyncio.run(_serve_request(request, revision, stdout, stderr))
        except BaseException as exc:
            # Also an alarm that landed in the event loop and broke it: the
            # run still answers with what it printed.
            response = _response(stdout, stderr, error=_failure(exc))
        finally:
            if request is not None and stdout is not None and stderr is not None:
                _end_run_output(request.run_id, stdout, stderr)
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
    parser.add_argument(
        "--runtime-pid",
        type=int,
        default=None,
        help="the runtime that started this worker; it is killed once that dies",
    )
    args = parser.parse_args()
    if args.artifact_root is None:
        parser.error("--artifact-root is required")
    raise SystemExit(serve(args.artifact_root, runtime_pid=args.runtime_pid))


if __name__ == "__main__":
    main()
