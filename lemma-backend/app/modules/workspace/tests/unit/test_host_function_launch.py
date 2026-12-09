"""What a pod's host function runtime is started as, and where functions run.

Pure: nothing here starts a process (``test_host_function_runtime_process``
does). The launch plan is data -- argv, environment, Seatbelt parameters --
and the target is one setting read in one place, so both are asserted as
values.
"""

from __future__ import annotations

import dataclasses
import os
import sys
from pathlib import Path
from uuid import uuid4

import pytest

from sandbox_runtime.function.runtime_models import (
    LINUX_RUNTIME_ABI,
    MACOS_ARM64_RUNTIME_ABI,
)

from app.modules.identity.config import identity_settings
from app.modules.workspace.config import workspace_settings
from app.modules.workspace.domain.host_functions import host_function_sandbox_id
from app.modules.workspace.providers.host_function_launch import (
    SANDBOX_EXEC,
    HostFunctionLaunchConfig,
    plan_launch,
    port_parameters,
    seatbelt_parameters,
)
from app.modules.workspace.providers.lemma_listeners import (
    agent_browser_ports,
    lemma_ports_on_this_machine,
)
from app.modules.workspace.services.local_sandbox_client import LocalSandboxClient
from app.modules.workspace.services.function_runtime_target import (
    FunctionRuntimeTarget,
    function_runtime_profile,
    function_runtime_target,
)


def _pack(tmp_path: Path) -> HostFunctionLaunchConfig:
    runtime = tmp_path / "pack" / "backend" / "function-runtime"
    (runtime / "app").mkdir(parents=True)
    (runtime / "site-packages" / "certifi").mkdir(parents=True)
    (runtime / "site-packages" / "certifi" / "cacert.pem").write_text("pem")
    python = tmp_path / "pack" / "backend" / "python" / "bin" / "python3"
    python.parent.mkdir(parents=True)
    python.write_text("")
    return HostFunctionLaunchConfig(
        python=python,
        runtime_path=runtime,
        root=tmp_path / "runtimes",
        confinement="seatbelt",
    )


def _parameters(argv: tuple[str, ...]) -> dict[str, str]:
    values = [argv[index + 1] for index, arg in enumerate(argv) if arg == "-D"]
    return dict(value.split("=", 1) for value in values)


# ------------------------------------------------------------- launch plan


def test_a_packed_runtime_runs_under_seatbelt_on_its_own_packages(
    tmp_path: Path,
) -> None:
    config = _pack(tmp_path)
    sandbox_id = host_function_sandbox_id(uuid4())

    launch = plan_launch(config, sandbox_id=sandbox_id, token="t", listen_fd=7)

    assert launch.argv[:2] == (SANDBOX_EXEC, "-p")
    assert "(deny default)" in launch.argv[2]
    python_at = launch.argv.index(str(config.python))
    # `-S`: the interpreter's own site-packages are the backend's.
    assert launch.argv[python_at:] == (
        str(config.python),
        "-S",
        "-m",
        "sandbox_runtime.function.runner",
        "serve",
        "--fd",
        "7",
        "--exit-with-stdin",
    )
    runtime = Path(os.path.realpath(config.runtime_path))
    root = Path(os.path.realpath(config.root)) / sandbox_id.hex
    assert launch.pod_root == root
    assert _parameters(launch.argv) == {
        "ROOT": str(root),
        "PYTHON": os.path.realpath(config.python.parent.parent),
        "RUNTIME": str(runtime),
    }
    assert launch.env["PYTHONPATH"] == os.pathsep.join(
        (str(runtime / "app"), str(runtime / "site-packages"))
    )
    assert launch.env["SSL_CERT_FILE"] == str(
        runtime / "site-packages" / "certifi" / "cacert.pem"
    )


def test_the_environment_is_built_from_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Never inherited: the backend's holds its database and provider keys."""
    monkeypatch.setenv("DATABASE_URL", "postgresql://backend:secret@db/lemma")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-backend")
    config = _pack(tmp_path)
    sandbox_id = host_function_sandbox_id(uuid4())

    launch = plan_launch(config, sandbox_id=sandbox_id, token="tok", listen_fd=3)

    root = launch.pod_root
    assert "DATABASE_URL" not in launch.env
    assert "OPENAI_API_KEY" not in launch.env
    assert launch.env["HOME"] == str(root / "home")
    assert launch.env["TMPDIR"] == str(root / "tmp")
    assert launch.env["LEMMA_FUNCTION_RUNTIME_TOKEN"] == "tok"
    assert launch.env["LEMMA_FUNCTION_RUNTIME_ABI"] == MACOS_ARM64_RUNTIME_ABI
    assert launch.env["LEMMA_FUNCTION_GATEWAY_HOSTS"] == "127.0.0.1,localhost"
    assert int(launch.env["LEMMA_FUNCTION_RLIMIT_NOFILE"]) > 0
    assert int(launch.env["LEMMA_FUNCTION_RLIMIT_FSIZE"]) > 0
    # Every path the runtime writes is inside the pod's own folder.
    for name in ("HOME", "TMPDIR", "LEMMA_FUNCTION_CACHE_ROOT"):
        assert Path(launch.env[name]).is_relative_to(root), name


