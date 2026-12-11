#!/usr/bin/env python3
"""Build a relocatable native backend + frontend pack for Lemma Desktop.

The result contains an Astral standalone Python installation with wheel-built
Lemma packages, an official Node distribution, the Next standalone output, and
the static assets required by locally served pod apps. Nothing resolves or
installs dependencies on the user's machine.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
# Run as `python scripts/build_local_host_pack.py` and imported by the tests as
# `scripts.build_local_host_pack`; putting this directory on the path is what
# lets both find the one archive writer the guest runtime also uses.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from runtime_artifacts import write_deterministic_zip
LOCAL_WHEEL_PROJECTS = (
    "lemma-pod-bundle",
    "lemma-backend",
)
LOCAL_WHEEL_PACKAGES = (
    "lemma-pod-bundle",
    "lemma-backend",
)


def run(*args: str | Path, cwd: Path = REPO_ROOT, env: dict[str, str] | None = None) -> None:
    command = [str(arg) for arg in args]
    print("+", " ".join(command), flush=True)
    subprocess.run(command, cwd=cwd, env=env, check=True)


def npm_executable(platform_name: str | None = None) -> str:
    platform_name = os.name if platform_name is None else platform_name
    return "npm.cmd" if platform_name == "nt" else "npm"


def one_child(directory: Path, label: str, *, preferred: str | None = None) -> Path:
    # uv also creates a version alias, lock metadata, and a .temp directory in
    # a managed Python install root. The relocatable distribution is the one
    # concrete, non-hidden directory; moving the alias would leave a dangling
    # absolute symlink after the staging root is removed.
    children = [
        path
        for path in directory.iterdir()
        if path.is_dir() and not path.is_symlink() and not path.name.startswith(".")
    ]
    preferred_children = [path for path in children if preferred and preferred in path.name]
    if len(preferred_children) == 1:
        return preferred_children[0]
    if len(children) != 1:
        raise SystemExit(f"expected exactly one {label} under {directory}, found {children}")
    return children[0]


def python_executable(python_root: Path) -> Path:
    candidates = (
        python_root / "python.exe",
        python_root / "bin/python3",
        python_root / "bin/python3.14",
        python_root / "bin/python",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise SystemExit(f"standalone Python executable not found under {python_root}")


def install_interpreter(
    destination: Path,
    version: str,
    explicit_python_root: Path | None = None,
) -> Path:
    """A standalone CPython of exactly ``version`` at ``destination``.

    Shared by the host pack, whose backend runs on it, and the CLI bundled in
    the Desktop app (``build_desktop_lemma_cli.py``), which runs only `lemma`.
    Returns the interpreter, reachable as ``bin/python3`` on POSIX because the
    `lemma` launcher starts it by that name.
    """
    destination.parent.mkdir(parents=True, exist_ok=True)
    if explicit_python_root is not None:
        source = explicit_python_root.resolve()
        executable = python_executable(source)
        detected = subprocess.check_output(
            [str(executable), "-c", "import sys; print('.'.join(map(str, sys.version_info[:3])))"],
            text=True,
        ).strip()
        if detected != version:
            raise SystemExit(
                f"explicit Python root is {detected}, expected exact {version}: {source}"
            )
        shutil.copytree(source, destination, symlinks=True)
    else:
        staging = destination.parent / ".python-install"
        bin_dir = destination.parent / ".python-bin"
        environment = os.environ.copy()
        environment["UV_PYTHON_BIN_DIR"] = str(bin_dir)
        try:
            run(
                "uv",
                "python",
                "install",
                version,
                "--install-dir",
                staging,
                env=environment,
            )
        except subprocess.CalledProcessError as error:
            # The pinned interpreter is an exact patch version, and `uv` only
            # knows the builds its own release shipped with. An older `uv` --
            # which is what a laptop has and what a CI runner never has, since
            # setup-uv installs the latest -- reports "No download found for
            # request" and this raised a traceback ending in `subprocess.run`,
            # naming nothing a person could act on.
            raise SystemExit(
                f"uv could not fetch CPython {version}.\n"
                f"  Command: {' '.join(str(part) for part in error.cmd)}\n"
                f"  This is almost always an out-of-date uv: an exact patch "
                f"version only downloads from a uv release that knows about it. "
                f"Run `uv self update`, or pass --python-root to copy an "
                f"interpreter you already have (`uv python list --all-versions` "
                f"shows them)."
            ) from error
        installed = one_child(
            staging,
            "standalone Python installation",
            preferred=f"cpython-{version}-",
        )
        installed.replace(destination)
        shutil.rmtree(staging)
        shutil.rmtree(bin_dir, ignore_errors=True)

    executable = python_executable(destination)
    if os.name != "nt" and not (destination / "bin/python3").exists():
        (destination / "bin/python3").symlink_to(executable.name)
        executable = destination / "bin/python3"
    return executable


def install_python(
    output: Path,
    version: str,
    wheels: Path,
    explicit_python_root: Path | None = None,
) -> Path:
    destination = output / "backend/python"
    executable = install_interpreter(destination, version, explicit_python_root)

    wheel_files: list[Path] = []
    for project in LOCAL_WHEEL_PROJECTS:
        run("uv", "build", "--wheel", "--out-dir", wheels, REPO_ROOT / project)
    for project in LOCAL_WHEEL_PROJECTS:
        normalized_name = Path(project).name.replace("-", "_")
        matches = sorted(wheels.glob(f"{normalized_name}-*.whl"))
        if len(matches) != 1:
            raise SystemExit(f"expected one wheel for {project}, found {matches}")
        wheel_files.append(matches[0])

    # Install the registry dependency graph exactly as tested in uv.lock. A
    # plain `uv pip install lemma-backend` re-resolves ranges and can silently
    # produce an incompatible pack even when the repository lock is healthy.
    locked_requirements = wheels / "locked-requirements.txt"
    run(
        "uv",
        "export",
        "--project",
        REPO_ROOT / "lemma-backend",
        "--frozen",
        "--no-dev",
        "--extra",
        "local",
        "--extra",
        "keychain",
        "--no-emit-project",
        *(
            argument
            for package in LOCAL_WHEEL_PACKAGES
            for argument in ("--no-emit-package", package)
        ),
        "--no-hashes",
        "--quiet",
        "--output-file",
        locked_requirements,
    )
    run(
        "uv",
        "pip",
        "install",
        "--python",
        executable,
        # This is a private copied standalone distribution, not the user's
        # system Python. uv marks managed downloads as externally managed, so
        # explicitly authorize installing the application into this pack.
        "--break-system-packages",
        # The export is already the whole locked graph. Resolving it again
        # drops `[tool.uv] override-dependencies`, which `uv pip` never reads,
        # and fastembed's `pillow<13` then refuses the pillow 13 the lock holds.
        "--no-deps",
        "--find-links",
        wheels,
        "--requirements",
        locked_requirements,
        *wheel_files,
    )
    prune_python_runtime(destination)
    compile_python_runtime(destination, executable)
    smoke_environment = os.environ.copy()
    smoke_environment.update(
        {
            "WORKSPACE_PROVIDER": "lemma_local",
            "WORKSPACE_RUNTIME_CREDENTIAL_KEY": "host-pack-smoke-runtime-key-000000",
            # Provider construction validates that the managed-runtime bridge
            # exists. The private Python executable is a harmless stand-in for
            # this build-only import smoke test; no bridge request is made.
            "WORKSPACE_LOCAL_RUNTIME_CLI": str(executable),
        }
    )
    run(
        executable,
        "-c",
        (
            "from fastmcp import FastMCP; "
            "from app.modules.workspace.providers.lemma_local import "
            "LemmaLocalSandboxProvider; "
            "import keyring, local_app, uvicorn, xberg; "
            "assert LemmaLocalSandboxProvider.name == 'lemma_local'; "
            "print('backend pack: import ok')"
        ),
        env=smoke_environment,
    )
    return executable


def prune_python_runtime(python_root: Path) -> None:
    """Remove build/test-only files while retaining package metadata and data."""

    # Bytecode is cleared here and rebuilt by `compile_python_runtime` once the
    # pruning below has finished, so nothing is compiled that is about to be
    # deleted and every `.pyc` in the pack was written with the same
    # invalidation mode. Leaving this out and keeping whatever uv or the
    # interpreter distribution happened to ship would mix modes silently.
    for cache in sorted(python_root.rglob("__pycache__"), reverse=True):
        shutil.rmtree(cache, ignore_errors=True)
    for compiled in python_root.rglob("*.py[co]"):
        compiled.unlink(missing_ok=True)

    for relative in ("include", "share/man", "share/doc"):
        shutil.rmtree(python_root / relative, ignore_errors=True)

    for standard_library in python_root.glob("lib/python*"):
        for name in ("test", "idlelib", "turtledemo", "ensurepip"):
            shutil.rmtree(standard_library / name, ignore_errors=True)
        site_packages = standard_library / "site-packages"
        for package in ("app",):
            root = site_packages / package
            if not root.is_dir():
                continue
            for tests in sorted(root.rglob("tests"), reverse=True):
                shutil.rmtree(tests, ignore_errors=True)
        prune_test_suites(site_packages)
        prune_unused_twilio_domains(site_packages)


#: Directory names a distribution ships its own test suite under.
TEST_SUITE_DIRECTORIES = frozenset({"tests", "test"})


def is_test_suite(directory: Path) -> bool:
    """Whether a `tests`/`test` directory is a test suite, not an importable API.

    Decided by what it holds: a pytest or unittest suite has `test_*.py`,
    `*_test.py` or a `conftest.py` somewhere under it. A `test` directory that
    is a module something imports -- jedi's `django-stubs/django-stubs/test`,
    typeshed's `braintree/test`, both stubs for a real package's `test`
    module -- holds none, and stays. `testing` directories (`numpy.testing`,
    `sqlalchemy.testing`, `tornado.testing`) are public APIs and never match.
    """
    for path in directory.rglob("*.py"):
        name = path.name
        if name == "conftest.py" or name.startswith("test_") or name.endswith("_test.py"):
            return True
    return False


def prune_test_suites(site_packages: Path) -> int:
    """Remove the test suites distributions install beside their code.

    `pandas/tests` alone is 37 MB, numpy's are 16 MB in each tree that holds
    numpy, and `supertokens_python` and `caio` both install a top-level
    `tests/`. Nothing imports them at run time: checked against every
    `import`/`from` in the installed trees, the only references to a `tests` or
    `test` module outside one are relative imports of a *file* of that name
    (`jinja2/tests.py`, `pydantic_ai/models/test.py`), which this never touches.

    Returns the bytes removed, so the build can say what it saved.
    """
    if not site_packages.is_dir():
        return 0
    removed = 0
    for current, directories, _files in os.walk(site_packages):
        for name in list(directories):
            if name not in TEST_SUITE_DIRECTORIES:
                continue
            candidate = Path(current) / name
            if candidate.is_symlink() or not is_test_suite(candidate):
                continue
            removed += tree_size(candidate)
            shutil.rmtree(candidate)
            directories.remove(name)
    return removed


#: `process.platform` names, and the ones a prebuilt binary's name uses for them.
NODE_PLATFORMS = {
    "darwin": "darwin",
    "linux": "linux",
    "linuxmusl": "linux",
    "win32": "win32",
    "freebsd": "freebsd",
    "openbsd": "openbsd",
    "netbsd": "netbsd",
    "sunos": "sunos",
    "android": "android",
    "aix": "aix",
}
#: `process.arch` names. `universal` is a macOS fat binary: every arch.
NODE_ARCHITECTURES = (
    "x64",
    "arm64",
    "ia32",
    "arm",
    "ppc64",
    "s390x",
    "riscv64",
    "loong64",
    "mips64el",
    "universal",
)
_NODE_TARGET = re.compile(
    r"(?:^|[-.])("
    + "|".join(sorted(NODE_PLATFORMS, key=len, reverse=True))
    + r")-("
    + "|".join(NODE_ARCHITECTURES)
    + r")(?=$|[-.])"
)
#: Suffixes a native library or executable is shipped under in `node_modules`.
_NATIVE_SUFFIXES = (".node", ".so", ".dylib", ".dll", ".exe")


def node_target(
    platform_name: str | None = None, machine: str | None = None
) -> tuple[str, str]:
    """This build's `(process.platform, process.arch)`: the pack's target."""
    platform_name = sys.platform if platform_name is None else platform_name
    machine = (platform.machine() if machine is None else machine).lower()
    os_name = "win32" if platform_name.startswith("win") else platform_name
    os_name = "linux" if os_name.startswith("linux") else os_name
    arch = {
        "x86_64": "x64",
        "amd64": "x64",
        "aarch64": "arm64",
        "arm64": "arm64",
        "i386": "ia32",
        "i686": "ia32",
        "x86": "ia32",
    }.get(machine, machine)
    return os_name, arch


def named_target(name: str) -> tuple[str, str] | None:
    """The `(platform, arch)` a package or binary's name says it is built for."""
    match = _NODE_TARGET.search(name)
    if match is None:
        return None
    return NODE_PLATFORMS[match.group(1)], match.group(2)


