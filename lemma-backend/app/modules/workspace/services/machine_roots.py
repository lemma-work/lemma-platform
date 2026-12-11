"""Where a machine keeps things: the folder its routes may reach, and where
a command or a listing starts when it names none.

In the Linux sandbox those are fixed (``/home/user`` and ``~/lemma``). A
connected machine's are wherever its owner rooted it. My machine on this Mac
is rooted at the Mac's ``~/lemma`` itself -- the folder every conversation's
folder on the Mac is under -- so there the two are one folder, and the Mac
says what it is called (``my_machine_sandbox.this_mac_root``).

A path written for the sandbox's ``~/lemma`` -- a conversation's directory as
it is recorded, the same on both sides by design -- names the same folder on
the Mac, and is read there as such rather than refused as outside.
"""

from __future__ import annotations

import posixpath
from dataclasses import dataclass

from sandbox_runtime.paths import HOME_ROOT, WORKSPACE_ROOT

from app.modules.workspace.domain.machine import Machine


@dataclass(frozen=True, slots=True)
class MachineRoots:
    #: Nothing outside this is reachable through a machine route.
    home: str
    #: Where a path that names no folder, or a relative one, starts.
    workspace: str
    #: My machine's on this Mac: never asleep, and a sandbox ``~/lemma`` path
    #: names the same folder under ``home``.
    on_this_mac: bool = False

    def contains(self, path: str) -> bool:
        return path == self.home or path.startswith(f"{self.home}/")

    def absolute(self, raw: str | None) -> str:
        """``raw`` as an absolute, normalised path; not yet checked."""
        return self.resolve((raw or "").strip() or self.workspace, self.workspace)

    def resolve(self, path: str, relative_to: str) -> str:
        """``path`` taken as written -- no trimming, since a filename may end
        in a space -- with `~` and `~/` meaning the home, any other relative
        path read from ``relative_to``, and a sandbox `~/lemma` path naming
        the same folder on this Mac."""
        if path == "~" or path.startswith("~/"):
            path = self.home + path[1:]
        target = posixpath.normpath(posixpath.join(relative_to, path))
        if self.on_this_mac and (
            target == WORKSPACE_ROOT or target.startswith(f"{WORKSPACE_ROOT}/")
        ):
            target = self.workspace + target[len(WORKSPACE_ROOT) :]
        return target


SANDBOX_ROOTS = MachineRoots(home=HOME_ROOT, workspace=WORKSPACE_ROOT)


async def roots_of(machine: Machine, *, this_mac_root=None) -> MachineRoots:
    """The machine's roots. Asks the Mac only for My machine while it is
    this Mac, and only then costs a round trip."""
    from app.modules.workspace.services.my_machine import is_my_machine_on_this_mac

    if is_my_machine_on_this_mac(machine):
        if this_mac_root is None:
            from app.modules.workspace.services.my_machine_sandbox import (
                this_mac_root,
            )
        root = await this_mac_root(machine.owner_id)
        return MachineRoots(home=root, workspace=root, on_this_mac=True)
    return fixed_roots(machine)


def fixed_roots(machine: Machine) -> MachineRoots:
    """A machine's roots as its row says them: every machine's but My
    machine's while it is this Mac."""
    if machine.home == HOME_ROOT:
        return SANDBOX_ROOTS
    return MachineRoots(home=machine.home, workspace=f"{machine.home}/lemma")


def sync_path(roots: MachineRoots, machine_path: str, *, cwd: str) -> str:
    """Where a sync names, checked against the machine's own folders as the
    files route reads them: `~/lemma` on this Mac, where a run's files are,
    not the sandbox's `/home/user`."""
    from app.modules.workspace.domain.machine_errors import MachineConflict

    absolute = roots.resolve(machine_path, cwd)
    if not roots.contains(absolute):
        raise MachineConflict(
            f"Sync files inside the machine's home ({roots.home}).",
            code="MACHINE_PATH_OUTSIDE_HOME",
        )
    return absolute


__all__ = ["SANDBOX_ROOTS", "MachineRoots", "fixed_roots", "roots_of", "sync_path"]
