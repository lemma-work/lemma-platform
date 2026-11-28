"""Each run's own temporary directory, removed when the run ends.

A function sandbox is paused with its memory and resumed, so whatever a run
left in ``/tmp`` outlived it -- and every run after it -- until the disk filled
and the next import failed. A run now gets a fresh directory as ``TMPDIR``
(``TEMP``, ``TMP`` and ``tempfile.tempdir`` too), and it goes with the run.

The worker removes its run's directory itself. A worker killed at the hard
deadline cannot, so the server removes it by run id as well.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import tempfile
from uuid import UUID


RUN_SCRATCH_PREFIX = "lemma-run-"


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


def remove_run_scratch(run_id: UUID, *, root: Path) -> None:
    """Remove every directory made for this run. Gone already is fine."""

    for path in root.glob(f"{RUN_SCRATCH_PREFIX}{run_id}-*"):
        shutil.rmtree(path, ignore_errors=True)
