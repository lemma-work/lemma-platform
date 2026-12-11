#!/usr/bin/env python3
"""Prove a built host pack is one the desktop app can actually start.

The pack is ~700 MB of relocated interpreter and standalone server that nothing
in CI had ever produced, let alone run. Every check that did exist was about
files being present, and presence is the one thing that is never the problem: a
relocatable CPython whose baked `sys.prefix` points at the build machine unpacks
perfectly, reports the right version, and fails the instant it is asked to
import anything -- on a user's machine, four minutes into a first run, behind a
progress bar.

So this executes what the pack ships rather than looking at it.

    python3 scripts/check_host_pack.py <pack-root>

Paths come from `desktop/contracts/host-pack-layout.json`, the same file
`native_host_pack.rs` and `build_local_host_pack.py` are pinned against, so this
cannot drift into checking a layout nobody produces.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CONTRACT = json.loads(
    (REPO_ROOT / "desktop" / "contracts" / "host-pack-layout.json").read_text()
)


def resolve(pack: Path, what: str) -> Path:
    """The first candidate that exists, or a failure naming all of them."""
    entry = next(item for item in CONTRACT["required"] if item["what"] == what)
    for candidate in entry["candidates"]:
        path = pack / candidate
        if path.is_file():
            return path
    raise SystemExit(
        f"{what} is missing from the pack. Looked for: "
        + ", ".join(entry["candidates"])
    )


def check_output(*command: str | Path, cwd: Path | None = None) -> str:
    try:
        return subprocess.run(
            [str(part) for part in command],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=180,
            check=True,
        ).stdout.strip()
    except subprocess.CalledProcessError as error:
        raise SystemExit(
            f"{command[0]} failed with status {error.returncode}\n"
            f"  command: {' '.join(str(part) for part in command)}\n"
            f"  stdout: {error.stdout.strip()}\n"
            f"  stderr: {error.stderr.strip()}"
        ) from error
    except subprocess.TimeoutExpired as error:
        raise SystemExit(f"{command[0]} did not answer within 180s") from error


def check_python(pack: Path) -> None:
    python = resolve(pack, "backend Python")

    # `sys.prefix` is the whole point. A relocatable build that did not get
    # relocated reports the build machine's path here, and every import after
    # it resolves against a directory that does not exist on this computer.
    prefix = Path(check_output(python, "-c", "import sys; print(sys.prefix)")).resolve()
    # `resolve()` on both sides, because Windows hands back a path that may
    # differ in case or arrive as an 8.3 short name, and a string-ish comparison
    # would then call a correctly relocated interpreter broken.
    if not prefix.is_relative_to(pack.resolve()):
        raise SystemExit(
            f"the packed Python thinks it lives at {prefix}, which is outside "
            f"the pack at {pack}. It was not relocated, so nothing it imports "
            f"will resolve on a machine that is not the build machine."
        )

    # The standard library, then the app. Both, because a pack can carry a
    # working interpreter and no dependencies, or dependencies and a broken
    # ssl module -- and the second is the one that fails at the first HTTPS
    # call rather than at startup.
    check_output(python, "-c", "import ssl, sqlite3, zlib, lzma, ctypes")
    version = check_output(
        python, "-c", "import sys; print('.'.join(map(str, sys.version_info[:2])))"
    )
    if version != "3.14":
        raise SystemExit(f"the packed Python is {version}; the backend needs 3.14")
    print(f"  python   {version} at {python.relative_to(pack)}, prefix inside the pack")


def check_node(pack: Path) -> None:
    node = resolve(pack, "frontend Node.js")
    launcher = resolve(pack, "frontend launcher")
    server = resolve(pack, "frontend server")

    version = check_output(node, "--version")
    if not version.startswith("v2"):
        raise SystemExit(f"the packed Node is {version}, which no Next build targets")

    # Parsing is not running, but it is the half that catches a truncated copy
    # or a standalone build emitted for a different Node major -- and running
    # the real server would need a database behind it.
    check_output(node, "--check", server)
    check_output(node, "--check", launcher)

    # The launcher is the one piece here that can be run to completion, because
    # its first act is to refuse. Worth doing: it is what locald spawns, so a
    # launcher that cannot start under the *packed* Node -- a syntax level the
    # copied binary does not support, a missing ESM flag -- is a frontend that
    # never serves, and "it parses" would not have caught it.
    refusal = subprocess.run(
        [str(node), str(launcher)], capture_output=True, text=True, timeout=60
    )
    if refusal.returncode == 0:
        raise SystemExit(
            "the frontend launcher started with no server path. It is spawned "
            "with one; starting without one means it would silently serve "
            "nothing rather than say so."
        )
    if "frontend server path" not in refusal.stderr:
        raise SystemExit(
            f"the frontend launcher failed for some reason other than its "
            f"missing argument, which means it did not get as far as checking:\n"
            f"{refusal.stderr.strip()}"
        )
    print(f"  node     {version} at {node.relative_to(pack)}, server parses, launcher runs")


def derived_for(platform: str) -> list[dict[str, object]]:
    """The derived paths a pack built on ``platform`` carries.

    A Windows pack has no function runtime and no `uv` (`absent_on`): the
    producer skips both there, so requiring them would refuse every pack.
    """
    return [
        entry
        for entry in CONTRACT["derived"]
        if platform not in entry.get("absent_on", ())
    ]


def check_derived(pack: Path, platform: str = sys.platform) -> None:
    """Present, and not empty where emptiness means broken.

    An existence check passes on a zero-byte `lemma-client.js`, an empty
    `migrations/` and a truncated `alembic.ini` -- each of which produces an
    install that gets further before it fails, which is worse than one that
    fails here.
    """
    problems = []
    derived = derived_for(platform)
    for entry in derived:
        path = pack / entry["path"]
        if not path.exists():
            problems.append(f"{entry['what']} is missing ({entry['path']})")
            continue
        if not entry.get("must_not_be_empty"):
            continue
        empty = (
            not any(path.iterdir()) if path.is_dir() else path.stat().st_size == 0
        )
        if empty:
            problems.append(f"{entry['what']} is empty ({entry['path']})")
    if problems:
        raise SystemExit("the pack is not usable: " + "; ".join(problems))
    print(f"  assets   {len(derived)} derived paths present and non-empty")


def check_lemma_cli(pack: Path) -> None:
    """The `lemma` host commands run answers, from the packed interpreter.

    Run rather than looked at, like the rest: the launcher finds the packed
    Python by its own path and the CLI's packages in `backend/cli`, and either
    being wrong is a `lemma` that fails in every host command.
    """
    launcher = pack / "backend" / "bin" / "lemma"
    if sys.platform == "win32":
        # A shell script: host execution, its only caller, is macOS only.
        return
    version = check_output(launcher, "--version")
    if not version.startswith("lemma "):
        raise SystemExit(f"the packed lemma CLI answered {version!r} to --version")
    print(f"  cli      {version.splitlines()[0]} at {launcher.relative_to(pack)}")


def check_host_tools(pack: Path) -> None:
    """The workspace toolchain host commands find on PATH, run.

    macOS only, where host execution is and where the builder installs it:
    `python3` imports the libraries the agent's prompt names, and `lit` and
    `pnpm` start on the packed Node.
    """
    if sys.platform != "darwin":
        return
    tools = pack / "backend" / "tools"
    python = check_output(
        tools / "bin" / "python3",
        "-c",
        "import matplotlib, numpy, openpyxl, pandas, PIL, lemma_sdk; print(pandas.__version__)",
    )
    print(f"  tools    python3 with pandas {python}")
    for command in ("lit", "pnpm"):
        version = check_output(tools / "bin" / command, "--version")
        print(f"  tools    {command} {version.splitlines()[0]}")
    worker = tools / "python_worker.py"
    if not worker.is_file():
        raise SystemExit(f"the Python session worker is missing: {worker}")


def check_native_infra(pack: Path) -> None:
    """PostgreSQL and Valkey execute from the pack, on macOS.

    locald runs them from `infra/` before migrations; a pack without them, or
    with a library path that still names the build machine, fails at the first
    start, before anything is on screen to explain it.
    """
    if sys.platform != "darwin":
        return
    infra = pack / "infra"
    for program, flag in (
        (infra / "postgres" / "bin" / "postgres", "--version"),
        (infra / "postgres" / "bin" / "initdb", "--version"),
        (infra / "valkey" / "bin" / "valkey-server", "--version"),
    ):
        answer = check_output(program, flag)
        print(f"  infra    {answer.splitlines()[0]} at {program.relative_to(pack)}")


def check_function_runtime(pack: Path) -> None:
    """The pods' function runtime starts from the pack the way the backend
    starts it: the packed interpreter, `-S`, and the runtime's own tree.

    Imports what a worker imports -- the SDK and the runtime's server -- and
    proves the backend's packages are not visible, which is the point of `-S`.
    """
    if sys.platform == "win32":
        return
    runtime = pack / "backend" / "function-runtime"
    python = resolve(pack, "backend Python")
    probe = (
        "import importlib.util, sys; "
        "import lemma_sdk, uvicorn, starlette, httpx; "
        "from sandbox_runtime.function import server, worker; "
        "assert importlib.util.find_spec('sqlalchemy') is None, "
        "'the backend packages are visible to functions'; "
        "print('function runtime: import ok')"
    )
    environment = {
        "PATH": "/usr/bin:/bin",
        "PYTHONPATH": f"{runtime / 'app'}:{runtime / 'site-packages'}",
        "PYTHONNOUSERSITE": "1",
    }
    output = subprocess.run(
        [str(python), "-S", "-c", probe],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    if output.returncode != 0:
        raise SystemExit(f"the packed function runtime failed: {output.stderr}")
    print(f"  {output.stdout.strip()}")
    uv = pack / "backend" / "bin" / "uv"
    version = check_output(uv, "--version")
    print(f"  uv       {version.splitlines()[0]} at {uv.relative_to(pack)}")


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit(f"usage: {Path(sys.argv[0]).name} <pack-root>")
    pack = Path(sys.argv[1]).resolve()
    if not pack.is_dir():
        raise SystemExit(f"not a host pack directory: {pack}")

    print(f"Checking host pack at {pack}")
    check_python(pack)
    check_node(pack)
    check_derived(pack)
    check_lemma_cli(pack)
    check_host_tools(pack)
    check_native_infra(pack)
    check_function_runtime(pack)
    print("Host pack is startable.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
