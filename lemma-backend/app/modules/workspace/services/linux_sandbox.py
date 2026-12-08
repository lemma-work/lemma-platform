"""Whether a sandbox would need the Desktop VM that is switched off.

The one predicate every path asks -- provisioning, the sweeps, machine routes,
health, the agent's tools -- so that "the Linux sandbox is off" means the same
thing everywhere. It is read from configuration locald writes at start
(`WORKSPACE_LOCAL_VM_ENABLED`), never from asking the bridge: the point is to
stop reaching for a guest that is not there.

Which sandboxes it covers is decided by id, the way `HostRoutingProvider`
routes them: a host sandbox (a run on the Mac) or a host function sandbox is
never in the VM, and every other `lemma_local` sandbox is.
"""

from __future__ import annotations

from uuid import UUID

from app.core.infrastructure.db.uow_factory import UnitOfWorkFactory
from app.modules.workspace.config import workspace_settings
from app.modules.workspace.domain.host_execution import is_host_sandbox_id
from app.modules.workspace.domain.host_functions import is_host_function_sandbox_id
from app.modules.workspace.domain.linux_sandbox import LinuxSandboxOff


def linux_sandbox_off() -> bool:
    """Lemma Desktop running with its VM off: no `lemma_local` sandbox can run."""
    return (
        workspace_settings.provider == "lemma_local"
        and not workspace_settings.local_vm_enabled
    )


def in_absent_linux_sandbox(sandbox_id: UUID) -> bool:
    """Whether ``sandbox_id`` lives in the VM, and the VM is off."""
    return (
        linux_sandbox_off()
        and not is_host_sandbox_id(sandbox_id)
        and not is_host_function_sandbox_id(sandbox_id)
    )


def refuse_without_linux_sandbox(sandbox_id: UUID) -> None:
    """Raise `LinuxSandboxOff` before anything is recorded or asked of the VM."""
    if in_absent_linux_sandbox(sandbox_id):
        raise LinuxSandboxOff()


async def record_released(uow_factory: UnitOfWorkFactory, sandbox_id: UUID) -> None:
    """Write down that a sandbox in the switched-off VM is not running.

    It is not: the VM is off. Left as it was, its row stays "in use" -- so the
    idle sweep picked it up every tick, asked the bridge, and filled its batch
    with sandboxes it could never release while the Mac's own went unswept.
    The disk is untouched; the next ensure with the VM on adopts it.

    The repository is imported here so the predicates above, which the agent
    module's tool assembly asks, stay free of the persistence layer.
    """
    from app.modules.workspace.domain.sandbox import SandboxDesiredState
    from app.modules.workspace.infrastructure.sandbox_repository import (
        SandboxRepository,
    )

    async with uow_factory() as uow:
        repository = SandboxRepository(uow)
        instance = await repository.current_instance(sandbox_id)
        if instance is not None:
            await repository.mark_instance_released(instance.id)
        await repository.set_desired_state(sandbox_id, SandboxDesiredState.RELEASED)
        await uow.commit()


__all__ = [
    "in_absent_linux_sandbox",
    "linux_sandbox_off",
    "record_released",
    "refuse_without_linux_sandbox",
]
