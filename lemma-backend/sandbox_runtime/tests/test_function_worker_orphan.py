"""A revision worker outlives no runtime, however early the runtime dies.

Workers run in their own sessions, so a signal to the runtime's process group
does not reach them, and an artifact whose top level never returns never reads
the stdin EOF that would tell it. Each case here starts a real worker from a
stand-in runtime and, whatever happens, kills the worker's group at the end:
the worker loops forever on purpose.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path


import sandbox_runtime
from sandbox_runtime.function.runtime_models import (
    FunctionArtifactManifest,
    runtime_abi,
)

_BACKEND_ROOT = Path(sandbox_runtime.__file__).resolve().parents[1]

#: Starts a worker the way ``worker_pool`` does -- its own session, this
#: process's pid as the runtime's -- prints the worker's pid, and dies at once,
#: usually before the worker has run a line.
_RUNTIME_THAT_DIES = """
import os, subprocess, sys
worker = subprocess.Popen(
    [sys.executable, "-m", "sandbox_runtime.function.worker", "--serve",
     "--artifact-root", sys.argv[1], "--runtime-pid", str(os.getpid())],
    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    start_new_session=True,
)
print(worker.pid, flush=True)
os._exit(0)
"""


def _looping_artifact(root: Path) -> Path:
    artifact = root / "artifact"
    artifact.mkdir()
    manifest = FunctionArtifactManifest(
        runtime_abi=runtime_abi(),
        builder_digest="test",
        source_path="function.py",
        input_model="Input",
        output_model="Output",
        entrypoint="execute",
    )
    (artifact / "manifest.json").write_text(manifest.model_dump_json())
    (artifact / "function.py").write_text("while True:\n    pass\n")
    return artifact


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _kill_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError, PermissionError:
        pass


def test_a_worker_whose_runtime_died_before_it_started_is_killed(
    tmp_path: Path,
) -> None:
    artifact = _looping_artifact(tmp_path)
    runtime = subprocess.run(
        [sys.executable, "-c", _RUNTIME_THAT_DIES, str(artifact)],
        cwd=_BACKEND_ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    worker_pid = int(runtime.stdout.strip())
    try:
        deadline = time.monotonic() + 15
        while _alive(worker_pid) and time.monotonic() < deadline:
            time.sleep(0.1)
        assert not _alive(worker_pid), "the worker outlived the runtime that started it"
    finally:
        _kill_group(worker_pid)


def test_a_worker_whose_runtime_lives_starts_normally(tmp_path: Path) -> None:
    """The check passes for the runtime that is still there: a worker for an
    artifact that is not there reports so, rather than being killed."""
    worker = subprocess.run(
        [
            sys.executable,
            "-m",
            "sandbox_runtime.function.worker",
            "--serve",
            "--artifact-root",
            str(tmp_path / "missing"),
            "--runtime-pid",
            str(os.getpid()),
        ],
        cwd=_BACKEND_ROOT,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=30,
        start_new_session=True,
    )
    assert worker.returncode == 1, worker.stderr
    assert b'"ready":false' in worker.stdout.replace(b" ", b"")
