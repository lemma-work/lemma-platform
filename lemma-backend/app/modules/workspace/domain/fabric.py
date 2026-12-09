"""Which fabric a sandbox runs on, read from its id.

The one answer `HostRoutingProvider` routes by and the VM-off predicate
(`services/linux_sandbox`) refuses by, so the two can never disagree about
whether a sandbox is in the Desktop VM. A fabric that adds a tagged id adds
its member here and nowhere else.

Every sandbox the platform mints for the deployment's own fabric is a v4 or v7
id; a tagged UUIDv8 names one on this Mac (`domain/host_execution`).
"""

from __future__ import annotations

from enum import StrEnum
from uuid import UUID

from app.modules.workspace.domain.host_execution import is_host_sandbox_id


class SandboxFabric(StrEnum):
    #: The deployment's own provider -- on Desktop, the Linux VM.
    DEFAULT = "default"
    #: A conversation's folder on the user's Mac, through its Agent Host.
    MAC_WORKSPACE = "mac_workspace"


def fabric_of(sandbox_id: UUID) -> SandboxFabric:
    if is_host_sandbox_id(sandbox_id):
        return SandboxFabric.MAC_WORKSPACE
    return SandboxFabric.DEFAULT


def on_this_mac(sandbox_id: UUID) -> bool:
    """Whether ``sandbox_id`` runs on the Mac, never in the VM."""
    return fabric_of(sandbox_id) is not SandboxFabric.DEFAULT


__all__ = ["SandboxFabric", "fabric_of", "on_this_mac"]
