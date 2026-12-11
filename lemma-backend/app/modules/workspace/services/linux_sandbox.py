"""Whether a sandbox would need the Desktop VM that is switched off.

The one predicate every path asks -- provisioning, the sweeps, machine routes,
health, the agent's tools -- so that "the Linux sandbox is off" means the same
thing everywhere. It is read from configuration locald writes at start
(`WORKSPACE_LOCAL_VM_ENABLED`), never from asking the bridge: the point is to
stop reaching for a guest that is not there.

Which sandboxes it covers is decided by id, by the same `fabric_of` that
`HostRoutingProvider` routes by: one on the Mac is never in the VM, and every
other `lemma_local` sandbox is.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from app.core.infrastructure.db.uow_factory import UnitOfWorkFactory
from app.modules.workspace.config import workspace_settings
from app.modules.workspace.domain.fabric import on_this_mac
from app.modules.workspace.domain.linux_sandbox import LinuxSandboxOff


def linux_sandbox_off() -> bool:
    """Lemma Desktop running with its VM off: no `lemma_local` sandbox can run."""
    return (
        workspace_settings.provider == "lemma_local"
        and not workspace_settings.local_vm_enabled
    )


def in_absent_linux_sandbox(sandbox_id: UUID) -> bool:
    """Whether ``sandbox_id`` lives in the VM, and the VM is off."""
    return linux_sandbox_off() and not on_this_mac(sandbox_id)


def refuse_without_linux_sandbox(sandbox_id: UUID) -> None:
    """Raise `LinuxSandboxOff` before anything is recorded or asked of the VM."""
    if in_absent_linux_sandbox(sandbox_id):
        raise LinuxSandboxOff()


async def record_released(
    uow_factory: UnitOfWorkFactory,
    sandbox_id: UUID,
    *,
    repository=None,
    idle_before: datetime | None = None,
) -> None:
    """Write down that a sandbox in the switched-off VM is not running.

    It is not: the VM is off. Left as it was, its row stays "in use" -- so the
    idle sweep picked it up every tick, asked the bridge, and filled its batch
    with sandboxes it could never release while the Mac's own went unswept.
    The disk is untouched; the next ensure with the VM on adopts it.

    The repository is imported here so the predicates above, which the agent
    module's tool assembly asks, stay free of the persistence layer.

    ``idle_before``: the sweep's cutoff. Given, the row is released only if it
    is still idle by it -- a sandbox renewed since the sweep looked is left
    alone rather than written down as released under live use.
    """
    from app.modules.workspace.domain.sandbox import SandboxDesiredState
    from app.modules.workspace.infrastructure.sandbox_repository import (
        SandboxRepository,
    )

    async with uow_factory() as uow:
        rows = (repository or SandboxRepository)(uow)
        if idle_before is not None:
            if not await rows.release_if_still_idle(
                sandbox_id, idle_before=idle_before
            ):
                return
        else:
            await rows.set_desired_state(sandbox_id, SandboxDesiredState.RELEASED)
        instance = await rows.current_instance(sandbox_id)
        if instance is not None:
            await rows.mark_instance_released(instance.id)
        await uow.commit()


__all__ = [
    "in_absent_linux_sandbox",
    "linux_sandbox_off",
    "record_released",
    "refuse_without_linux_sandbox",
]
