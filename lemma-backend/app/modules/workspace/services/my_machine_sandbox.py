"""Which sandbox answers for My machine: its own, or this Mac's.

My machine has one id -- its owner's -- whichever implementation answers for
it (``services/my_machine``). While it is this Mac, the sandbox that does is
``my_mac_sandbox_id(owner)``: a host sandbox whose root is the Mac's whole
``~/lemma``, every conversation's folder under it. Routes, tools and the SDK
keep naming the machine; the sandbox service asks here which sandbox that
means (``SandboxService.ensure``), and from then on everything -- the handle,
the instance name, the provider route -- carries the implementing sandbox's
id. So ``fabric_of`` stays the one place a sandbox's fabric is decided, read
from the id as ever, and the VM's disk, which keeps My machine's own id, is
never what a request on the Mac reaches.

Nothing is asked while the VM is on, nor for a sandbox already on the Mac:
only an id the VM-off check would refuse is looked up, once per ensure, in
the row the ensure reads anyway.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from app.core.infrastructure.db.uow_factory import UnitOfWorkFactory
from app.modules.workspace.domain.fabric import on_this_mac
from app.modules.workspace.domain.host_execution import (
    MY_MAC_SLUG,
    my_mac_sandbox_id,
)
from app.modules.workspace.domain.sandbox import (
    DEFAULT_SLUG,
    Sandbox,
    SandboxKind,
    SandboxOwnerKind,
)
from app.modules.workspace.services.linux_sandbox import refuse_without_linux_sandbox
from app.modules.workspace.services.my_machine import my_machine_is_this_mac

#: How long finding the Mac's root may take: one op on the Mac's loopback.
_ROOT_SECONDS = 30.0


def is_my_machine_row(sandbox: Sandbox) -> bool:
    """A person's default machine: their own workspace, pinned to their id."""
    return (
        sandbox.kind is SandboxKind.WORKSPACE
        and sandbox.owner_kind is SandboxOwnerKind.USER
        and sandbox.id == sandbox.owner_id
        and sandbox.slug == DEFAULT_SLUG
    )


async def implementing_sandbox(
    sandbox_id: UUID, uow_factory: UnitOfWorkFactory, *, repository=None
) -> UUID:
    """The sandbox that answers for ``sandbox_id`` now: My machine's own on
    this Mac when ``sandbox_id`` is My machine and it is this Mac, else
    ``sandbox_id`` itself. Makes the Mac's row on first use."""
    if not my_machine_is_this_mac() or on_this_mac(sandbox_id):
        return sandbox_id
    from app.modules.workspace.infrastructure.sandbox_repository import (
        SandboxRepository,
    )

    async with uow_factory() as uow:
        rows = (repository or SandboxRepository)(uow)
        sandbox = await rows.get(sandbox_id)
        if sandbox is None or not is_my_machine_row(sandbox):
            return sandbox_id
        mac = await rows.ensure_row(
            sandbox_id=my_mac_sandbox_id(sandbox.owner_id),
            kind=SandboxKind.WORKSPACE,
            owner_kind=SandboxOwnerKind.USER,
            owner_id=sandbox.owner_id,
            slug=MY_MAC_SLUG,
        )
        await uow.commit()
    return mac.id


async def to_ensure(
    sandbox_id: UUID, uow_factory: UnitOfWorkFactory, *, repository=None
) -> UUID:
    """``implementing_sandbox``, refused if that one is in the absent VM."""
    implementing = await implementing_sandbox(
        sandbox_id, uow_factory, repository=repository
    )
    refuse_without_linux_sandbox(implementing)
    return implementing


def answering(sandbox_id: UUID) -> tuple[UUID, UUID]:
    """Every sandbox that may answer for ``sandbox_id``: itself, and My
    machine's own on this Mac if it is My machine. For forgetting a handle,
    which must not wait on a lookup."""
    return sandbox_id, my_mac_sandbox_id(sandbox_id)


async def this_mac_root(user_id: UUID, *, client=None) -> str:
    """The folder My machine is rooted at on this Mac, as the Mac spells it.

    The Mac decides it (the Agent Host's root base, usually ``~/lemma``) and
    resolves a relative path against it, so asking for ``.`` is asking where
    it is. One op on the Mac's loopback; opens the sandbox if it is not open.
    Asked of My machine's id, so the ensure makes the Mac's row if need be.
    """
    if client is None:
        from app.modules.workspace.services.sandbox_composition import (
            build_local_client,
        )

        client = build_local_client()
    stat = await client.stat_file(
        user_id,
        ".",
        deadline_at=datetime.now(timezone.utc) + timedelta(seconds=_ROOT_SECONDS),
    )
    return str(stat.path).rstrip("/") or "/"


__all__ = [
    "answering",
    "implementing_sandbox",
    "is_my_machine_row",
    "to_ensure",
    "this_mac_root",
]