def binary_platform(path: Path) -> str | None:
    """The OS a native binary is for, by its magic number, or None if not one."""
    try:
        with path.open("rb") as handle:
            magic = handle.read(4)
    except OSError:
        return None
    if magic == b"\x7fELF":
        return "linux"
    if magic[:2] == b"MZ":
        return "win32"
    if magic in (
        b"\xcf\xfa\xed\xfe",
        b"\xce\xfa\xed\xfe",
        b"\xfe\xed\xfa\xcf",
        b"\xfe\xed\xfa\xce",
        b"\xca\xfe\xba\xbe",
    ):
        return "darwin"
    return None


def _foreign(target: tuple[str, str] | None, current: tuple[str, str]) -> bool:
    if target is None:
        return False
    os_name, arch = target
    if os_name != current[0]:
        return True
    return arch not in (current[1], "universal")


def prune_foreign_native_binaries(
    tree: Path, target: tuple[str, str] | None = None
) -> int:
    """Remove prebuilt native code for platforms other than the pack's own.

    npm packages ship native code three ways, and a hoisted install of a
    locked graph brings whichever of them the lockfile resolved, not just the
    one this machine loads:

    - a per-platform package (`@reflink/reflink-win32-x64-msvc`,
      `@img/sharp-linux-x64`), or a per-platform folder (`prebuilds/linux-x64`);
    - a binary named for its platform (`liteparse.linux-x64-gnu.node`, 25 MB,
      which `@llamaindex/liteparse` publishes inside its main package and the
      macOS pack shipped);
    - a library with no platform in its name at all (`libpdfium.so`, 8 MB,
      beside it), recognised by its magic number instead.

    Only inside a `node_modules` folder, and only native code: a loader probes
    for its own platform's binary, so one for another platform is never
    loaded. Returns the bytes removed.
    """
    current = node_target() if target is None else target
    removed = 0
    for current_dir, directories, files in os.walk(tree):
        here = Path(current_dir)
        inside = "node_modules" in here.relative_to(tree.parent).parts
        for name in list(directories):
            if inside and _foreign(named_target(name), current):
                removed += tree_size(here / name)
                shutil.rmtree(here / name)
                directories.remove(name)
        if not inside:
            continue
        for name in files:
            path = here / name
            if path.is_symlink():
                continue
            native = name.endswith(_NATIVE_SUFFIXES) or ".so." in name
            if not native:
                continue
            foreign = _foreign(named_target(name), current)
            found = binary_platform(path)
            if foreign or (found is not None and found != current[0]):
                removed += path.stat().st_size
                path.unlink()
    return removed


