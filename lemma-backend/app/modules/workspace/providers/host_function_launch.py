"""How a pod's host function runtime is started: argv, environment, confinement.

Pure, so it is tested as data: nothing here starts a process. The provider
(``host_function.py``) owns the process; this decides what it is.

The environment is built from nothing, never inherited. The backend's own
environment holds its database password, its Redis password and every
provider key, and a function would read all of them from ``os.environ``.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import UUID

import sandbox_runtime
from sandbox_runtime.function.runtime_models import MACOS_ARM64_RUNTIME_ABI

#: Where ``sandbox-exec`` is. Its absence is what "Seatbelt is unavailable"
#: means; the Agent Host reads it the same way.
SANDBOX_EXEC = "/usr/bin/sandbox-exec"

#: The runtime's ABI on this Mac. Artifacts carry the ABI they were built for
#: and the runtime refuses any other (``sandbox_runtime.function.worker``).
HOST_RUNTIME_ABI = MACOS_ARM64_RUNTIME_ABI

#: Per process, inherited by every worker: no core dumps of a function's
#: memory into the pod's folder, a bound on open files, and a bound on any one
#: file a function writes. Applied by the runtime itself at start
#: (``runner.apply_resource_limits``), so nothing runs between fork and exec.
RLIMIT_NOFILE = 4096
RLIMIT_FSIZE_BYTES = 4 * 1024 * 1024 * 1024

_PROFILE = Path(__file__).with_name("host_function_sandbox.sb")
_MAX_EXTRA_READS = 4
#: How many of each port list the profile has parameters for
#: (``GATEWAY_PORT_n``, ``REFUSED_PORT_n``).
_MAX_GATEWAY_PORTS = 2
_MAX_REFUSED_PORTS = 4


def _no_ports() -> frozenset[int]:
    return frozenset()


@dataclass(frozen=True, slots=True)
class HostFunctionLaunchConfig:
    """What every pod's runtime on this machine starts from."""

    python: Path
    #: The host pack's runtime (``app/`` and ``site-packages/``), or None to
    #: run from this backend's own source and environment.
    runtime_path: Path | None
    #: The folder every pod's own folder is made under.
    root: Path
    confinement: Literal["seatbelt", "none"]
    gateway_hosts: tuple[str, ...] = ("127.0.0.1", "localhost")
    #: The loopback ports the backend's gateway listens on: under Seatbelt
    #: the only loopback ports a function reaches on this Mac. None when the
    #: gateway is not on loopback, and then no loopback port at all.
    gateway_ports: tuple[int, ...] = ()
    #: Loopback ports refused on every address, read at each launch: the
    #: agent's browser's, which change when the Agent Host restarts.
    refused_ports: Callable[[], frozenset[int]] = _no_ports
    max_workers: int = 32
    runtime_abi: str = HOST_RUNTIME_ABI


@dataclass(frozen=True, slots=True)
class HostFunctionLaunch:
    argv: tuple[str, ...]
    env: dict[str, str]
    pod_root: Path
    #: The ports refused on every address this launch's profile was given
    #: (``config.refused_ports()`` as read for it): fixed for the runtime's
    #: life, so a runtime launched with others is out of date.
    refused_ports: frozenset[int] = frozenset()


def pod_root(config: HostFunctionLaunchConfig, sandbox_id: UUID) -> Path:
    return config.root / sandbox_id.hex


def plan_launch(
    config: HostFunctionLaunchConfig,
    *,
    sandbox_id: UUID,
    token: str,
    listen_fd: int,
) -> HostFunctionLaunch:
    # The folder above is resolved, the pod's own entry is not: the function
    # can write inside that entry, and a link it left there must never become
    # the profile's ROOT -- the backend replaces it before the launch.
    root = Path(os.path.realpath(config.root)) / sandbox_id.hex
    # Not resolved: a virtual environment's interpreter is a link, and only
    # by the link's own path does it find its `pyvenv.cfg`.
    python = Path(os.path.abspath(config.python))
    code_paths = _code_paths(config)
    python_argv = (
        str(python),
        # Without the interpreter's own site-packages when the pack supplies
        # the runtime's: that is the backend's, and a function must see the
        # same packages here as in the Linux sandbox, not the backend's.
        *(("-S",) if config.runtime_path is not None else ()),
        "-m",
        "sandbox_runtime.function.runner",
        "serve",
        "--fd",
        str(listen_fd),
        "--exit-with-stdin",
    )
    env = _environment(config, root=root, token=token, code_paths=code_paths)
    if config.confinement == "none":
        return HostFunctionLaunch(argv=python_argv, env=env, pod_root=root)
    refused = config.refused_ports()
    return HostFunctionLaunch(
        argv=(
            SANDBOX_EXEC,
            "-p",
            _PROFILE.read_text(encoding="utf-8"),
            *seatbelt_parameters(
                root=root,
                python_prefix=_python_prefix(Path(os.path.realpath(python))),
                runtime=_runtime_root(config),
                extra_reads=_extra_reads(config),
                listable=(
                    _backend_source_root() if config.runtime_path is None else None
                ),
            ),
            *port_parameters(config.gateway_ports, refused),
            *python_argv,
        ),
        env=env,
        pod_root=root,
        refused_ports=refused,
    )


