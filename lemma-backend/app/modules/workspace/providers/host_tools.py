"""The workspace toolchain a Desktop host pack ships for commands on the Mac.

The VM sandbox's image carries Python with pandas, matplotlib and the rest,
and Node with `lit`, `pnpm` and friends. A host-execution command runs on the
user's Mac, where none of that can be assumed, so the host pack ships the same
toolchain inside the CLI root (`WORKSPACE_HOST_CLI_ROOT`): the Mac already
makes that folder readable to commands, and puts its `tools/bin` on their
PATH after Lemma's own `lemma` (docs/architecture/desktop-host-execution.md
§6). The backend and the pack are one release on one Mac, so the paths named
here are the ones the Agent Host finds.
"""

from __future__ import annotations

from pathlib import Path

from app.modules.workspace.config import workspace_settings

#: The toolchain's folder inside the CLI root.
HOST_TOOLS_DIRECTORY = "tools"
#: The Python session worker inside it: a copy of
#: `sandbox_runtime/workspace/python_worker.py`, which is stdlib-only.
HOST_PYTHON_WORKER = "python_worker.py"


def host_tools_root() -> Path | None:
    """The host pack's workspace toolchain, when this backend ships one."""
    root = workspace_settings.host_cli_root
    if not root:
        return None
    tools = Path(root) / HOST_TOOLS_DIRECTORY
    return tools if (tools / "bin").is_dir() else None


def host_python_interpreter() -> tuple[str, ...] | None:
    """The command a persistent Python session runs on the Mac, if any.

    The pack's own CPython with the workspace libraries on its path
    (`tools/bin/python3`), running the same worker the VM sandbox's session
    manager starts.
    """
    tools = host_tools_root()
    if tools is None:
        return None
    python = tools / "bin" / "python3"
    worker = tools / HOST_PYTHON_WORKER
    if not python.is_file() or not worker.is_file():
        return None
    return (str(python), str(worker))


__all__ = [
    "HOST_PYTHON_WORKER",
    "HOST_TOOLS_DIRECTORY",
    "host_python_interpreter",
    "host_tools_root",
]
