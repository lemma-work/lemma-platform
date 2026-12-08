"""The workspace toolchain a macOS host pack ships for host-execution commands.

Building it installs the image's locked Python and Node sets, which is not a
thing to do on every PR; the host-pack job builds one and `check_host_pack.py`
runs it. What is decided without building is here: which commands the
toolchain offers, and that each launcher finds the pack by its own path.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from scripts.build_local_host_pack import (
    host_node_commands,
    write_host_tool_launchers,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
NODE_TEMPLATE = REPO_ROOT / "lemma-backend/sandbox-images/templates/workspace-node"


def _fake_node_tools(tools: Path) -> None:
    """`tools/node/node_modules` holding the image's packages, as built."""
    manifest = json.loads((NODE_TEMPLATE / "package.json").read_text())
    declared = {
        "@llamaindex/liteparse": {"lit": "dist/cli.js"},
        "pnpm": {"pnpm": "bin/pnpm.cjs", "pnpx": "bin/pnpx.cjs"},
        "agent-browser": {"agent-browser": "bin/agent-browser.js"},
    }
    for package in manifest["dependencies"]:
        root = tools / "node" / "node_modules" / package
        root.mkdir(parents=True)
        (root / "package.json").write_text(
            json.dumps({"name": package, "bin": declared.get(package)})
        )


def test_the_toolchain_offers_the_images_commands_but_not_the_browser(
    tmp_path: Path,
) -> None:
    """`lit` and `pnpm` from the image's own package list; `agent-browser` is
    the host browser's, a separate piece, and not a toolchain command."""
    tools = tmp_path / "tools"
    _fake_node_tools(tools)
    commands = host_node_commands(tools)
    assert {"lit", "pnpm", "pnpx"} <= set(commands)
    assert "agent-browser" not in commands
    assert commands["lit"] == Path(
        "node/node_modules/@llamaindex/liteparse/dist/cli.js"
    )


def test_the_launchers_find_the_pack_by_their_own_path(tmp_path: Path) -> None:
    """Each launcher runs the pack's own interpreter, located from `$0`: the
    pack's parent folders are denied to host commands, so a launcher may not
    change directory through them. `pip` goes through the same interpreter,
    and the owner's own `node` comes before the pack's."""
    tools = tmp_path / "tools"
    _fake_node_tools(tools)
    write_host_tool_launchers(tools)

    for name in ("python3", "python", "pip", "pip3", "lit", "pnpm"):
        text = (tools / "bin" / name).read_text()
        assert (tools / "bin" / name).stat().st_mode & 0o111, name
        assert text.startswith("#!/bin/sh\n")
        assert "\ncd " not in text and " cd " not in text
    python = (tools / "bin" / "python3").read_text()
    assert '"$root/python/bin/python3" "$@"' in python
    assert 'PYTHONPATH="$tools/python:$root/cli' in python
    assert '-m pip "$@"' in (tools / "bin" / "pip").read_text()
    assert not (tools / "bin" / "node").exists()
    assert '"$tools/node/bin/node" "$@"' in (tools / "fallback-bin" / "node").read_text()


def test_the_launchers_run(tmp_path: Path) -> None:
    """Executed by name off PATH, against stand-ins for the pack's
    interpreter and Node that print what they were given."""
    root = tmp_path / "backend"
    tools = root / "tools"
    _fake_node_tools(tools)
    write_host_tool_launchers(tools)
    for stand_in in (root / "python/bin/python3", tools / "node/bin/node"):
        stand_in.parent.mkdir(parents=True, exist_ok=True)
        stand_in.write_text(
            '#!/bin/sh\necho "$0 $* ${PYTHONPATH:-} ${NODE_PATH:-}"\n'
        )
        stand_in.chmod(0o755)
    env = {"PATH": f"{tools / 'bin'}:{os.environ['PATH']}"}

    python = subprocess.run(
        ["python3", "-c", "x"], env=env, capture_output=True, text=True, check=True
    ).stdout
    assert python.startswith(
        f"{root}/python/bin/python3 -c x {tools}/python:{root}/cli"
    )
    lit = subprocess.run(
        ["lit", "--version"], env=env, capture_output=True, text=True, check=True
    ).stdout
    assert lit.startswith(
        f"{tools}/node/bin/node "
        f"{tools}/node/node_modules/@llamaindex/liteparse/dist/cli.js --version"
    )
    assert f"{tools}/node/node_modules" in lit


def test_pip_installs_into_the_agent_hosts_user_base_only(tmp_path: Path) -> None:
    """The pack's Python is externally managed: `pip install` would refuse,
    even with `--user`. Under the Agent Host, which names a user base in its
    cache, the pip launcher installs there; without one it changes nothing."""
    root = tmp_path / "backend"
    tools = root / "tools"
    _fake_node_tools(tools)
    write_host_tool_launchers(tools)
    stand_in = root / "python/bin/python3"
    stand_in.parent.mkdir(parents=True, exist_ok=True)
    stand_in.write_text(
        '#!/bin/sh\necho "$* user=${PIP_USER:-} break=${PIP_BREAK_SYSTEM_PACKAGES:-}"\n'
    )
    stand_in.chmod(0o755)
    path = f"{tools / 'bin'}:{os.environ['PATH']}"

    def pip(env: dict[str, str]) -> str:
        return subprocess.run(
            ["pip", "install", "x"],
            env={"PATH": path, **env},
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    cache = str(tmp_path / "cache" / "python-user")
    assert pip({"PYTHONUSERBASE": cache}) == "-m pip install x user=1 break=1"
    assert pip({}) == "-m pip install x user= break="
    python = subprocess.run(
        ["python3", "-c", "x"],
        env={"PATH": path, "PYTHONUSERBASE": cache},
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert python == "-c x user= break=", "only pip is changed"
