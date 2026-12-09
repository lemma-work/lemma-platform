"""What a run may return and log, how it ends at its deadline, and what it leaves.

Real revision workers -- subprocesses of this interpreter -- because every one
of these is a property of the protocol between the server and that process.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import time
from uuid import UUID, uuid4

import pytest

from sandbox_runtime.function import runner
from sandbox_runtime.function.run_scratch import RUN_SCRATCH_PREFIX, run_scratch_root
from sandbox_runtime.function.runtime_models import (
    MAX_LOG_BYTES,
    MAX_OUTPUT_BYTES,
    FunctionArtifactManifest,
    RuntimeIdentity,
    WorkerRequest,
    WorkerResponse,
)
from sandbox_runtime.function.worker_pool import RevisionWorkerRegistry


_SOURCE = """
import asyncio
import os
import sys
import tempfile
import time
from pydantic import BaseModel

class Input(BaseModel):
    mode: str
    size: int = 0

class Output(BaseModel):
    text: str = ""
    deadline: str | None = None
    env_deadline: str | None = None
    remaining: float | None = None
    tmpdir: str = ""
    tempfile_dir: str = ""

def _sync(ctx, data):
    print("started sync", flush=True)
    try:
        time.sleep(60)
    except TimeoutError:
        print("interrupted before the deadline", flush=True)
        raise
    return Output()

def _stubborn(ctx, data):
    print("started stubborn", flush=True)
    while True:
        try:
            time.sleep(60)
        except TimeoutError:
            print("ignored the deadline", flush=True)

async def _async_blocking(ctx, data):
    print("started blocking", flush=True)
    try:
        time.sleep(60)
    except TimeoutError:
        print("interrupted in place", flush=True)
        raise
    return Output()

async def _async(ctx, data):
    print("started async", flush=True)
    try:
        await asyncio.sleep(60)
    except asyncio.CancelledError:
        print("cancelled cleanly", file=sys.stderr, flush=True)
        raise
    return Output()

def execute(ctx, data):
    if data.mode == "big_result":
        return Output(text="x" * data.size)
    if data.mode == "big_logs":
        print("y" * data.size)
        print("z" * data.size, file=sys.stderr)
        return Output(text="ok")
    if data.mode == "sync_hang":
        return _sync(ctx, data)
    if data.mode == "async_hang":
        return _async(ctx, data)
    if data.mode == "stubborn":
        return _stubborn(ctx, data)
    if data.mode == "both_logs":
        sys.stdout.write("o" * data.size)
        sys.stderr.write("e" * data.size)
        return Output(text="ok")
    if data.mode == "async_blocking":
        return _async_blocking(ctx, data)
    if data.mode == "deadline":
        return Output(
            deadline=ctx.deadline.isoformat() if ctx.deadline else None,
            env_deadline=os.environ.get("LEMMA_FUNCTION_DEADLINE"),
            remaining=ctx.remaining_seconds(),
        )
    if data.mode == "tmp":
        with open(os.path.join(tempfile.gettempdir(), "left-behind"), "w") as f:
            f.write("x")
        return Output(tmpdir=os.environ["TMPDIR"], tempfile_dir=tempfile.gettempdir())
    raise ValueError(data.mode)
