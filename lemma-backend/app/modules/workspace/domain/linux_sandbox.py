"""What a sandbox request is told on a Lemma Desktop whose Linux sandbox is off.

On a Mac, Desktop runs PostgreSQL and Valkey natively and boots its VM -- the
"Linux sandbox" -- only when the person turns it on. With it off, every
sandbox the `lemma_local` fabric would hold has nowhere to run: the person's
own machine, pod machines, and function sandboxes in the VM. Commands still
run, on the Mac, through host execution.

A refusal of its own type, under `SandboxRejected`, because every caller
already treats that family as "definitive, say it, do not retry" -- and one
that lands on an unrelated row (a file too large, a machine unreachable)
tells the person the wrong thing. Its own type also lets health reporting
tell a switched-off VM from a broken one.
"""

from __future__ import annotations

import sys

from sandbox_runtime.errors import SandboxRejected

#: What this computer's section of Settings is called in the app.
_THIS_COMPUTER = "This PC" if sys.platform == "win32" else "This Mac"
_THIS_COMPUTER_INLINE = "this PC" if sys.platform == "win32" else "this Mac"

#: What a sandbox request answers on a Desktop running with no VM.
LINUX_SANDBOX_OFF = (
    f"This needs the Linux sandbox, which is off on {_THIS_COMPUTER_INLINE}. "
    f"Turn it on in Settings › {_THIS_COMPUTER} › Linux sandbox and restart Lemma."
)

#: What a browser request answers when the browser would be the Mac's and the
#: Mac's is not there, with no VM browser to fall back on.
NO_BROWSER_WITHOUT_LINUX_SANDBOX = (
    f"There is no browser to use: the browser runs on {_THIS_COMPUTER_INLINE} "
    "through its Agent Host, which is not connected with commands on, and the "
    'Linux sandbox is off. Turn on "Run commands on this Mac" in Settings › '
    f"{_THIS_COMPUTER} › Coding agents, or turn on the Linux sandbox in "
    f"Settings › {_THIS_COMPUTER} › Linux sandbox."
)


class LinuxSandboxOff(SandboxRejected):
    """The request needs the Desktop VM, and the person has it turned off."""

    def __init__(self, message: str = LINUX_SANDBOX_OFF) -> None:
        super().__init__(message)


__all__ = ["LINUX_SANDBOX_OFF", "NO_BROWSER_WITHOUT_LINUX_SANDBOX", "LinuxSandboxOff"]
