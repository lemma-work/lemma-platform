"""Each run's own temporary directory, removed when the run ends.

A function sandbox is paused with its memory and resumed, so whatever a run
left in ``/tmp`` outlived it -- and every run after it -- until the disk filled
and the next import failed. A run now gets a fresh directory as ``TMPDIR``
(``TEMP``, ``TMP`` and ``tempfile.tempdir`` too), and it goes with the run.

The worker removes its run's directory itself. A worker killed at the hard
deadline cannot, so the server removes it by run id as well.

A run's stdout and stderr are also written through to two files beside that
directory (not in it, where the function could remove them with its own
temporary files). A worker killed at the hard deadline takes its in-memory
logs with it; the server reads these instead, so the run still fails with what
it printed.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import tempfile
from uuid import UUID


RUN_SCRATCH_PREFIX = "lemma-run-"
RUN_LOG_PREFIX = "lemma-run-log-"
LOG_STREAMS = ("stdout", "stderr")


def run_scratch_root() -> Path:
    """Where run directories are made: the sandbox's own temp directory.

    Read from the environment rather than ``tempfile.gettempdir()`` so a worker
    in the middle of a run -- with ``TMPDIR`` pointing into that run's own
    directory -- never nests the next run inside it.
    """

    configured = os.environ.get("LEMMA_FUNCTION_RUN_SCRATCH_ROOT")
    return Path(configured) if configured else Path(tempfile.gettempdir())


def make_run_scratch(run_id: UUID, *, root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=f"{RUN_SCRATCH_PREFIX}{run_id}-", dir=root))


def run_log_path(run_id: UUID, stream: str, *, root: Path) -> Path:
    """Where a run's ``stream`` ("stdout" or "stderr") is written through to."""

    return root / f"{RUN_LOG_PREFIX}{run_id}.{stream}"


def read_run_logs(run_id: UUID, *, root: Path, limit: int) -> tuple[str, str, bool]:
    """What a run wrote to stdout and stderr before it was killed.

    At most ``limit`` bytes of the two together, stdout first, and whether
    anything was cut. Missing files read as empty: a run killed before it
    printed, or a worker that could not open them.
    """

    texts: list[str] = []
    remaining = limit
    truncated = False
    for stream in LOG_STREAMS:
        try:
            with run_log_path(run_id, stream, root=root).open("rb") as handle:
                data = handle.read(remaining + 1)
        except OSError:
            data = b""
        if len(data) > remaining:
            data = data[:remaining]
            truncated = True
        remaining -= len(data)
        texts.append(data.decode(errors="replace"))
    return texts[0], texts[1], truncated


def remove_run_scratch(run_id: UUID, *, root: Path) -> None:
    """Remove every directory and log file made for this run. Gone already is fine."""

    for path in root.glob(f"{RUN_SCRATCH_PREFIX}{run_id}-*"):
        shutil.rmtree(path, ignore_errors=True)
    for stream in LOG_STREAMS:
        run_log_path(run_id, stream, root=root).unlink(missing_ok=True)