""".strip()


def _artifact(root: Path) -> tuple[Path, FunctionArtifactManifest]:
    artifact = root / ("c" * 64)
    artifact.mkdir()
    manifest = FunctionArtifactManifest(
        runtime_abi="lemma-function-python-3.14-linux-x86_64-1",
        builder_digest="test",
        source_path="function.py",
        input_model="Input",
        output_model="Output",
        entrypoint="execute",
    )
    (artifact / "manifest.json").write_text(manifest.model_dump_json())
    (artifact / "function.py").write_text(_SOURCE)
    return artifact, manifest


async def _run(
    tmp_path: Path,
    input_data: dict[str, object],
    *,
    seconds: float = 20,
    run_id: UUID | None = None,
) -> WorkerResponse:
    artifact, manifest = _artifact(tmp_path)
    function_id = uuid4()
    deadline = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    run_id = run_id or uuid4()
    registry = RevisionWorkerRegistry(max_workers=2)
    try:
        return await registry.execute(
            function_id=function_id,
            revision_hash=f"sha256:{'c' * 64}",
            artifact_root=artifact,
            run_id=run_id,
            request=WorkerRequest(
                artifact_root=str(artifact),
                manifest=manifest,
                run_id=run_id,
                input_data=input_data,
                config=None,
                identity=RuntimeIdentity(
                    user_id=uuid4(),
                    pod_id=uuid4(),
                    function_id=function_id,
                    function_name="limits",
                ),
                lemma_token="test-token",
                lemma_base_url="https://api.example.test",
                deadline_at=deadline,
            ),
            deadline_at=deadline,
        )
    finally:
        await registry.close()


# -- #15: results and logs past asyncio's 64 KiB line limit -------------------


@pytest.mark.asyncio
async def test_a_result_larger_than_64_kib_comes_back(tmp_path: Path) -> None:
    response = await _run(tmp_path, {"mode": "big_result", "size": 200_000})

    assert response.ok, response.error
    assert response.output_data is not None
    assert len(str(response.output_data["text"])) == 200_000


@pytest.mark.asyncio
async def test_logs_larger_than_64_kib_come_back(tmp_path: Path) -> None:
    response = await _run(tmp_path, {"mode": "big_logs", "size": 200_000})

    assert response.ok, response.error
    assert "y" * 200_000 in response.stdout
    assert "z" * 200_000 in response.stderr


@pytest.mark.asyncio
async def test_a_result_over_the_cap_fails_with_its_size(tmp_path: Path) -> None:
    response = await _run(
        tmp_path, {"mode": "big_result", "size": MAX_OUTPUT_BYTES + 10}
    )

    assert not response.ok
    assert response.error is not None
    assert response.error.name == "FunctionResultTooLarge"
    assert f"the limit is {MAX_OUTPUT_BYTES} bytes" in response.error.message
    assert "function result is" in response.error.message


def test_logs_are_cut_before_a_line_outgrows_the_reader() -> None:
    from sandbox_runtime.function.runtime_models import WORKER_FRAME_LIMIT_BYTES
    from sandbox_runtime.function.worker import _frame

    # Control characters escape to six bytes each in JSON.
    noisy = "\x01" * (4 * 1024 * 1024)
    line = _frame(WorkerResponse(ok=True, output_data={}, stdout=noisy, stderr=noisy))

    assert len(line) <= WORKER_FRAME_LIMIT_BYTES
    assert WorkerResponse.model_validate_json(line).output_truncated


@pytest.mark.asyncio
async def test_stdout_and_stderr_share_one_log_budget(tmp_path: Path) -> None:
    """The backend keeps MAX_LOG_BYTES of the two together; carrying more only
    made every frame bigger."""
    size = 3 * 1024 * 1024
    response = await _run(tmp_path, {"mode": "both_logs", "size": size})

    assert response.ok, response.error
    assert response.stdout == "o" * size
    assert len(response.stdout) + len(response.stderr) == MAX_LOG_BYTES
    assert response.output_truncated


@pytest.mark.asyncio
async def test_a_large_frame_waits_for_a_slot_and_a_small_one_does_not() -> None:
    from sandbox_runtime.function.worker_pool import LARGE_FRAME_BYTES, read_frame

    def _reader(size: int) -> asyncio.StreamReader:
        reader = asyncio.StreamReader()
        reader.feed_data(b"%d\n" % size + b"x" * size)
        reader.feed_eof()
        return reader

    slots = asyncio.Semaphore(1)
    await slots.acquire()

    small = await read_frame(_reader(10), len, large_frames=slots)
    large = asyncio.ensure_future(
        read_frame(_reader(LARGE_FRAME_BYTES), len, large_frames=slots)
    )
    await asyncio.sleep(0.05)
    assert small == 10
    assert not large.done()

    slots.release()
    assert await large == LARGE_FRAME_BYTES


# -- #11: the deadline reaches the code, and a run is cancelled before the kill


@pytest.mark.asyncio
async def test_the_function_is_told_its_deadline(tmp_path: Path) -> None:
    response = await _run(tmp_path, {"mode": "deadline"}, seconds=30)

    assert response.ok, response.error
    output = response.output_data or {}
    assert output["deadline"] is not None
    assert output["env_deadline"] is not None
    assert datetime.fromisoformat(str(output["env_deadline"])) == (
        datetime.fromisoformat(str(output["deadline"]))
    )
    remaining = float(str(output["remaining"]))
    # Told the soft deadline it is cancelled at, a few seconds before the
    # 30 s hard one, not the hard one.
    assert 20 < remaining < 28


@pytest.mark.asyncio
async def test_async_code_is_cancelled_before_the_deadline_with_its_logs(
    tmp_path: Path,
) -> None:
    response = await _run(tmp_path, {"mode": "async_hang"}, seconds=4)

    # "cancelled cleanly" is the proof it stopped before the hard deadline: a
    # killed worker prints nothing more. A wall-clock bound would also count
    # the worker's start-up, which a slow runner can push past the deadline.
    assert not response.ok
    assert response.error is not None
    assert response.error.name == "TimeoutError"
    assert "started async" in response.stdout
    assert "cancelled cleanly" in response.stderr
    # The worker answered, not the pool: a worker killed at the hard deadline
    # is reported with the same message but no traceback, and its saved logs
    # could still hold the line above.
    assert response.error.traceback


@pytest.mark.asyncio
async def test_sync_code_is_interrupted_before_the_deadline_with_its_logs(
    tmp_path: Path,
) -> None:
    response = await _run(tmp_path, {"mode": "sync_hang"}, seconds=4)

    # Only the soft interrupt lets it print: the line, not a wall-clock bound
    # that also counts the worker's start-up, proves it beat the hard deadline.
    assert "interrupted before the deadline" in response.stdout
    assert not response.ok
    assert response.error is not None
    assert response.error.name == "TimeoutError"
    assert "started sync" in response.stdout
    # The worker answered, not the pool's hard kill, which has no traceback.
    assert response.error.traceback


@pytest.mark.asyncio
async def test_async_code_that_blocks_the_loop_is_still_stopped_with_its_logs(
    tmp_path: Path,
) -> None:
    """A coroutine in ``time.sleep`` never sees the loop's cancel; it is
    interrupted where it stands instead, before the hard deadline. Only the
    soft interrupt lets it print: a hard kill ends the worker mid-sleep, so
    the line is the proof, not a wall-clock bound a slow runner can miss."""
    response = await _run(tmp_path, {"mode": "async_blocking"}, seconds=4)

    assert "interrupted in place" in response.stdout
    assert not response.ok
    assert response.error is not None
    assert response.error.name == "TimeoutError"
    assert "started blocking" in response.stdout


@pytest.mark.asyncio
async def test_code_that_swallows_the_deadline_is_killed_with_its_logs(
    tmp_path: Path,
) -> None:
    """Interrupted again and again, then killed at the hard deadline -- and
    what it printed is still the run's log, though the worker died with it."""
    run_id = uuid4()
    started = time.monotonic()
    # Long enough that the soft cancel's lead (a tenth of it) fits re-alarms.
    response = await _run(tmp_path, {"mode": "stubborn"}, seconds=10, run_id=run_id)

    assert 9.5 < time.monotonic() - started < 14
    assert not response.ok
    assert response.error is not None
    assert response.error.name == "TimeoutError"
    assert "started stubborn" in response.stdout
    # The alarm fires again after the first is swallowed.
    assert response.stdout.count("ignored the deadline") >= 2
    leftovers = [
        path for path in run_scratch_root().iterdir() if str(run_id) in path.name
    ]
    assert leftovers == []