def test_each_pod_gets_its_own_folder(tmp_path: Path) -> None:
    config = _pack(tmp_path)
    first = plan_launch(
        config, sandbox_id=host_function_sandbox_id(uuid4()), token="t", listen_fd=3
    )
    second = plan_launch(
        config, sandbox_id=host_function_sandbox_id(uuid4()), token="t", listen_fd=3
    )

    assert first.pod_root != second.pod_root
    assert _parameters(first.argv)["ROOT"] != _parameters(second.argv)["ROOT"]


def test_unconfined_is_the_bare_interpreter(tmp_path: Path) -> None:
    config = _pack(tmp_path)
    unconfined = HostFunctionLaunchConfig(
        python=config.python,
        runtime_path=config.runtime_path,
        root=config.root,
        confinement="none",
    )

    launch = plan_launch(
        unconfined,
        sandbox_id=host_function_sandbox_id(uuid4()),
        token="t",
        listen_fd=3,
    )

    assert launch.argv[0] == str(config.python)
    assert SANDBOX_EXEC not in launch.argv


def test_a_checkout_runs_the_runtime_from_its_own_source(tmp_path: Path) -> None:
    """No pack: the backend's interpreter, with its site-packages (no `-S`),
    and Seatbelt may list the source root but read only the runtime in it --
    the folder above holds the backend's `.env`."""
    import sys

    import sandbox_runtime

    config = HostFunctionLaunchConfig(
        python=Path(sys.executable),
        runtime_path=None,
        root=tmp_path / "runtimes",
        confinement="seatbelt",
    )

    launch = plan_launch(
        config,
        sandbox_id=host_function_sandbox_id(uuid4()),
        token="t",
        listen_fd=3,
    )

    source = Path(os.path.realpath(sandbox_runtime.__file__)).parent
    assert "-S" not in launch.argv
    parameters = _parameters(launch.argv)
    assert parameters["RUNTIME"] == str(source)
    assert parameters["LIST_0"] == str(source.parent)
    assert launch.env["PYTHONPATH"] == str(source.parent)


def test_seatbelt_parameters_are_canonical(tmp_path: Path) -> None:
    """The kernel matches real paths: `/tmp` must already be `/private/tmp`."""
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)

    parameters = _parameters(
        seatbelt_parameters(root=link / "pod", python_prefix=link, runtime=link)
    )

    # ROOT's own last entry is the pod's, never followed; the folder above is.
    assert parameters.pop("ROOT") == os.path.join(os.path.realpath(real), "pod")
    assert set(parameters.values()) == {os.path.realpath(real)}


def test_a_link_at_the_pods_entry_never_becomes_the_profiles_root(
    tmp_path: Path,
) -> None:
    """A function can leave a link where its folder was; the profile is
    planned before the backend replaces it, and must name the pod's own
    folder, not the link's target -- here the folder holding every pod's."""
    runtimes = tmp_path / "runtimes"
    runtimes.mkdir()
    sandbox_id = host_function_sandbox_id(uuid4())
    (runtimes / sandbox_id.hex).symlink_to(runtimes, target_is_directory=True)
    config = HostFunctionLaunchConfig(
        python=Path(sys.executable),
        runtime_path=None,
        root=runtimes,
        confinement="seatbelt",
    )

    launch = plan_launch(config, sandbox_id=sandbox_id, token="t", listen_fd=3)

    expected = os.path.join(os.path.realpath(runtimes), sandbox_id.hex)
    assert _parameters(launch.argv)["ROOT"] == expected
    assert str(launch.pod_root) == expected