def excluded_node_packages(modules: Path, excluded: tuple[str, ...]) -> list[str]:
    """The excluded packages, and the platform binaries only they pull in.

    `agent-browser` publishes its native CLI as optional per-platform packages
    (`@agent-browser/cli-darwin-arm64`, 17 MB); removing the package and
    leaving those shipped a browser binary nothing in the pack can run. One
    that a kept package also depends on stays.
    """

    def manifest(path: Path) -> dict:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}

    pulled_in: set[str] = set()
    for package in excluded:
        pulled_in.update(manifest(modules / package / "package.json").get("optionalDependencies") or {})
    excluded_set = set(excluded) | pulled_in
    still_needed: set[str] = set()
    for path in [*modules.glob("*/package.json"), *modules.glob("@*/*/package.json")]:
        name = path.parent.relative_to(modules).as_posix()
        if name in excluded_set:
            continue
        declared = manifest(path)
        for field in ("dependencies", "optionalDependencies", "peerDependencies"):
            still_needed.update(declared.get(field) or {})
    return [*excluded, *sorted(pulled_in - still_needed)]


def installed_distributions(site_packages: Path) -> dict[str, str]:
    """`{normalized name: version}` for every `*.dist-info` in a tree."""
    found: dict[str, str] = {}
    if not site_packages.is_dir():
        return found
    for info in sorted(site_packages.glob("*.dist-info")):
        metadata = info / "METADATA"
        if not metadata.is_file():
            continue
        name = version = None
        for line in metadata.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line:
                break
            if line.startswith("Name:"):
                name = line.split(":", 1)[1].strip()
            elif line.startswith("Version:"):
                version = line.split(":", 1)[1].strip()
        if name and version:
            found[normalize_distribution(name)] = version
    return found


def normalize_distribution(name: str) -> str:
    """PEP 503's normalized form, so `PyYAML` and `pyyaml` are one name."""
    return re.sub(r"[-_.]+", "-", name).lower()


_PINNED_REQUIREMENT = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*==\s*([^\s;\\]+)")


def without_shadowed_requirements(
    requirements: str, later_on_path: list[Path]
) -> tuple[str, list[str]]:
    """A requirements file minus what a later `sys.path` entry already gives.

    `later_on_path` are the trees after the one being installed, in the order
    the interpreter searches them. A distribution is left out only when the
    first of them that has it at all has the *same* version: then the import
    resolves to byte-identical code either way. A different version there, or
    a different one in an earlier tree that would shadow a later match, keeps
    it -- the installing tree's lock decides, as before.
    """
    providers = [installed_distributions(tree) for tree in later_on_path]
    kept: list[str] = []
    skipped: list[str] = []
    for line in requirements.splitlines():
        match = _PINNED_REQUIREMENT.match(line)
        if match is None:
            kept.append(line)
            continue
        name = normalize_distribution(match.group(1))
        version = match.group(2)
        provided = next(
            (provider[name] for provider in providers if name in provider), None
        )
        if provided == version:
            skipped.append(f"{name}=={version}")
        else:
            kept.append(line)
    return "\n".join(kept) + "\n", skipped


def write_unshadowed_requirements(requirements: Path, later_on_path: list[Path]) -> None:
    text, skipped = without_shadowed_requirements(
        requirements.read_text(encoding="utf-8"), later_on_path
    )
    requirements.write_text(text, encoding="utf-8")
    if skipped:
        print(
            f"+ not installing {len(skipped)} distributions already on the path "
            f"at the same version: {', '.join(skipped)}",
            flush=True,
        )


def prune_unused_twilio_domains(site_packages: Path) -> None:
    """Drop the Twilio REST domains, which this product never calls.

    Twilio is here by accident of the dependency graph. Nothing in `app`
    imports it; `supertokens_python` does, at module level, so that its
    passwordless recipe can deliver a one-time code by SMS -- a feature Lemma
    does not enable. The package cannot simply be removed, because that
    module-level `from twilio.rest import Client` would then fail at import.

    Its `rest/` tree can. Every domain under it is imported lazily: the
    top-level names in `twilio/rest/__init__.py` are under `TYPE_CHECKING`, and
    `Client.api` runs `from twilio.rest.api import Api` only when something
    reaches for it. Nothing does.

    What this buys is the Windows path budget below. `twilio/rest/api/v2010/
    account/sip/domain/auth_types/auth_type_registrations/` is a directory tree
    describing an API nobody here calls, and a source file inside it sat nine
    characters past the limit -- which fails the build, correctly, because a
    source file Windows cannot open is a backend that cannot import a module
    sitting in its own directory listing.

    Verified rather than assumed: with all 39 domain trees removed,
    `from twilio.rest import Client` and the SuperTokens SMS delivery types
    both still import.
    """
    rest = site_packages / "twilio" / "rest"
    if not rest.is_dir():
        return
    for domain in sorted(rest.iterdir()):
        if domain.is_dir():
            shutil.rmtree(domain, ignore_errors=True)


# How long a path inside the pack may be, measured from the pack's own root.
#
# Windows stops at 260 characters, counting the terminating NUL, so 259 is
# usable. An installed pack sits under
# `%LOCALAPPDATA%\Lemma\runtime\releases\<version>-<8 hex>\`, which is 81
# characters for a 20-character user name, plus a separator. That leaves 177,
# and this is set below it so the arithmetic has somewhere to move.
#
# The failure this prevents is not a build error. Rust addresses files as
# `\\?\` and writes them happily; everything that does not -- Explorer,
# PowerShell, and the pack's own Python -- then cannot open them. Measured on a
# real Windows installation: 1,349 files past the limit, and a backend that
# could not import a module sitting right there in the directory listing.
WINDOWS_PATH_BUDGET = 170


def installed_path(pack_root: Path, path: Path) -> str:
    """Where a file in the pack lands, relative to the installed release.

    The same name `archive_pack` writes into the zip, so the budget is measured
    against what is actually on disk rather than against a guess at the prefix.
    """
    return str(Path("local-runtime") / path.relative_to(pack_root))