# -- #16: a run's temporary files go with it -----------------------------------


@pytest.mark.asyncio
async def test_each_run_has_its_own_tmpdir_removed_at_the_end(
    tmp_path: Path,
) -> None:
    run_id = uuid4()
    response = await _run(tmp_path, {"mode": "tmp"}, run_id=run_id)

    assert response.ok, response.error
    output = response.output_data or {}
    tmpdir = Path(str(output["tmpdir"]))
    assert tmpdir.name.startswith(f"{RUN_SCRATCH_PREFIX}{run_id}-")
    assert output["tempfile_dir"] == str(tmpdir)
    assert not tmpdir.exists()


def _cache_entry(cache: Path, digest: str, *, size: int, age: float) -> Path:
    entry = cache / digest
    entry.mkdir(parents=True)
    (entry / "manifest.json").write_text("{}")
    (entry / "blob").write_bytes(b"x" * size)
    (entry / runner._CACHE_FILES_FILE).write_text('["manifest.json", "blob"]')
    ready = entry / ".ready"
    ready.write_text(digest)
    stamp = time.time() - age
    os.utime(ready, (stamp, stamp))
    return entry


def test_the_artifact_cache_evicts_least_recently_used_first(tmp_path: Path) -> None:
    oldest = _cache_entry(tmp_path, "a" * 64, size=1000, age=3000)
    middle = _cache_entry(tmp_path, "b" * 64, size=1000, age=2000)
    newest = _cache_entry(tmp_path, "c" * 64, size=1000, age=1000)

    removed = runner.evict_artifact_cache(
        keep=frozenset(), root=tmp_path, max_bytes=2500, disk_high_water=1.0
    )

    assert removed == ("a" * 64,)
    assert not oldest.exists()
    assert middle.exists() and newest.exists()


def test_the_artifact_cache_spares_live_and_recent_revisions(tmp_path: Path) -> None:
    live = _cache_entry(tmp_path, "a" * 64, size=1000, age=3000)
    idle = _cache_entry(tmp_path, "b" * 64, size=1000, age=2000)
    recent = _cache_entry(tmp_path, "c" * 64, size=1000, age=1)

    removed = runner.evict_artifact_cache(
        keep=frozenset({live}), root=tmp_path, max_bytes=0, disk_high_water=1.0
    )

    assert removed == ("b" * 64,)
    assert live.exists() and recent.exists() and not idle.exists()


def test_a_cache_hit_refreshes_its_last_use(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(runner, "_CACHE_ROOT", tmp_path)
    entry = _cache_entry(tmp_path, "d" * 64, size=10, age=3000)

    assert runner._cached_artifact_root("d" * 64) == entry
    assert time.time() - (entry / ".ready").stat().st_mtime < 60
