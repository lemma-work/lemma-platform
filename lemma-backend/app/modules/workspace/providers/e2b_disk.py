"""Whether a function sandbox's disk has filled, read when it is acquired.

A function sandbox is paused with its memory and resumed, so what its runs
wrote to the disk stayed, run after run, until imports failed. It owns no
durable disk -- the artifact is refetched from the gateway -- so one past the
line is replaced: a cold start costs less than every run after it failing.
A workspace is never asked: there the sandbox *is* the disk.

Read on every path that hands a sandbox out, not only on create: a sandbox
that is resumed or reused never reaches create, and those are most of them.
On those paths it is read at most once per ``DISK_CHECK_INTERVAL_SECONDS`` per
sandbox, so the warm path does not pay a command round trip every time.

A sandbox with a run in progress is never replaced, however full: killing it
would kill the run. It is replaced on a later acquire, once it is idle.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from functools import lru_cache
from typing import Protocol
from uuid import UUID

from redis.exceptions import RedisError

from app.modules.workspace.domain.sandbox import SandboxKind

from sandbox_runtime.errors import SandboxError

from app.core.config import settings
from app.core.infrastructure.cache.redis_json_cache import RedisJsonCache
from app.core.log.log import get_logger
from app.modules.workspace.providers.base import (
    ProviderCreateSpec,
    ProviderFailed,
    ProviderGone,
    ProviderInstance,
    ProviderNotReady,
    ProviderRejected,
)
from app.modules.workspace.providers.e2b_common import sdk_errors

logger = get_logger(__name__)

#: A function sandbox this full when it is ensured is replaced.
FUNCTION_DISK_RECYCLE_FRACTION = 0.9
#: The probe's own bound, so a wedged sandbox cannot hold an ensure.
_DISK_PROBE_TIMEOUT_SECONDS = 10
_DISK_PROBE = "df -P /tmp"
#: Lists the directory and log files of every run in progress (the function
#: runtime's ``run_scratch``, under the sandbox's ``/tmp``). One per line.
_RUNS_PROBE = "find /tmp -maxdepth 1 -name 'lemma-run-*'"
_RUN_ENTRY_PREFIX = "/tmp/lemma-run-"
#: How often a resumed or reused sandbox's disk is read.
DISK_CHECK_INTERVAL_SECONDS = 300


class _CommandResult(Protocol):
    stdout: str


class _Commands(Protocol):
    async def run(self, cmd: str, *, timeout: float) -> _CommandResult: ...


class _Sandbox(Protocol):
    commands: _Commands


async def function_disk_drift(
    connect: Callable[[str], Awaitable[_Sandbox]],
    existing: ProviderInstance,
    spec: ProviderCreateSpec,
) -> tuple[str, ...]:
    """``("disk_full",)`` for a function sandbox to replace, read as drift.

    Reported as drift so the one branch that already replaces a drifted
    function sandbox -- and only a function sandbox -- replaces this one too.
    """
    if spec.kind is not SandboxKind.FUNCTION:
        return ()
    full = await function_disk_full(
        lambda: connect(existing.provider_id), spec.sandbox_id
    )
    return ("disk_full",) if full else ()


async def function_disk_full(
    connect: Callable[[], Awaitable[_Sandbox]], sandbox_id: UUID
) -> bool:
    """Whether this function sandbox's disk is past the recycle line and it is
    idle, so it may be replaced now.

    Connecting resumes a paused sandbox, which the ensure that asked was about
    to do anyway. A sandbox that cannot answer is left to readiness to judge:
    an unanswered probe is not evidence of a full disk, nor of an idle one.
    """
    try:
        sandbox = await connect()
        with sdk_errors():
            result = await sandbox.commands.run(
                _DISK_PROBE, timeout=_DISK_PROBE_TIMEOUT_SECONDS
            )
        used = disk_used_fraction(str(getattr(result, "stdout", "") or ""))
        if used is None or used < FUNCTION_DISK_RECYCLE_FRACTION:
            return False
        # Asked only of a full one: an idle sandbox with room is the norm.
        with sdk_errors():
            listing = await sandbox.commands.run(
                _RUNS_PROBE, timeout=_DISK_PROBE_TIMEOUT_SECONDS
            )
    except (
        SandboxError,
        ProviderFailed,
        ProviderGone,
        ProviderNotReady,
        ProviderRejected,
    ) as exc:
        logger.warning(
            "workspace.e2b.function_disk_unreadable.degraded",
            sandbox_id=str(sandbox_id),
            error_type=type(exc).__name__,
            exc_info=True,
        )
        return False
    runs = runs_in_progress(str(getattr(listing, "stdout", "") or ""))
    if runs:
        logger.warning(
            "workspace.e2b.function_disk_full_busy.degraded",
            sandbox_id=str(sandbox_id),
            used_fraction=round(used, 3),
            runs_in_progress=runs,
        )
        return False
    logger.info(
        "workspace.e2b.function_disk_full_recycled",
        sandbox_id=str(sandbox_id),
        used_fraction=round(used, 3),
    )
    return True


def runs_in_progress(find_output: str) -> int:
    """How many runs ``_RUNS_PROBE`` found: each has a directory or log file.

    Counted per run id, since one run has a directory and two log files.
    """
    runs: set[str] = set()
    for line in find_output.splitlines():
        entry = line.strip()
        if not entry.startswith(_RUN_ENTRY_PREFIX):
            continue
        name = entry.removeprefix(_RUN_ENTRY_PREFIX).removeprefix("log-")
        # A run id is a UUID: 36 characters, before the directory's suffix or
        # the log file's extension.
        runs.add(name[:36])
    return len(runs)


@lru_cache(maxsize=1)
def _disk_checks() -> RedisJsonCache[str]:
    return RedisJsonCache(
        redis_url=settings.redis_url,
        key_prefix="workspace:function-disk-checked",
        ttl_seconds=DISK_CHECK_INTERVAL_SECONDS,
    )


async def disk_check_due(sandbox_id: UUID) -> bool:
    """Whether this sandbox's disk should be read on this acquire.

    Claims the interval for this caller, so concurrent acquires read it once.
    When Redis cannot answer, the disk is read: a missed throttle costs one
    command, a missed full disk costs every run after it.
    """
    try:
        return await _disk_checks().set_raw_if_absent(str(sandbox_id), "1")
    except (RedisError, OSError, TimeoutError) as exc:
        logger.warning(
            "workspace.e2b.function_disk_throttle_unavailable.degraded",
            sandbox_id=str(sandbox_id),
            error_type=type(exc).__name__,
            exc_info=True,
        )
        return True


def disk_used_fraction(df_output: str) -> float | None:
    """The used share of the filesystem in ``df -P`` output, or ``None``.

    POSIX output is one header line, then ``fs blocks used available
    capacity mount``. Used over used-plus-available, as ``df`` computes its own
    percentage, so blocks reserved for root do not read as free.
    """
    lines = [line for line in df_output.splitlines() if line.strip()]
    if len(lines) < 2:
        return None
    fields = lines[-1].split()
    if len(fields) < 4:
        return None
    try:
        used, available = int(fields[2]), int(fields[3])
    except ValueError:
        return None
    if used + available <= 0:
        return None
    return used / (used + available)
