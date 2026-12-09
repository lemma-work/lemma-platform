"""Stopping a host function runtime's process group.

The runtime runs in a process group of its own, its workers in it, so the
group is what is signalled.
"""

from __future__ import annotations

import asyncio
import os
import signal
from collections.abc import Coroutine
from uuid import UUID

from app.core.log.log import get_logger
from app.core.request_context import create_inherited_task

logger = get_logger(__name__)

#: How long a runtime gets to stop by itself -- its lifespan stops every
#: worker -- before its process group is signalled.
STOP_GRACE_SECONDS = 5.0
#: How long each signal gets before the next, or before giving up.
KILL_GRACE_SECONDS = 2.0
#: How many times an ungraceful stop sends ``SIGKILL`` before it gives up.
KILL_ATTEMPTS = 5


class Retiring:
    """Runtimes being stopped, by sandbox.

    A runtime leaves the provider's books the moment it is retired, and its
    stop runs in a task of its own: a cancelled caller cannot leave it half
    done, and ``create`` waits here for every predecessor of its sandbox, so
    two runtimes for one sandbox -- the old one refusing only the old browser
    ports -- never overlap, whichever path retired the old one.
    """

    def __init__(self) -> None:
        self._stops: dict[UUID, set[asyncio.Task[None]]] = {}

    def start(
        self, sandbox_id: UUID, stop: Coroutine[object, object, None]
    ) -> asyncio.Task[None]:
        task = create_inherited_task(stop, name="host-function-stop")
        stops = self._stops.setdefault(sandbox_id, set())
        stops.add(task)

        def finished(done: asyncio.Task[None]) -> None:
            stops.discard(done)
            if not stops and self._stops.get(sandbox_id) is stops:
                del self._stops[sandbox_id]

        task.add_done_callback(finished)
        return task

    async def finished(self, sandbox_id: UUID) -> None:
        """Once every runtime of ``sandbox_id`` being stopped has stopped."""
        stops = tuple(self._stops.get(sandbox_id, ()))
        if stops:
            await asyncio.shield(asyncio.gather(*stops, return_exceptions=True))

    def pending(self) -> tuple[asyncio.Task[None], ...]:
        return tuple(task for stops in self._stops.values() for task in stops)


async def stop_process_group(
    process: asyncio.subprocess.Process, *, sandbox_id: UUID, graceful: bool
) -> None:
    """Its stdin closed and a grace to finish, then ``SIGTERM``, then
    ``SIGKILL`` -- or, not ``graceful``, ``SIGKILL`` at once, and again
    until it has exited or ``KILL_ATTEMPTS`` have gone unanswered."""
    if process.returncode is None and process.stdin is not None:
        process.stdin.close()
    if graceful and await exited_within(process, STOP_GRACE_SECONDS):
        return
    signals = (
        (signal.SIGTERM, signal.SIGKILL)
        if graceful
        else (signal.SIGKILL,) * KILL_ATTEMPTS
    )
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
