"""A pod's function runtime as a real process on this machine.

Two lanes. Unconfined, everywhere: the provider starts the runtime, the runtime
fetches an artifact from the gateway and runs it, the runtime gets none of the
backend's environment, and release stops it. Under Seatbelt, on macOS only
(``local_host``): the same run, and the profile's denials -- a file outside the
pod's folder is unreadable and unwritable, the pod's own folder is writable.
"""

from __future__ import annotations

import os
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from sandbox_runtime.function.runtime_models import LINUX_RUNTIME_ABI

from app.modules.workspace.domain.sandbox import SandboxKind
from app.modules.workspace.providers.host_function_launch import SANDBOX_EXEC
from app.modules.workspace.tests.unit.host_function_harness import (
    PROBE_CODE,
    artifact_gateway,
    build_artifact,
    started_runtime,
)

pytestmark = pytest.mark.asyncio

_SEATBELT = pytest.mark.skipif(
    sys.platform != "darwin" or not os.path.exists(SANDBOX_EXEC),
    reason="Seatbelt is macOS's",
)


def _short_root() -> Path:
    """A root short enough for the paths under it on macOS, and canonical."""
    import tempfile

    return Path(os.path.realpath(tempfile.mkdtemp(prefix="lhf-")))


@pytest.fixture
def runtime_root():
    root = _short_root()
    yield root
    shutil.rmtree(root, ignore_errors=True)


async def test_an_unconfined_runtime_runs_a_function_without_the_backends_environment(
    runtime_root: Path, tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://backend:secret@db/lemma")
    secret = tmp_path / "secret.txt"
    secret.write_text("backend secret")
    artifact = build_artifact(PROBE_CODE, tmp_path / "build")
    async with (
        artifact_gateway({artifact.revision_hash: artifact.content}) as gateway,
        started_runtime(runtime_root, confinement="none") as runtime,
    ):
        report = await runtime.invoke(
            gateway=gateway,
            artifact=artifact,
            input_data={
                "secret_path": str(secret),
                "outside_path": str(tmp_path / "outside.txt"),
            },
        )
        assert report["status"] == "completed", report
        output = report["output_data"]
        assert output["wrote_home"] == "allowed"
        environment = set(output["environment"])
        assert "DATABASE_URL" not in environment
        assert "LEMMA_FUNCTION_RUNTIME_TOKEN" not in environment
        assert (runtime.root / "home" / "note.txt").read_text() == "x"

        endpoint = await runtime.provider.reach_port(
            runtime.instance,
            port=8090,
            deadline_at=datetime.now(timezone.utc) + timedelta(seconds=5),
        )
        await runtime.provider.release(
            runtime.instance,
            kind=SandboxKind.FUNCTION,
            deadline_at=datetime.now(timezone.utc) + timedelta(seconds=10),
        )
        with pytest.raises(httpx.TransportError):
            async with httpx.AsyncClient(trust_env=False) as client:
                await client.get(f"{endpoint.url}/healthz")


async def test_the_runtime_refuses_an_artifact_built_for_another_platform(
    runtime_root: Path, tmp_path: Path
) -> None:
    artifact = build_artifact(
        PROBE_CODE, tmp_path / "build", runtime_abi=LINUX_RUNTIME_ABI
    )
    async with (
        artifact_gateway({artifact.revision_hash: artifact.content}) as gateway,
        started_runtime(runtime_root, confinement="none") as runtime,
    ):
        report = await runtime.invoke(
            gateway=gateway,
            artifact=artifact,
            input_data={"secret_path": "/x", "outside_path": "/y"},
        )
    assert report["status"] == "failed", report
    assert LINUX_RUNTIME_ABI in report["error"]["message"]
    assert "Save the function again" in report["error"]["message"]


async def test_the_runtime_stops_when_its_stdin_closes(runtime_root: Path) -> None:
    """The backend's death closes the pipe; nothing else has to notice."""
    async with started_runtime(runtime_root, confinement="none") as runtime:
        process = runtime.provider._runtimes[runtime.instance.name].process
        assert process.stdin is not None
        process.stdin.close()
        await process.wait()
        assert (
            await runtime.provider.inspect(
                runtime.instance.name,
                deadline_at=datetime.now(timezone.utc) + timedelta(seconds=5),
            )
            is None
        )


@_SEATBELT
@pytest.mark.local_host
async def test_seatbelt_confines_a_function_to_its_pods_folder(
    runtime_root: Path, tmp_path: Path
) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("somebody's file")
    artifact = build_artifact(PROBE_CODE, tmp_path / "build")
    async with (
        artifact_gateway({artifact.revision_hash: artifact.content}) as gateway,
        started_runtime(runtime_root, confinement="seatbelt") as runtime,
    ):
        report = await runtime.invoke(
            gateway=gateway,
            artifact=artifact,
            input_data={
                "secret_path": str(secret),
                "outside_path": str(tmp_path / "outside.txt"),
            },
        )
    assert report["status"] == "completed", report
    output = report["output_data"]
    assert output["read_outside"] == "denied"
    assert output["wrote_outside"] == "denied"
    assert output["wrote_home"] == "allowed"
    assert not (tmp_path / "outside.txt").exists()
