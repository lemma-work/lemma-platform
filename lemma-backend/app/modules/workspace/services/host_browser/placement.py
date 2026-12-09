"""Where a person's browser is: on their Mac, or in the Linux sandbox VM.

**The one seam.** Every path that reaches "the browser" -- the live view, the
sign-in checks, the browser tool, `web_fetch` rendering -- asks this, and
nothing else decides. On Desktop the default is the Mac: the Agent Host runs
headless Chrome there and reports it (`HostBrowserCapability`). The opt-in
Linux sandbox turns `browser_in_linux_sandbox` on, which puts every one of
those paths back on the VM browser at once.

The host asked is the one a new run of this person's would execute on
(`host_browser_for`), so the browser they watch is the one their agent's
commands drive.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from app.modules.workspace.config import workspace_settings


@dataclass(frozen=True)
class HostBrowser:
    """The agent's browser on one Mac."""

    host_id: UUID
    #: The Agent Host's loopback gate in front of Chrome's debugging port.
    cdp_port: int
    #: Chrome's profile folder, if the host said; the sign-in marks are kept
    #: beside it.
    profile: Path | None
    installed: bool

    @property
    def marks_file(self) -> Path | None:
        return self.profile.parent / "signed-in.json" if self.profile else None


def browser_in_linux_sandbox() -> bool:
    """Whether the browser stays in the Linux sandbox VM on this install."""
    return bool(workspace_settings.browser_in_linux_sandbox)


def _local_host_ids() -> frozenset[UUID]:
    from app.modules.workspace.services.host_loopback_policy import (
        local_agent_host_ids,
    )

    return local_agent_host_ids(workspace_settings.desktop_agent_host_config_path)


async def _reported(user_id: UUID, *, among: frozenset[UUID]):
    from app.modules.agent.contracts.host_execution import (
        host_browser_for as reported,
    )

    return await reported(user_id, among=among)


async def host_browser_for(
    user_id: UUID,
    *,
    local_host_ids=_local_host_ids,
    reported=_reported,
    is_desktop=None,
) -> HostBrowser | None:
    """This person's browser on their Mac, or `None` for the VM's.

    Only this machine's own Agent Host counts (`local_host_ids`): its Chrome is
    the one on this backend's loopback. Asking by user alone would pick
    whichever of their Macs was seen last, and hand this Mac's loopback another
    Mac's port. Because the choice is by machine, not by heartbeat order, the
    live view and the agent's browser tool agree on it.
    """
    if is_desktop is None:
        from app.modules.identity.contracts.installation import (
            is_desktop_installation as is_desktop,
        )

    if not is_desktop() or browser_in_linux_sandbox():
        return None
    among = local_host_ids()
    if not among:
        return None
    found = await reported(user_id, among=among)
    if found is None:
        return None
    host_id, capability = found
    return HostBrowser(
        host_id=host_id,
        cdp_port=capability.cdp_port,
        profile=Path(capability.profile) if capability.profile else None,
        installed=capability.installed,
    )


__all__ = ["HostBrowser", "browser_in_linux_sandbox", "host_browser_for"]