def test_at_most_four_extra_reads(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        seatbelt_parameters(
            root=tmp_path,
            python_prefix=tmp_path,
            runtime=tmp_path,
            extra_reads=(tmp_path,) * 5,
        )


def test_a_function_reaches_only_the_gateway_on_loopback(tmp_path: Path) -> None:
    """The gateway's port is the one loopback port left open; the agent's
    browser's are refused on every address, read when the runtime starts --
    the Agent Host may have moved them since the backend did."""
    browser = {"ports": frozenset({9333, 9334})}
    config = dataclasses.replace(
        _pack(tmp_path),
        gateway_ports=(8711,),
        refused_ports=lambda: browser["ports"],
    )
    launch = plan_launch(
        config, sandbox_id=host_function_sandbox_id(uuid4()), token="t", listen_fd=7
    )
    parameters = _parameters(launch.argv)
    # Kept with the launch, so the provider can tell when they have moved.
    assert launch.refused_ports == {9333, 9334}
    assert parameters["GATEWAY_PORT_0"] == "8711"
    assert {parameters["REFUSED_PORT_0"], parameters["REFUSED_PORT_1"]} == {
        "9333",
        "9334",
    }
    profile = launch.argv[2]
    # At the top level, not inside the gateway's `(if ...)`: a backend whose
    # gateway is not on loopback names no gateway port, and its functions
    # must still reach nothing on loopback.
    assert '\n(deny network-outbound (remote ip "localhost:*"))\n' in profile
    assert '(string-append "*:" (param name))' in profile
    for name in ("GATEWAY_PORT_1", *(f"REFUSED_PORT_{index}" for index in range(4))):
        assert f'"{name}"' in profile

    browser["ports"] = frozenset({9335})
    relaunched = plan_launch(
        config, sandbox_id=host_function_sandbox_id(uuid4()), token="t", listen_fd=7
    )
    assert _parameters(relaunched.argv)["REFUSED_PORT_0"] == "9335"


def test_port_parameters_never_refuse_the_gateway_and_cap_the_rest() -> None:
    assert port_parameters((8711,), frozenset({8711, 1, 2, 3, 4, 5})) == (
        "-D",
        "GATEWAY_PORT_0=8711",
        *("-D", "REFUSED_PORT_0=1"),
        *("-D", "REFUSED_PORT_1=2"),
        *("-D", "REFUSED_PORT_2=3"),
        *("-D", "REFUSED_PORT_3=4"),
    )
    assert port_parameters((), frozenset()) == ()
    with pytest.raises(ValueError):
        port_parameters((1, 2, 3), frozenset())


def test_the_agent_browsers_ports_are_read_from_beside_the_agent_hosts_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    config = tmp_path / "agent-host" / "config.json"
    (config.parent / "browser").mkdir(parents=True)
    monkeypatch.setattr(
        workspace_settings, "desktop_agent_host_config_path", str(config)
    )
    assert agent_browser_ports() == frozenset()
    (config.parent / "browser" / "ports.json").write_text(
        '{"gate": 51001, "chrome": 51002}'
    )
    assert agent_browser_ports() == frozenset({51001, 51002})
    assert {51001, 51002} <= lemma_ports_on_this_machine()
    (config.parent / "browser" / "ports.json").write_text(
        '{"gate": "x", "chrome": true}'
    )
    assert agent_browser_ports() == frozenset()
    monkeypatch.setattr(workspace_settings, "desktop_agent_host_config_path", None)
    assert agent_browser_ports() == frozenset()


# ------------------------------------------------------------- the target


@pytest.mark.parametrize(
    ("configured", "deployment", "platform", "expected"),
    [
        ("auto", "desktop", "darwin", FunctionRuntimeTarget.HOST),
        ("auto", "desktop", "linux", FunctionRuntimeTarget.SANDBOX),
        ("auto", "server", "darwin", FunctionRuntimeTarget.SANDBOX),
        ("sandbox", "desktop", "darwin", FunctionRuntimeTarget.SANDBOX),
        ("host", "server", "linux", FunctionRuntimeTarget.HOST),
    ],
)
def test_where_functions_run(
    monkeypatch: pytest.MonkeyPatch,
    configured: str,
    deployment: str,
    platform: str,
    expected: FunctionRuntimeTarget,
) -> None:
    """On by default on Desktop on a Mac; the Linux sandbox is the opt-in,
    and the setting is the one place either is chosen."""
    monkeypatch.setattr(workspace_settings, "function_runtime_target", str(configured))
    monkeypatch.setattr(identity_settings, "deployment_kind", str(deployment))

    assert function_runtime_target(platform=platform) is expected


def test_the_two_targets_lease_different_profiles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The endpoint cache keys on the profile, so after a switch an endpoint
    leased on one fabric is never served for the other."""
    monkeypatch.setattr(workspace_settings, "function_runtime_target", "host")
    on_host = function_runtime_profile()
    monkeypatch.setattr(workspace_settings, "function_runtime_target", "sandbox")
    in_sandbox = function_runtime_profile()

    assert on_host.name == f"{in_sandbox.name}-host"
    assert on_host.digest == in_sandbox.digest


def test_the_abi_names_differ_by_platform() -> None:
    assert LINUX_RUNTIME_ABI != MACOS_ARM64_RUNTIME_ABI
    assert "linux" in LINUX_RUNTIME_ABI and "macos-arm64" in MACOS_ARM64_RUNTIME_ABI


@pytest.mark.parametrize("configured", ["host", "sandbox"])
def test_a_pods_function_calls_address_the_runtime_where_functions_run(
    monkeypatch: pytest.MonkeyPatch, configured: str
) -> None:
    """Inspect, release and destroy name the pod; which sandbox that means
    follows the target, and a workspace is never redirected."""
    monkeypatch.setattr(workspace_settings, "function_runtime_target", str(configured))
    pod = uuid4()

    function_sandbox = LocalSandboxClient._addressed("function", pod)
    workspace_sandbox = LocalSandboxClient._addressed("workspace", pod)

    expected = host_function_sandbox_id(pod) if configured == "host" else pod
    assert function_sandbox == expected
    assert workspace_sandbox == pod
