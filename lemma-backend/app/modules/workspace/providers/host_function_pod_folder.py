"""A host function runtime's pod folder, as the unconfined backend handles it.

The confined function can write anything inside its pod's folder, so nothing
here follows a link or trusts what it finds there. See ``host_function``.
"""

from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path
from typing import IO

from app.modules.workspace.providers.base import ProviderFailed

#: Each runtime's own log, in its pod's folder; replaced when it passes this.
_LOG_LIMIT_BYTES = 4 * 1024 * 1024
_LOG_TAIL_BYTES = 2000


def _prepare_pod_root(root: Path, log_path: Path) -> IO[bytes]:
    """The pod's folder and the four inside it, as real folders.

    Everything here is the function's to write except the pod's folder entry
    itself (the profile denies that), so anything in its place that is not a
    plain folder -- a link to somewhere else above all -- is removed, never
    followed, before this unconfined backend makes or opens anything in it.
    """
    # The configured folder above is the backend's own, not the function's:
    # made on first use (a fresh install has none), with its parents.
    root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _ensure_real_folder(root)
    for name in ("home", "tmp", "cache"):
        _ensure_real_folder(root / name)
    # Run scratch belongs to the runs of the runtime that made it.
    _remove_entry(root / "runs")
    (root / "runs").mkdir(mode=0o700)
    return _open_runtime_log(log_path)


def _ensure_real_folder(path: Path) -> None:
    try:
        existing = os.lstat(path)
    except FileNotFoundError:
        existing = None
    if existing is not None and not stat.S_ISDIR(existing.st_mode):
        path.unlink()
        existing = None
    if existing is None:
        path.mkdir(mode=0o700)


def _remove_entry(path: Path) -> None:
    try:
        existing = os.lstat(path)
    except FileNotFoundError:
        return
    if stat.S_ISDIR(existing.st_mode):
        shutil.rmtree(path)
    else:
        path.unlink()


def _open_runtime_log(log_path: Path) -> IO[bytes]:
    """The runtime's log, opened by this unconfined backend without trusting
    what the confined function may have left at its path.

    The folder is the function's to write, so ``runtime.log`` may be a symlink
    or a hard link to any file this user can write -- a shell profile, a
    LaunchAgent -- and appending the runtime's output, which the function
    controls, through it would write outside the sandbox. Anything but a
    plain file with one link is removed, never followed, and the open refuses
    a link that appears in between (``O_NOFOLLOW``) and checks what it got.
    """
    try:
        existing = os.lstat(log_path)
    except FileNotFoundError:
        existing = None
    if existing is not None and (
        not stat.S_ISREG(existing.st_mode)
        or existing.st_nlink != 1
        or existing.st_size > _LOG_LIMIT_BYTES
    ):
        _remove_entry(log_path)
    # Non-blocking: a FIFO planted in between would otherwise hold the open.
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    descriptor = os.open(log_path, flags, 0o600)
    opened = os.fstat(descriptor)
    if not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1:
        os.close(descriptor)
        raise ProviderFailed(
            "The function runtime's log on this Mac is not a plain file"
        )
    os.set_blocking(descriptor, True)
    return os.fdopen(descriptor, "ab")


def _log_tail(path: Path) -> str:
    """The end of the runtime's log, or "no output".

    The function may have put anything at this path by now. Opened without
    following a link and without blocking -- a FIFO would otherwise hold the
    open until a writer came -- and read only if it is a plain file.
    """
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            os.close(descriptor)
            return "no output"
        with os.fdopen(descriptor, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - _LOG_TAIL_BYTES))
            return handle.read().decode(errors="replace").strip() or "no output"
    except OSError:
        return "no output"
