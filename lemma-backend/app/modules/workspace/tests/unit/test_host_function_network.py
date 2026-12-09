"""A pod's function on this Mac reaches the backend's gateway on loopback and
nothing else there: not the agent's browser -- its gate hands out cookies and
`Runtime.evaluate`, Chrome's own port is unfiltered CDP -- not locald, not the
person's own servers. Under the real Seatbelt profile, macOS only.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import socket
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import pytest

from app.modules.workspace.domain.host_functions import host_function_sandbox_id
from app.modules.workspace.providers.host_function_launch import (
    SANDBOX_EXEC,
    HostFunctionLaunchConfig,
    plan_launch,
)
from app.modules.workspace.tests.unit.host_function_harness import (
    CONNECT_CODE,
    artifact_gateway,
    build_artifact,
    started_runtime,
)

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.local_host,
    pytest.mark.skipif(
        sys.platform != "darwin" or not os.path.exists(SANDBOX_EXEC),
        reason="Seatbelt is macOS's",
    ),
]


@pytest.fixture
def runtime_root() -> Iterator[Path]:
    root = Path(os.path.realpath(tempfile.mkdtemp(prefix="lhf-")))
    yield root
    shutil.rmtree(root, ignore_errors=True)


@contextlib.contextmanager
def _listening() -> Iterator[int]:
    """A loopback listener, as Chrome's debugging port and the gate are."""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(8)
        yield listener.getsockname()[1]


async def test_a_function_reaches_the_gateway_and_no_other_loopback_port(
    runtime_root: Path, tmp_path: Path
) -> None:
    artifact = build_artifact(CONNECT_CODE, tmp_path / "build")
    with _listening() as chrome, _listening() as other:
        async with artifact_gateway(
            {artifact.revision_hash: artifact.content}
        ) as gateway:
            gateway_port = urlsplit(gateway).port
            assert gateway_port is not None
            targets = [
                f"{host}:{port}"
                for port in (chrome, other)
                for host in ("127.0.0.1", "0.0.0.0", "::1", "::ffff:127.0.0.1")
            ] + [f"::ffff:0.0.0.0:{chrome}", f"127.0.0.1:{gateway_port}"]
            async with started_runtime(
                runtime_root,
                confinement="seatbelt",
                gateway_ports=(gateway_port,),
                refused_ports=frozenset({chrome}),
            ) as runtime:
                # The artifact itself comes over the gateway: reaching it is
                # what lets the run happen at all.
                report = await runtime.invoke(
                    gateway=gateway, artifact=artifact, input_data={"targets": targets}
                )
    assert report["status"] == "completed", report
    reached = report["output_data"]["reached"]
    assert reached.pop(f"127.0.0.1:{gateway_port}") == "connected"
    assert reached == dict.fromkeys(targets[:-1], "denied")


_CONNECT_ONCE = """
import socket, sys
with socket.socket() as connection:
    connection.settimeout(3)
    try:
        connection.connect(("127.0.0.1", int(sys.argv[1])))
    except PermissionError:
        print("denied")
    except OSError as exc:
        print(f"error {exc.errno}")
    else:
        print("connected")
"""


async def test_with_no_gateway_on_loopback_a_function_reaches_no_loopback_port(
    runtime_root: Path,
) -> None:
    """A backend whose gateway is not on loopback names no gateway port; the
    profile still denies all of loopback. Run as the runtime would be, under
    the same profile and parameters, with a one-line connect in its place."""
    config = HostFunctionLaunchConfig(
        python=Path(sys.executable),
        runtime_path=None,
        root=runtime_root,
        confinement="seatbelt",
    )
    launch = plan_launch(
        config, sandbox_id=host_function_sandbox_id(uuid4()), token="t", listen_fd=0
    )
    assert not any(part.startswith("GATEWAY_PORT_") for part in launch.argv)
    python = launch.argv.index(os.path.abspath(sys.executable))
    with _listening() as port:
        process = await asyncio.create_subprocess_exec(
            *launch.argv[: python + 1],
            "-c",
            _CONNECT_ONCE,
            str(port),
            env=launch.env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=60)
    assert stdout.decode().strip() == "denied", stderr.decode()
