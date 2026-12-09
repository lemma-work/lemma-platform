"""A pod's function on this Mac reaches the backend's gateway on loopback and
nothing else there: not the agent's browser -- its gate hands out cookies and
`Runtime.evaluate`, Chrome's own port is unfiltered CDP -- not locald, not the
person's own servers. Under the real Seatbelt profile, macOS only.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import socket
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from app.modules.workspace.providers.host_function_launch import SANDBOX_EXEC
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