def enforce_windows_path_budget(pack_root: Path) -> None:
    """Drop cached bytecode that Windows would not be able to open.

    Only bytecode. A `.pyc` past the budget costs the compile of one module on
    first import, which is what `compile_python_runtime` is buying back for the
    other forty-four thousand; a *source* file past it cannot be dropped and
    cannot be read, so it fails the build rather than shipping a pack that is
    broken on one platform and fine on the other.
    """
    over_budget = [
        path
        for path in sorted(pack_root.rglob("*"))
        if path.is_file()
        and len(installed_path(pack_root, path)) > WINDOWS_PATH_BUDGET
    ]
    unshippable = [path for path in over_budget if path.suffix != ".pyc"]
    if unshippable:
        listing = "\n  ".join(
            installed_path(pack_root, path) for path in unshippable[:10]
        )
        raise SystemExit(
            f"{len(unshippable)} file(s) sit more than {WINDOWS_PATH_BUDGET} "
            f"characters below the pack root, so Windows cannot open them once "
            f"this is installed:\n  {listing}"
        )
    for path in over_budget:
        path.unlink(missing_ok=True)
    if over_budget:
        print(
            f"+ dropped {len(over_budget)} cached bytecode files past the "
            f"{WINDOWS_PATH_BUDGET}-character Windows path budget",
            flush=True,
        )
    report_windows_path_headroom(pack_root)


# How little headroom is worth saying something about.
#
# A dependency update that lands ten characters below the limit has not broken
# anything, and is one release away from doing so.
WINDOWS_PATH_HEADROOM_WARNING = 15


def report_windows_path_headroom(pack_root: Path) -> None:
    """Say how close the longest surviving path came.

    The gate above only speaks when something has already crossed the line,
    which makes every crossing a surprise -- a build that was fine yesterday
    failing today because a dependency grew a directory level. This is the
    number that would have made it visible first: a `twilio` file sat nine
    characters over, and nothing before it had ever reported how much room was
    left.

    Reported on every build, and loudly when the margin is thin, so the last
    quiet release before a failure looks different from the ones before it.
    """
    longest = max(
        (
            (len(installed_path(pack_root, path)), installed_path(pack_root, path))
            for path in pack_root.rglob("*")
            if path.is_file()
        ),
        default=(0, ""),
    )
    length, where = longest
    headroom = WINDOWS_PATH_BUDGET - length
    print(
        f"+ longest installed path is {length} characters, "
        f"{headroom} below the {WINDOWS_PATH_BUDGET}-character Windows budget",
        flush=True,
    )
    # Negatives included. `enforce_windows_path_budget` raises before this for
    # a source file over the line, so a negative here means bytecode it dropped
    # -- still worth saying, and silence would be the wrong answer to the one
    # number this function exists to report.
    if headroom < WINDOWS_PATH_HEADROOM_WARNING:
        print(
            f"::warning::only {headroom} characters of Windows path budget "
            f"remain; the next dependency to grow a directory level will fail "
            f"the build. Longest: {where}",
            flush=True,
        )


def compile_python_runtime(python_root: Path, executable: Path) -> None:
    """Precompile the pack's bytecode, so the first launch does not.

    Without this the pack ships pure source: `prune_python_runtime` above
    removes the 418 stdlib `.pyc` the standalone CPython distribution ships,
    `UV_COMPILE_BYTECODE` is not set for the install, and nothing else
    compiles the application's ~1,300 modules. The install root is writable, so
    Python caches on first use -- which means the entire parse-and-compile is
    paid on the first backend start after every install and every update.

    Measured on an M-series Mac against the shipped 0.7.0 runtime, `import
    app.app` alone: 7.62s with no cached bytecode, 2.81s with it. That is ~4.8s
    on the launch a person forms their first impression from, and it is the
    same defect the container build already fixed (see the note beside
    `compileall` in `lemma-backend/Dockerfile`).

    `unchecked-hash` rather than the default timestamp mode for the same reason
    the container uses it: a timestamp-invalidated `.pyc` makes the interpreter
    `stat` every source file on every start to decide whether the cache is
    stale. Nothing rewrites a `.py` inside an installed pack, so that check
    buys nothing and costs a syscall per module forever.

    Failures are reported and not fatal. A pack that ships a module some
    dependency cannot compile -- vendored Python 2, a template with
    placeholders -- is a pack that works today, because the file is never
    imported. Refusing to build the DMG over one would trade a real release for
    an optimisation.
    """
    command = [
        str(executable),
        "-m",
        "compileall",
        "-q",
        # One worker per core: this walks ~18k files and is pure CPU.
        "-j",
        "0",
        "--invalidation-mode",
        "unchecked-hash",
        str(python_root),
    ]
    print("+", " ".join(command), flush=True)
    completed = subprocess.run(command, cwd=REPO_ROOT, check=False)
    compiled = sum(1 for _ in python_root.rglob("*.pyc"))
    if completed.returncode != 0:
        print(
            f"  warning: compileall reported errors (exit {completed.returncode}); "
            f"{compiled} modules were still compiled. The pack is usable -- the "
            "uncompiled ones cost parse time only if something imports them.",
            flush=True,
        )
    if compiled == 0:
        raise SystemExit(
            "compileall wrote no bytecode; the pack would ship pure source and "
            "pay the full compile on a user's first launch"
        )
    print(f"  compiled {compiled} modules", flush=True)


def copy_browser_assets(output: Path) -> None:
    browser = output / "backend/assets/browser-sdk"
    browser.mkdir(parents=True, exist_ok=True)
    for name in ("lemma-client.js", "lemma-ui.js"):
        source = REPO_ROOT / f"lemma-typescript/public/{name}"
        if not source.is_file():
            raise SystemExit(f"browser bundle is missing: {source}")
        shutil.copy2(source, browser / name)


def copy_backend_assets(output: Path) -> None:
    backend = output / "backend"
    copy_browser_assets(output)
    shutil.copytree(REPO_ROOT / "lemma-skills", backend / "assets/lemma-skills")
    shutil.copytree(REPO_ROOT / "lemma-backend/migrations", backend / "migrations")
    shutil.copy2(REPO_ROOT / "lemma-backend/alembic.ini", backend / "alembic.ini")
    copy_catalog_importer(backend)


#: The `lemma` launcher host-execution commands find first on their PATH.
#:
#: Its own folder comes from `$0`, never from `cd ..`: the pack sits inside
#: Lemma's data folder, which the host-execution sandbox denies except for this
#: tree, and `cd` through a denied parent fails where a direct path works. `-I`
#: keeps the user's `PYTHON*` variables and user site-packages out, so the CLI
#: runs what this pack shipped and nothing the user's shell adds.
LEMMA_CLI_LAUNCHER = """#!/bin/sh
root="${0%/bin/lemma}"
if [ "$root" = "$0" ]; then
  echo "lemma: run this launcher by its path inside the Lemma host pack" >&2
  exit 1
fi
exec "$root/python/bin/python3" -I -c '
import sys
sys.path.insert(0, sys.argv.pop(1))
sys.argv[0] = "lemma"
from lemma_cli.cli import main
sys.exit(main())
' "$root/cli" "$@"
"""


def install_lemma_cli(output: Path, executable: Path, wheels: Path) -> None:
    """The host pack's `lemma`, in its `backend/`; see `install_lemma_cli_into`.

    Here, and only here, the CLI runs on the backend's own interpreter, whose
    site-packages the launcher searches after `cli/`; a distribution the
    backend already has at the same version is not installed twice.
    """
    install_lemma_cli_into(
        output / "backend",
        executable,
        wheels,
        shared_site_packages=[backend_site_packages(output / "backend/python")],
    )


