"""Stopping a host function runtime's process group.

The runtime runs in a process group of its own, its workers in it, so the
group is what is signalled.
"""

from __future__ import annotations

import asyncio
import os
import signal
from uuid import UUID

from app.core.log.log import get_logger

logger = get_logger(__name__)

#: How long a runtime gets to stop by itself -- its lifespan stops every
#: worker -- before its process group is signalled.
STOP_GRACE_SECONDS = 5.0
#: How long each signal gets before the next, or before giving up.
KILL_GRACE_SECONDS = 2.0


async def stop_process_group(
    process: asyncio.subprocess.Process, *, sandbox_id: UUID, graceful: bool
) -> None:
    """Its stdin closed and a grace to finish, then ``SIGTERM``, then
    ``SIGKILL`` -- or, not ``graceful``, ``SIGKILL`` at once."""
    if process.returncode is None and process.stdin is not None:
        process.stdin.close()
    if graceful and await exited_within(process, STOP_GRACE_SECONDS):
        return
    signals = (signal.SIGTERM, signal.SIGKILL) if graceful else (signal.SIGKILL,)
    for sig in signals:
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            return
        if await exited_within(process, KILL_GRACE_SECONDS):
            return
    logger.warning(
        "workspace.host_function.runtime_not_stopped",
        sandbox_id=str(sandbox_id),
        pid=process.pid,
    )


async def exited_within(process: asyncio.subprocess.Process, seconds: float) -> bool:
    if process.returncode is not None:
        return True
    try:
        await asyncio.wait_for(process.wait(), timeout=seconds)
    except TimeoutError:
        return False
    return True