def seatbelt_parameters(
    *,
    root: Path,
    python_prefix: Path,
    runtime: Path,
    extra_reads: tuple[Path, ...] = (),
    listable: Path | None = None,
) -> tuple[str, ...]:
    if len(extra_reads) > _MAX_EXTRA_READS:
        raise ValueError("at most four extra read-only folders")
    values = {
        "ROOT": root,
        "PYTHON": python_prefix,
        "RUNTIME": runtime,
        **{f"READ_{index}": path for index, path in enumerate(extra_reads)},
        **({"LIST_0": listable} if listable is not None else {}),
    }
    resolved = {name: os.path.realpath(path) for name, path in values.items()}
    # The pod's own entry is never followed: a link the function left there
    # is replaced only after this runs, and its target must never become the
    # profile's ROOT. Only the folder above, the backend's, is resolved.
    resolved["ROOT"] = os.path.join(os.path.realpath(root.parent), root.name)
    parameters: list[str] = []
    for name, path in resolved.items():
        parameters.extend(("-D", f"{name}={path}"))
    return tuple(parameters)


def port_parameters(
    gateway: tuple[int, ...], refused: frozenset[int]
) -> tuple[str, ...]:
    """The profile's ``GATEWAY_PORT_n`` and ``REFUSED_PORT_n``. Refused
    ports past what the profile can express are dropped, gateway ports are
    not: a gateway missing from the list would cut the runtime off."""
    if len(gateway) > _MAX_GATEWAY_PORTS:
        raise ValueError("at most two gateway ports")
    named = [(f"GATEWAY_PORT_{index}", port) for index, port in enumerate(gateway)]
    kept = sorted(port for port in refused if port not in gateway)
    named += [
        (f"REFUSED_PORT_{index}", port)
        for index, port in enumerate(kept[:_MAX_REFUSED_PORTS])
    ]
    parameters: list[str] = []
    for name, port in named:
        parameters.extend(("-D", f"{name}={int(port)}"))
    return tuple(parameters)


def _environment(
    config: HostFunctionLaunchConfig,
    *,
    root: Path,
    token: str,
    code_paths: tuple[Path, ...],
) -> dict[str, str]:
    env = {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "HOME": str(root / "home"),
        "TMPDIR": str(root / "tmp"),
        "XDG_CACHE_HOME": str(root / "home" / ".cache"),
        "LANG": "en_US.UTF-8",
        "PYTHONPATH": os.pathsep.join(str(path) for path in code_paths),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "PYTHONNOUSERSITE": "1",
        "LEMMA_FUNCTION_CACHE_ROOT": str(root / "cache"),
        "LEMMA_FUNCTION_RUN_SCRATCH_ROOT": str(root / "runs"),
        "LEMMA_FUNCTION_RUNTIME_TOKEN": token,
        "LEMMA_FUNCTION_GATEWAY_HOSTS": ",".join(config.gateway_hosts),
        "LEMMA_FUNCTION_MAX_WORKERS": str(config.max_workers),
        "LEMMA_FUNCTION_RUNTIME_ABI": config.runtime_abi,
        "LEMMA_FUNCTION_RLIMIT_NOFILE": str(RLIMIT_NOFILE),
        "LEMMA_FUNCTION_RLIMIT_FSIZE": str(RLIMIT_FSIZE_BYTES),
    }
    certificates = _certificate_bundle(code_paths)
    if certificates is not None:
        # The standalone CPython looks for OpenSSL's default paths, which do
        # not exist on macOS; without this a function's `https` call fails
        # certificate verification.
        env["SSL_CERT_FILE"] = str(certificates)
    return env


def _code_paths(config: HostFunctionLaunchConfig) -> tuple[Path, ...]:
    if config.runtime_path is not None:
        runtime = Path(os.path.realpath(config.runtime_path))
        return (runtime / "app", runtime / "site-packages")
    return (_backend_source_root(),)


def _runtime_root(config: HostFunctionLaunchConfig) -> Path:
    if config.runtime_path is not None:
        return Path(os.path.realpath(config.runtime_path))
    # Only the runtime's own package of the backend's source: the folder above
    # it holds the backend's `.env`.
    return _backend_source_root() / "sandbox_runtime"


def _extra_reads(config: HostFunctionLaunchConfig) -> tuple[Path, ...]:
    """A development environment's packages, which live outside its prefix:
    the virtual environment, and the SDK, which a checkout installs editable."""
    if config.runtime_path is not None:
        return ()
    base = _python_prefix(Path(os.path.realpath(config.python)))
    reads: list[Path] = []
    prefix = Path(os.path.realpath(sys.prefix))
    if not (prefix == base or prefix.is_relative_to(base)):
        reads.append(prefix)
    import lemma_sdk

    sdk_source = Path(os.path.realpath(lemma_sdk.__file__)).parent.parent
    if not any(sdk_source.is_relative_to(path) for path in (base, *reads)):
        reads.append(sdk_source)
    return tuple(reads)


def _python_prefix(python: Path) -> Path:
    """The installation an interpreter belongs to: ``<prefix>/bin/python``."""
    if python == Path(os.path.realpath(sys.executable)):
        return Path(os.path.realpath(sys.base_prefix))
    return python.parent.parent


def _backend_source_root() -> Path:
    return Path(os.path.realpath(sandbox_runtime.__file__)).parent.parent


def _certificate_bundle(code_paths: tuple[Path, ...]) -> Path | None:
    for path in code_paths:
        candidate = path / "certifi" / "cacert.pem"
        if candidate.is_file():
            return candidate
    try:
        import certifi
    except ImportError:
        return None
    candidate = Path(certifi.where())
    return candidate if candidate.is_file() else None