def backend_site_packages(python_root: Path) -> Path:
    """The standalone interpreter's own site-packages, on POSIX or Windows."""
    for candidate in sorted(python_root.glob("lib/python3*/site-packages")):
        return candidate
    return python_root / "Lib" / "site-packages"


def install_lemma_cli_into(
    root: Path,
    executable: Path,
    wheels: Path,
    shared_site_packages: list[Path] | None = None,
) -> None:
    """The `lemma` CLI of this release, for commands run on the user's Mac.

    Host execution runs an agent's commands on the Mac, where the user may have
    no `lemma` at all, or an older one than the server it would talk to. The
    backend names this folder in `workspace.open` and the Agent Host puts its
    `bin/` first on the commands' PATH (docs/architecture/
    desktop-host-execution.md §6).

    Installed into its own `cli/` rather than beside the backend's packages:
    the CLI's pinned dependency set is its own lock's, not the backend's, and
    the launcher puts `cli/` ahead of the interpreter's site-packages.

    ``root`` is the CLI root the launcher resolves from its own path: it holds
    ``python/`` (the interpreter, ``executable``), and gets ``cli/`` and
    ``bin/lemma``. The host pack's is its ``backend/``; the Desktop app's is
    ``Contents/Resources/lemma-cli``.
    """
    backend = root
    for project in ("lemma-python", "lemma-cli"):
        run("uv", "build", "--wheel", "--out-dir", wheels, REPO_ROOT / project)
    cli_wheels = [
        one_wheel(wheels, "lemma_sdk"),
        one_wheel(wheels, "lemma_terminal"),
    ]
    requirements = wheels / "lemma-cli-requirements.txt"
    run(
        "uv",
        "export",
        "--project",
        REPO_ROOT / "lemma-cli",
        "--frozen",
        "--no-dev",
        "--no-emit-project",
        "--no-emit-package",
        "lemma-sdk",
        "--no-hashes",
        "--quiet",
        "--output-file",
        requirements,
    )
    if shared_site_packages:
        write_unshadowed_requirements(requirements, shared_site_packages)
    run(
        "uv",
        "pip",
        "install",
        "--python",
        executable,
        "--target",
        backend / "cli",
        # The export is the whole locked closure. Once the shared
        # distributions are taken out of it, resolving would only put them
        # back: `--target` does not see the interpreter's site-packages.
        *(("--no-deps",) if shared_site_packages else ()),
        "--find-links",
        wheels,
        "--requirements",
        requirements,
        *cli_wheels,
    )
    prune_test_suites(backend / "cli")
    # Compiled here because it cannot be later: a host command runs the CLI
    # under a sandbox that lets it read the pack and write none of it, so a
    # missing `.pyc` is compiled again in memory on every `lemma` call.
    compile_python_runtime(backend / "cli", executable)
    launcher = backend / "bin" / "lemma"
    launcher.parent.mkdir(parents=True, exist_ok=True)
    launcher.write_text(LEMMA_CLI_LAUNCHER, encoding="utf-8")
    launcher.chmod(0o755)


def install_function_runtime(output: Path, executable: Path, wheels: Path) -> None:
    """The pods' function runtime that runs on the Mac, and the `uv` that
    builds their dependencies (docs/architecture/desktop-host-functions.md).

    Its own tree beside the backend's packages, not inside them: the backend
    starts it with `python -S`, so a function imports what the Linux function
    image would give it -- the runtime's own locked closure from
    `sandbox-images/templates/function-python` and Lemma's SDK -- and nothing
    of the backend's. `app/` holds `sandbox_runtime`, the same files
    `Dockerfile.function` copies into the image.
    """
    runtime = output / "backend" / "function-runtime"
    project = REPO_ROOT / "lemma-backend/sandbox-images/templates/function-python"
    requirements = wheels / "function-runtime-requirements.txt"
    run(
        "uv",
        "export",
        "--project",
        project,
        "--frozen",
        "--no-dev",
        "--no-emit-project",
        "--no-emit-package",
        "lemma-sdk",
        "--no-hashes",
        "--quiet",
        "--output-file",
        requirements,
    )
    run(
        "uv",
        "pip",
        "install",
        "--python",
        executable,
        "--target",
        runtime / "site-packages",
        "--find-links",
        wheels,
        "--requirements",
        requirements,
        one_wheel(wheels, "lemma_sdk"),
    )
    prune_test_suites(runtime / "site-packages")
    source = REPO_ROOT / "lemma-backend" / "sandbox_runtime"
    destination = runtime / "app" / "sandbox_runtime"
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("__init__.py", "tasks.py"):
        shutil.copy2(source / name, destination / name)
    shutil.copytree(
        source / "function",
        destination / "function",
        ignore=shutil.ignore_patterns("__pycache__", "tests"),
    )
    # Compiled here because it cannot be later: the runtime's Seatbelt profile
    # lets it read the pack and write none of it.
    compile_python_runtime(runtime, executable)
    install_uv(output)


def install_uv(output: Path) -> None:
    """The `uv` that built this pack, shipped in it.

    The backend builds every function's dependencies with it; on a user's Mac
    there may be no `uv` at all, or one that does not know the pinned Python.
    """
    if os.name == "nt":
        return
    found = shutil.which("uv")
    if found is None:
        raise SystemExit("uv is required to build the host pack")
    destination = output / "backend" / "bin" / "uv"
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(Path(found).resolve(), destination)
    destination.chmod(0o755)


def one_wheel(wheels: Path, distribution: str) -> Path:
    matches = sorted(wheels.glob(f"{distribution}-*.whl"))
    if len(matches) != 1:
        raise SystemExit(f"expected one wheel for {distribution}, found {matches}")
    return matches[0]


#: Where the workspace sandbox image's toolchain is declared. The host pack
#: ships the same libraries for commands on the user's Mac.
WORKSPACE_TEMPLATES = REPO_ROOT / "lemma-backend/sandbox-images/templates"
#: The image's first-party Python packages. The pack's `cli/` already holds
#: `lemma_sdk` and `lemma_cli`, which the tools' launcher puts on the path.
HOST_TOOLS_FIRST_PARTY = ("lemma-sdk", "lemma-terminal", "lemma-pod-bundle")
#: Node packages of the image the host does not get: the browser is its own
#: piece of host execution, not a library a command calls.
HOST_TOOLS_NODE_EXCLUDED = ("agent-browser",)
#: Commands that take the place of the owner's own -- `python3`, `pnpm` --
#: go in `tools/bin`, after Lemma's `lemma` and before the owner's PATH; the
#: Agent Host puts `tools/fallback-bin` last, so a `node` the owner has wins.
HOST_TOOLS_PYTHON_COMMANDS = ("python3", "python", "pip3", "pip")

#: `tools/bin/python3`: the pack's interpreter with the workspace libraries
#: and the CLI's packages ahead of its own. Found by `$0`, as `bin/lemma` is.
#: `PYTHONPATH` rather than a venv: a venv's `pyvenv.cfg` names its base by
#: absolute path, and the pack is unpacked wherever the app keeps it.
HOST_PYTHON_LAUNCHER = """#!/bin/sh
tools="${0%/bin/*}"
if [ "$tools" = "$0" ]; then
  echo "python3: run this launcher by its path inside the Lemma host pack" >&2
  exit 1
fi
root="${tools%/tools}"
PYTHONPATH="$tools/python:$root/cli${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONPATH
__PIP__exec "$root/python/bin/python3" __ARGS__"$@"
"""

