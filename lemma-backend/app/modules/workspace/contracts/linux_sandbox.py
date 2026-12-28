"""Lemma Desktop with its Linux sandbox off, as the agent module sees it.

See ``services/linux_sandbox``: with the VM off, a run has no Lemma machine
unless its commands execute on the Mac, and a browser that is not the Mac's
does not exist. The agent module asks this to withhold the tools that would
reach for the VM and to say so in words.
"""

from __future__ import annotations

from app.modules.workspace.domain.linux_sandbox import (
    LINUX_SANDBOX_OFF,
    NO_BROWSER_WITHOUT_LINUX_SANDBOX,
    LinuxSandboxOff,
)
from app.modules.workspace.services.host_browser.placement import (
    browser_in_linux_sandbox,
)
from app.modules.workspace.services.linux_sandbox import (
    in_absent_linux_sandbox,
    linux_sandbox_off,
)

__all__ = [
    "LINUX_SANDBOX_OFF",
    "NO_BROWSER_WITHOUT_LINUX_SANDBOX",
    "LinuxSandboxOff",
    "browser_in_linux_sandbox",
    "in_absent_linux_sandbox",
    "linux_sandbox_off",
]
