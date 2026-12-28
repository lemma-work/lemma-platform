"""My machine: one machine, two implementations.

On Desktop with the Linux sandbox off, My machine *is* this Mac: commands run
in the conversation's folder through the Agent Host, and its browser is the
Mac's Chrome. Everywhere else it is the Linux sandbox (the Desktop VM, a
container, E2B). A person sees and addresses one machine either way -- `me`,
"My machine" -- and only its implementation differs.

This is the one place that says which. Anything that shows My machine or acts
on it asks here rather than asking whether the VM is off, so the machine list,
the Computer pane and the agent's tools cannot disagree about it.

A conversation's folder on the Mac is a ``host-<conversation>`` sandbox row
(``domain/host_execution``): how this implementation keeps one folder per
conversation, as the VM keeps a run directory per conversation. It is part of
My machine, never a machine of its own, and is not listed as one.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from uuid import UUID

from app.modules.workspace.domain.machine import (
    Machine,
    MachineFabric,
    MachineKind,
    MachineStatus,
)

#: What My machine is called while it is this Mac.
THIS_MAC_DISPLAY_NAME = "This Mac"

#: Why My machine cannot be reached while it is this Mac and the Agent Host is
#: not connected: the one thing that makes the Mac unreachable from here.
THIS_MAC_NOT_CONNECTED = (
    "This Mac is not connected to Lemma right now. Lemma Desktop's Agent Host "
    "has to be running and signed in; it reconnects on its own, usually within "
    "a few seconds of Lemma starting."
)


def my_machine_is_this_mac() -> bool:
    """Whether a person's own machine is this Mac rather than a Linux sandbox."""
    from app.modules.workspace.services.linux_sandbox import linux_sandbox_off

    return linux_sandbox_off()


@dataclass(frozen=True, slots=True)
class ThisMac:
    """What can be said of this Mac for one person, without asking the Mac."""

    connected: bool
    has_browser: bool


async def _connected_host(user_id: UUID) -> UUID | None:
    from app.modules.agent.contracts.host_execution import host_execution_host_id

    return await host_execution_host_id(user_id)


async def _has_browser(user_id: UUID) -> bool:
    from app.modules.workspace.services.host_browser.placement import (
        host_browser_for,
    )

    return await host_browser_for(user_id) is not None


async def this_mac_for(
    user_id: UUID,
    *,
    connected_host: Callable[[UUID], Awaitable[UUID | None]] = _connected_host,
    has_browser: Callable[[UUID], Awaitable[bool]] = _has_browser,
) -> ThisMac:
    """Read from the Agent Host's last heartbeat, never by calling it: a
    listing must not wait on a Mac that is asleep."""
    if await connected_host(user_id) is None:
        return ThisMac(connected=False, has_browser=False)
    return ThisMac(connected=True, has_browser=await has_browser(user_id))


def as_this_mac(machine: Machine, mac: ThisMac) -> Machine:
    """My machine as it is while it is this Mac. Its size is not the Mac's to
    report (that is the VM's setting, kept for when the VM is turned on) and
    is left as it is; the fabric says which implementation answers."""
    return replace(
        machine,
        display_name=THIS_MAC_DISPLAY_NAME,
        fabric=MachineFabric.AGENT_HOST,
        status=MachineStatus.RUNNING if mac.connected else MachineStatus.OFFLINE,
        capabilities=replace(
            machine.capabilities, browser=mac.has_browser, docker=False
        ),
    )


def is_my_machine_on_this_mac(machine: Machine) -> bool:
    return my_machine_is_this_mac() and machine.kind is MachineKind.DEFAULT


#: What a cleanup scope that only means something in the Linux sandbox -- its
#: run directories, caches, Docker, the VM browser's session -- answers on
#: this Mac. Lemma does not delete what is on a person's own computer.
NOT_ON_THIS_MAC = "nothing to do on this Mac"


def refuse_on_this_mac(machine: Machine, doing: str) -> None:
    """Refuse what would restart or wipe the person's own computer.

    Never passed on to the VM either: My machine's disk there is kept for
    when the Linux sandbox is turned back on, and is not what was asked."""
    if not is_my_machine_on_this_mac(machine):
        return
    from app.modules.workspace.domain.machine_errors import MachineConflict

    raise MachineConflict(
        f"My machine is this Mac right now, and Lemma does not {doing} your own "
        "computer. To stop what is running on it, use Clean up › Processes.",
        code="MACHINE_IS_THIS_MAC",
    )


async def present(
    machine: Machine,
    *,
    this_mac: Callable[[UUID], Awaitable[ThisMac]] | None = None,
) -> Machine:
    """A machine as a person should see it: My machine as this Mac when it is."""
    if not is_my_machine_on_this_mac(machine):
        return machine
    return as_this_mac(machine, await (this_mac or this_mac_for)(machine.owner_id))


__all__ = [
    "NOT_ON_THIS_MAC",
    "THIS_MAC_DISPLAY_NAME",
    "THIS_MAC_NOT_CONNECTED",
    "ThisMac",
    "as_this_mac",
    "is_my_machine_on_this_mac",
    "my_machine_is_this_mac",
    "present",
    "refuse_on_this_mac",
    "this_mac_for",
]