#: What `tools/bin/pip` adds: installs go to the user base the Agent Host gives
#: commands (`PYTHONUSERBASE`, under its cache), which the launcher's
#: `python3` imports from. The pack's interpreter is marked externally managed,
#: and that refuses even `--user` without `--break-system-packages`; with no
#: user base (run outside the Agent Host) nothing is changed and pip refuses
#: as before, so neither the pack nor the owner's own Python is written.
HOST_PIP_USER_INSTALLS = """if [ -n "${PYTHONUSERBASE:-}" ]; then
  PIP_USER=1
  PIP_BREAK_SYSTEM_PACKAGES=1
  export PIP_USER PIP_BREAK_SYSTEM_PACKAGES
fi
"""

#: `tools/bin/<name>` for a Node package's command: the pack's Node runs it.
HOST_NODE_LAUNCHER = """#!/bin/sh
tools="${0%/*bin/*}"
if [ "$tools" = "$0" ]; then
  echo "__NAME__: run this launcher by its path inside the Lemma host pack" >&2
  exit 1
fi
NODE_PATH="$tools/node/node_modules${NODE_PATH:+:$NODE_PATH}"
export NODE_PATH
exec "$tools/node/bin/node" __SCRIPT__"$@"
"""


def install_host_tools(output: Path, executable: Path, wheels: Path, node: Path | None) -> None:
    """The workspace toolchain, for host-execution commands on the user's Mac.

    A VM sandbox's image carries Python with pandas, matplotlib and the rest,
    and Node with `lit`, readability, turndown and pnpm; the agent's prompt
    and skills rely on them. Commands on the Mac get the same, under
    `backend/tools` -- inside the CLI root the Agent Host already makes
    readable to commands -- so nothing is installed on the user's machine
    (docs/architecture/desktop-host-execution.md §6). macOS only: host
    execution is.
    """
    if sys.platform != "darwin":
        return
    tools = output / "backend" / "tools"
    install_host_python_tools(tools, executable, wheels)
    install_host_node_tools(tools, node)
    shutil.copy2(
        REPO_ROOT / "lemma-backend/sandbox_runtime/workspace/python_worker.py",
        tools / "python_worker.py",
    )
    write_host_tool_launchers(tools)
    run(
        tools / "bin" / "python3",
        "-c",
        "import matplotlib, numpy, openpyxl, pandas, PIL, lemma_sdk; "
        "print('host tools: python ok')",
        env={**os.environ, "MPLCONFIGDIR": str(Path(tempfile.gettempdir()) / "mpl")},
    )
    run(tools / "bin" / "lit", "--version")
    run(tools / "bin" / "pnpm", "--version")


def install_host_python_tools(tools: Path, executable: Path, wheels: Path) -> None:
    """The image's locked Python closure, into `tools/python`."""
    requirements = wheels / "host-tools-requirements.txt"
    run(
        "uv",
        "export",
        "--project",
        WORKSPACE_TEMPLATES / "workspace-python",
        "--frozen",
        "--no-dev",
        "--no-emit-project",
        *(
            argument
            for package in HOST_TOOLS_FIRST_PARTY
            for argument in ("--no-emit-package", package)
        ),
        "--no-hashes",
        "--quiet",
        "--output-file",
        requirements,
    )
    # `tools/bin/python3` runs the backend's interpreter with `tools/python`
    # and then `cli/` on PYTHONPATH, ahead of its own site-packages. What the
    # first of those later trees already holds at the locked version --
    # pillow, numpy's neighbours, httpx, rich -- would be a second, shadowing
    # copy of the same files.
    backend = tools.parent
    write_unshadowed_requirements(
        requirements,
        [backend / "cli", backend_site_packages(backend / "python")],
    )
    run(
        "uv",
        "pip",
        "install",
        "--python",
        executable,
        "--target",
        tools / "python",
        "--no-deps",
        "--requirements",
        requirements,
    )
    prune_test_suites(tools / "python")
    # Read-only to commands, like the CLI: compiled now or never cached.
    compile_python_runtime(tools / "python", executable)


def install_host_node_tools(tools: Path, node: Path | None) -> None:
    """The image's locked Node packages, flat, into `tools/node`.

    Hoisted, so `node_modules` holds files rather than pnpm's symbolic links,
    which the pack's archive would store as copies anyway. Install scripts do
    not run: the one package that has any is the excluded browser.
    """
    template = WORKSPACE_TEMPLATES / "workspace-node"
    manifest = json.loads((template / "package.json").read_text(encoding="utf-8"))
    pnpm = f"pnpm@{manifest['dependencies']['pnpm']}"
    with tempfile.TemporaryDirectory(prefix="lemma-host-node-") as staging_dir:
        staging = Path(staging_dir)
        for name in ("package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml"):
            shutil.copy2(template / name, staging / name)
        run(
            "npx",
            "--yes",
            pnpm,
            "install",
            "--prod",
            "--frozen-lockfile",
            "--ignore-scripts",
            "--config.node-linker=hoisted",
            cwd=staging,
            env={**os.environ, "npm_config_store_dir": str(staging / ".store")},
        )
        modules = staging / "node_modules"
        for excluded in excluded_node_packages(modules, HOST_TOOLS_NODE_EXCLUDED):
            shutil.rmtree(modules / excluded, ignore_errors=True)
        for scope in modules.glob("@*"):
            if scope.is_dir() and not any(scope.iterdir()):
                scope.rmdir()
        shutil.rmtree(modules / ".bin", ignore_errors=True)
        for state in (".modules.yaml", ".pnpm-workspace-state-v1.json", ".package-lock.json"):
            (modules / state).unlink(missing_ok=True)
        shutil.copytree(modules, tools / "node" / "node_modules", symlinks=False)
    prune_foreign_native_binaries(tools / "node" / "node_modules")
    copy_node_runtime(tools, node)


def host_node_commands(tools: Path) -> dict[str, Path]:
    """Each command the image's own Node packages declare, by name."""
    template = WORKSPACE_TEMPLATES / "workspace-node"
    manifest = json.loads((template / "package.json").read_text(encoding="utf-8"))
    commands: dict[str, Path] = {}
    for package in sorted(manifest["dependencies"]):
        if package in HOST_TOOLS_NODE_EXCLUDED:
            continue
        root = tools / "node" / "node_modules" / package
        declared = json.loads((root / "package.json").read_text(encoding="utf-8")).get("bin")
        if isinstance(declared, str):
            declared = {package.rsplit("/", 1)[-1]: declared}
        for name, script in (declared or {}).items():
            commands[name] = (root / script).relative_to(tools)
    return commands


def write_host_tool_launchers(tools: Path) -> None:
    """`tools/bin` and `tools/fallback-bin`: see `HOST_TOOLS_PYTHON_COMMANDS`."""
    front = tools / "bin"
    fallback = tools / "fallback-bin"
    front.mkdir(parents=True, exist_ok=True)
    fallback.mkdir(parents=True, exist_ok=True)

    def write(path: Path, text: str) -> None:
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    for name in HOST_TOOLS_PYTHON_COMMANDS:
        pip = name.startswith("pip")
        write(
            front / name,
            HOST_PYTHON_LAUNCHER.replace("__ARGS__", "-m pip " if pip else "").replace(
                "__PIP__", HOST_PIP_USER_INSTALLS if pip else ""
            ),
        )
    for name, script in host_node_commands(tools).items():
        write(
            front / name,
            HOST_NODE_LAUNCHER.replace("__NAME__", name).replace(
                "__SCRIPT__", f'"$tools/{script.as_posix()}" '
            ),
        )
    write(fallback / "node", HOST_NODE_LAUNCHER.replace("__NAME__", "node").replace("__SCRIPT__", ""))


