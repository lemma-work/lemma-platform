"""A run's working directory is its own scratch, and goes with it.

The worker made a scratch directory per run and pointed ``TMPDIR`` at it, but
left the process in the directory it was started in -- the sandbox's shared
``/tmp``. A function writing ``open("out.csv", "w")`` wrote there, the file
outlived the run, and every run after it, until the disk filled.

Real revision workers for the protocol; the context manager in-process for
what the worker's own directory is between runs.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
from uuid import uuid4

import pytest

from sandbox_runtime.function import worker
from sandbox_runtime.function.runtime_models import (
    FunctionArtifactManifest,
    RuntimeIdentity,
    WorkerRequest,
    WorkerResponse,
)
from sandbox_runtime.function.worker_pool import RevisionWorkerRegistry


_SOURCE = """
import os
from pydantic import BaseModel

class Input(BaseModel):
    wander: bool = False

class Output(BaseModel):
    cwd: str
    tmpdir: str
    pid: int
    found_previous: bool

def execute(ctx, data):
    cwd = os.getcwd()
    found_previous = os.path.exists("relative.txt")
    with open("relative.txt", "w") as handle:
        handle.write("x")
    if data.wander:
        os.chdir("/")
    return Output(
        cwd=cwd,
        tmpdir=os.environ["TMPDIR"],
        pid=os.getpid(),
        found_previous=found_previous,
    )
""".strip()


def _artifact(root: Path) -> tuple[Path, FunctionArtifactManifest]:
    artifact = root / ("d" * 64)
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


async def _run_twice(tmp_path: Path) -> tuple[WorkerResponse, WorkerResponse]:
    """Two runs on one revision worker: the first writes and wanders off."""

    artifact, manifest = _artifact(tmp_path)
    function_id = uuid4()
    registry = RevisionWorkerRegistry(max_workers=1)
    responses: list[WorkerResponse] = []
    try:
        for wander in (True, False):
            run_id = uuid4()
            deadline = datetime.now(timezone.utc) + timedelta(seconds=20)
            responses.append(
                await registry.execute(
                    function_id=function_id,
                    revision_hash=f"sha256:{'d' * 64}",
                    artifact_root=artifact,
                    run_id=run_id,
                    request=WorkerRequest(
                        artifact_root=str(artifact),
                        manifest=manifest,
                        run_id=run_id,
                        input_data={"wander": wander},
                        config=None,
                        identity=RuntimeIdentity(
                            user_id=uuid4(),
                            pod_id=uuid4(),
                            function_id=function_id,
                            function_name="cwd",
                        ),
                        lemma_token="test-token",
                        lemma_base_url="https://api.example.test",
                        deadline_at=deadline,
                    ),
                    deadline_at=deadline,
                )
            )
    finally:
        await registry.close()
    return responses[0], responses[1]


@pytest.mark.asyncio
async def test_each_run_works_in_its_own_scratch_and_leaves_nothing(
    tmp_path: Path,
) -> None:
    first, second = await _run_twice(tmp_path)

    assert first.ok, first.error
    assert second.ok, second.error
    one = first.output_data or {}
    two = second.output_data or {}
    # The same worker process served both: reuse is what made the leak.
    assert one["pid"] == two["pid"]
    # Resolved: on macOS the temp root is a symlink (/var -> /private/var).
    assert Path(str(one["cwd"])) == Path(str(one["tmpdir"])).resolve()
    assert Path(str(two["cwd"])) == Path(str(two["tmpdir"])).resolve()
    assert one["cwd"] != two["cwd"]
    # The first run's relative write went with its scratch; the second run,
    # though the first changed directory to "/", did not start there.
    assert not Path(str(one["cwd"])).exists()
    assert not Path(str(two["cwd"])).exists()
    assert two["found_previous"] is False


def _request() -> WorkerRequest:
    function_id = uuid4()
    return WorkerRequest(
        artifact_root="/unused",
        manifest=FunctionArtifactManifest(
            runtime_abi="lemma-function-python-3.14-linux-x86_64-1",
            builder_digest="test",
            source_path="function.py",
            input_model="Input",
            output_model="Output",
            entrypoint="execute",
        ),
        run_id=uuid4(),
        input_data={},
        config=None,
        identity=RuntimeIdentity(
            user_id=uuid4(),
            pod_id=uuid4(),
            function_id=function_id,
            function_name="cwd",
        ),
        lemma_token="test-token",
        lemma_base_url="https://api.example.test",
        deadline_at=datetime.now(timezone.utc) + timedelta(seconds=20),
    )


def test_the_worker_returns_to_its_directory_after_a_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.chdir(home)

    with worker._invocation_environment(_request(), scratch=scratch):
        assert Path.cwd() == scratch.resolve()
        os.chdir(tmp_path)  # the function wanders off

    assert Path.cwd() == home.resolve()


def test_a_vanished_home_falls_back_to_the_scratch_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.chdir(home)
    monkeypatch.setattr(worker, "_SCRATCH_ROOT", root)

    with worker._invocation_environment(_request(), scratch=scratch):
        home.rmdir()

    assert Path.cwd() == root.resolve()


def test_without_a_scratch_the_directory_is_left_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    with worker._invocation_environment(_request(), scratch=None):
        assert Path.cwd() == tmp_path.resolve()

    assert Path.cwd() == tmp_path.resolve()