def build_runtime_bundle(output: Path) -> None:
    """The first-party code the backend installs into workspace sandboxes.

    The hosted backend image ships it at `/app/runtime-bundle` (see
    `lemma-backend/Dockerfile`); without one here a Desktop sandbox ran
    whatever `lemma` CLI and SDK its image was built with, however far behind
    the backend that was. Built from the same sources as the pack's backend,
    so the two move together.
    """
    # The builder is standard library only, so this interpreter runs it; the
    # wheels inside it are built by `uv build`, as everywhere else here.
    run(
        sys.executable,
        REPO_ROOT / "lemma-backend/scripts/build_runtime_bundle.py",
        "--out-dir",
        output / "backend/assets/runtime-bundle",
    )


def copy_catalog_importer(backend: Path) -> None:
    """The connector catalog seeder, which locald runs beside the migrations.

    Without this a packaged install has no connector catalog at all: `make dev`
    seeds one, and nothing in the shipped app ever did, so every connector was
    missing on a machine that had only ever run the installer.

    The importer is a script rather than part of the backend package, so it is
    copied next to the migrations it runs after — and its native app definitions
    come with it, since that JSON *is* the catalog for everything that does not
    come from Composio.
    """
    scripts = backend / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    source = REPO_ROOT / "lemma-backend/scripts"
    for name in ("import_connector_catalog.py", "lemma_apps_config.json"):
        shutil.copy2(source / name, scripts / name)


def node_root(explicit: Path | None) -> Path:
    executable = Path(
        subprocess.check_output(
            ["node", "-p", "process.execPath"], text=True, cwd=REPO_ROOT
        ).strip()
    ).resolve()
    root = explicit.resolve() if explicit else (
        executable.parent if os.name == "nt" else executable.parent.parent
    )
    expected = root / ("node.exe" if os.name == "nt" else "bin/node")
    if not expected.is_file():
        raise SystemExit(f"Node root {root} does not contain {expected.relative_to(root)}")
    if root == Path(root.anchor) or len(root.parts) < 3:
        raise SystemExit(f"refusing unsafe Node root: {root}")
    return root


def node_rpath_libraries(executable: Path, root: Path) -> list[Path]:
    """The dylibs inside the Node installation that its executable needs.

    The nodejs.org tarballs are a single static executable, and for a long time
    that was the whole story: copy `bin/node` and nothing else. It is not true
    of every build. The GitHub tool-cache build of Node 22.23.1 for macOS arm64
    links `@rpath/libnode.127.dylib`, and Homebrew's links a dozen of its own
    kegs. Copying the executable alone from either produces a pack that unpacks
    cleanly, passes every file-existence check, and dies with a dyld error the
    first time the app tries to serve a page.

    Only `@rpath`/`@loader_path` entries are followed, and only to files inside
    the Node root. A dylib in /usr/lib is part of the OS and is there on the
    user's machine too; a Homebrew keg outside the root is not relocatable and
    is a Node that should not be packed at all, which `check_host_pack.py`
    then says out loud.
    """
    if sys.platform != "darwin":
        return []
    try:
        listing = subprocess.run(
            ["otool", "-L", str(executable)], text=True, capture_output=True, check=True
        ).stdout
    # Parenthesised on purpose. Unlike the backend, which pins 3.14, this
    # script is run by CI as a bare `python` -- so it must parse on whatever
    # interpreter the runner happens to have. PEP 758's unparenthesised form
    # is a SyntaxError before 3.14, and it took the Windows host pack with it.
    except (OSError, subprocess.CalledProcessError):
        # Not a Mach-O binary, or no Xcode command line tools. Either way the
        # probe below is the one that decides whether this pack is usable.
        return []
    names = [line.strip().split(" (", 1)[0] for line in listing.splitlines()[1:]]
    return _resolve_rpath_libraries(root, executable, names)


def _resolve_rpath_libraries(
    root: Path, executable: Path, names: list[str]
) -> list[Path]:
    """The `otool -L` names that resolve to a file inside the Node root."""
    libraries = []
    for name in names:
        if not name.startswith(("@rpath/", "@loader_path/")):
            continue
        leaf = name.split("/", 1)[1]
        for candidate in (root / "lib" / leaf, executable.parent / leaf):
            if candidate.is_file():
                libraries.append(candidate)
                break
    return libraries


def copy_node_runtime(frontend: Path, explicit_root: Path | None) -> None:
    root = node_root(explicit_root)
    relative = Path("node.exe") if os.name == "nt" else Path("bin/node")
    source = root / relative
    destination = frontend / "node" / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    # The executable and the libraries it carries an @rpath to, and nothing
    # else. Copying the whole installation would also bundle npm and any
    # unrelated globally installed packages from the build runner.
    shutil.copy2(source, destination)
    for library in node_rpath_libraries(source, root):
        # `bin/node` resolves @rpath through `@loader_path/../lib`, so the
        # layout inside the pack has to be the layout it came from.
        packed = destination.parent.parent / "lib" / library.name
        packed.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(library, packed)

    # Ask the copy the only question that matters, here rather than in a later
    # job: a Node that cannot start is a frontend that never serves, and every
    # cheaper check -- the file exists, it is executable, it is the right
    # version -- passes on one that cannot.
    try:
        probe = subprocess.run(
            [str(destination), "--version"], text=True, capture_output=True
        )
        failure = (
            None
            if probe.returncode == 0
            else f"exited {probe.returncode}\n{probe.stderr.strip()}"
        )
    except OSError as error:
        failure = f"could not be started at all: {error}"
    if failure is not None:
        raise SystemExit(
            f"the packed Node cannot start: {destination} {failure}\n"
            f"It was copied from {source}. A Node that links libraries outside "
            f"its own installation cannot be packed; use a distribution from "
            f"nodejs.org (which `.nvmrc` and actions/setup-node give you)."
        )


FRONTEND = REPO_ROOT / "lemma-frontend"


def standalone_server(root: Path) -> Path:
    """lemma-frontend's custom server, wherever Next put the app.

    `server.mjs` rather than the `server.js` Next generates beside it: only
    the custom server carries the voice and live-call WebSocket gateways, and
    a pack that started Next's would serve every page and 404 every call.
    """
    candidates = (
        root / "lemma-frontend/server.mjs",
        root / "server.mjs",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise SystemExit(
        "the frontend server is missing from the standalone tree; expected one of: "
        + ", ".join(str(path) for path in candidates)
        + ". Did `scripts/complete-standalone.mjs` run?"
    )


def build_frontend(output: Path, explicit_node_root: Path | None) -> None:
    npm = npm_executable()
    run(npm, "ci", cwd=REPO_ROOT / "lemma-typescript")
    run(npm, "run", "build", cwd=REPO_ROOT / "lemma-typescript")
    run(npm, "ci", cwd=FRONTEND)
    # A standalone build is opt-in (see `next.config.ts`): the hosted image
    # ships the whole `node_modules` instead, and has no use for a second,
    # traced copy of it.
    run(
        npm,
        "run",
        "build",
        cwd=FRONTEND,
        env={**os.environ, "LEMMA_STANDALONE": "1", "NEXT_TELEMETRY_DISABLED": "1"},
    )
    # Next traces the routes, not the custom server; this adds `server.mjs`,
    # the gateways and their dependencies, `public/` and `.next/static`, so
    # the standalone tree is the whole of what runs.
    run("node", "scripts/complete-standalone.mjs", cwd=FRONTEND)

    frontend = output / "frontend"
    # On macOS the host tools already carry Node under `backend/tools`, the one
    # place sandboxed commands may read, and locald starts the frontend on that
    # binary (`host-pack-layout.json`). A second 117 MB copy here was pure
    # download.
    shared_node = output / "backend" / "tools" / "node" / "bin" / "node"
    if not (sys.platform == "darwin" and shared_node.is_file()):
        copy_node_runtime(frontend, explicit_node_root)
    standalone = FRONTEND / ".next/standalone"
    if not standalone.is_dir():
        raise SystemExit(f"Next standalone output is missing: {standalone}")
    standalone_server(standalone)
    shutil.copytree(standalone, frontend, dirs_exist_ok=True)
    prune_foreign_native_binaries(frontend)
    shutil.copy2(
        REPO_ROOT / "desktop/runtime/frontend-launcher.mjs",
        frontend / "frontend-launcher.mjs",
    )


def archive_pack(output: Path, destination: Path) -> None:
    # Here rather than at any one call site: three of them archive a pack, and
    # a pack that is archived without this check is one that cannot be
    # installed on Windows.
    enforce_windows_path_budget(output)
    # Fixed timestamps and modes, so an unchanged pack archives to the same
    # bytes. A pack built from one commit twice still differs -- it records
    # the digests of images built in the same run -- so nothing depends on it.
    write_deterministic_zip(output, destination, prefix="local-runtime")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tree_size(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def size_breakdown(output: Path) -> dict[str, int]:
    frontend = output / "frontend"
    node_bytes = tree_size(frontend / "node")
    frontend_bytes = tree_size(frontend)
    python_bytes = tree_size(output / "backend/python")
    backend_bytes = tree_size(output / "backend")
    return {
        "python_bytes": python_bytes,
        "backend_assets_bytes": max(0, backend_bytes - python_bytes),
        "node_bytes": node_bytes,
        "next_bytes": max(0, frontend_bytes - node_bytes),
        "metadata_bytes": tree_size(output) - backend_bytes - frontend_bytes,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--release-manifest", type=Path, required=True)
    parser.add_argument("--python", default="3.14.2")
    parser.add_argument(
        "--python-root",
        type=Path,
        help="copy an existing exact-version standalone Python distribution",
    )
    parser.add_argument("--node-root", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument(
        "--archive-existing",
        action="store_true",
        help="archive an already-built output directory after platform signing",
    )
    parser.add_argument(
        "--refresh-frontend-existing",
        action="store_true",
        help="rebuild frontend and browser SDK assets in an existing host pack",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output = args.output.resolve()
    if args.archive_existing and args.refresh_frontend_existing:
        raise SystemExit(
            "--archive-existing and --refresh-frontend-existing are mutually exclusive"
        )
    if args.refresh_frontend_existing:
        if not args.archive:
            raise SystemExit("--refresh-frontend-existing requires --archive")
        metadata_path = output / "pack.json"
        if not metadata_path.is_file() or not (output / "release.json").is_file():
            raise SystemExit(f"existing host pack is incomplete: {output}")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        shutil.rmtree(output / "frontend", ignore_errors=True)
        build_frontend(output, args.node_root)
        copy_browser_assets(output)
        archive_pack(output, args.archive)
        archive_metadata = {
            **metadata,
            "archive": str(args.archive),
            "sha256": sha256(args.archive),
            "size": args.archive.stat().st_size,
            "expanded_size": sum(
                path.stat().st_size for path in output.rglob("*") if path.is_file()
            ),
            "breakdown": size_breakdown(output),
        }
        args.archive.with_suffix(f"{args.archive.suffix}.json").write_text(
            json.dumps(archive_metadata, indent=2) + "\n", encoding="utf-8"
        )
        print(json.dumps(archive_metadata))
        return
    if args.archive_existing:
        if not args.archive:
            raise SystemExit("--archive-existing requires --archive")
        metadata_path = output / "pack.json"
        if not metadata_path.is_file() or not (output / "release.json").is_file():
            raise SystemExit(f"existing host pack is incomplete: {output}")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        archive_pack(output, args.archive)
        archive_metadata = {
            **metadata,
            "archive": str(args.archive),
            "sha256": sha256(args.archive),
            "size": args.archive.stat().st_size,
            "expanded_size": sum(
                path.stat().st_size for path in output.rglob("*") if path.is_file()
            ),
            "breakdown": size_breakdown(output),
        }
        args.archive.with_suffix(f"{args.archive.suffix}.json").write_text(
            json.dumps(archive_metadata, indent=2) + "\n", encoding="utf-8"
        )
        print(json.dumps(archive_metadata))
        return
    if output.exists() and any(output.iterdir()):
        raise SystemExit(f"output directory must be empty: {output}")
    output.mkdir(parents=True, exist_ok=True)
    release_manifest = args.release_manifest.resolve()
    release = json.loads(release_manifest.read_text(encoding="utf-8"))
    images = release.get("images", {})
    workspace_image = images.get("workspace")
    function_image = images.get("function")
    if not release.get("version") or not workspace_image or not function_image:
        raise SystemExit(
            "release manifest lacks version, workspace, or function image"
        )

    with tempfile.TemporaryDirectory(prefix="lemma-host-wheels-") as wheel_dir:
        wheels = Path(wheel_dir)
        executable = install_python(output, args.python, wheels, args.python_root)
        install_lemma_cli(output, executable, wheels)
        if os.name != "nt":
            # Functions run on the Mac only; Windows keeps the VM.
            install_function_runtime(output, executable, wheels)
        install_host_tools(output, executable, wheels, args.node_root)
    copy_backend_assets(output)
    build_runtime_bundle(output)
    build_frontend(output, args.node_root)
    shutil.copy2(release_manifest, output / "release.json")

    metadata = {
        "schema_version": 1,
        "release": str(release["version"]),
        "python": args.python,
        "platform": sys.platform,
        "architecture": os.uname().machine if hasattr(os, "uname") else os.environ.get(
            "PROCESSOR_ARCHITECTURE", "unknown"
        ),
    }
    (output / "pack.json").write_text(json.dumps(metadata, indent=2) + "\n")

    if args.archive:
        archive_pack(output, args.archive)
        archive_metadata = {
            **metadata,
            "archive": str(args.archive),
            "sha256": sha256(args.archive),
            "size": args.archive.stat().st_size,
            "expanded_size": sum(
                path.stat().st_size for path in output.rglob("*") if path.is_file()
            ),
            "breakdown": size_breakdown(output),
        }
        args.archive.with_suffix(f"{args.archive.suffix}.json").write_text(
            json.dumps(archive_metadata, indent=2) + "\n", encoding="utf-8"
        )
        print(json.dumps(archive_metadata))
    else:
        print(json.dumps(metadata))


if __name__ == "__main__":
    main()
