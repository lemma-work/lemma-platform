"""A pod's function runtime as a real process on this machine.

Two lanes. Unconfined, everywhere: the provider starts the runtime, the runtime
fetches an artifact from the gateway and runs it, the runtime gets none of the
backend's environment, and release stops it. Under Seatbelt, on macOS only
(``local_host``): the same run, and the profile's denials -- a file outside the
pod's folder is unreadable and unwritable, the pod's own folder is writable.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

import httpx
import pytest

from sandbox_runtime.function.runner import HOST_GRACEFUL_SHUTDOWN_SECONDS
from sandbox_runtime.function.runtime_models import LINUX_RUNTIME_ABI

from app.modules.workspace.domain.sandbox import SandboxKind
from app.modules.workspace.process_output import has_stopped
from app.modules.workspace.providers.base import ProcessDescriptor
from app.modules.workspace.providers.host_function_launch import SANDBOX_EXEC
from app.modules.workspace.providers.host_routing import HostRoutingProvider
from app.modules.workspace.tests.unit.host_function_harness import (
    PROBE_CODE,
    SLEEP_CODE,
    artifact_gateway,
    build_artifact,
    spec_for,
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


class _Fabric:
    """The deployment's own provider, which no host function call reaches."""

    name = "docker"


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


async def _until(condition, *, seconds: float = 15.0) -> None:
    deadline = asyncio.get_running_loop().time() + seconds
    while not await condition():
        assert asyncio.get_running_loop().time() < deadline, "never happened"
        await asyncio.sleep(0.05)


def _soon() -> datetime:
    return datetime.now(timezone.utc) + timedelta(seconds=10)


async def test_a_run_in_flight_keeps_the_runtime_busy_for_the_idle_sweep(
    runtime_root: Path, tmp_path: Path
) -> None:
    """The sweep asks ``list_processes`` through the routing provider before
    it releases an idle sandbox. A host runtime answers with each run it
    still has, so a long run is never stopped underneath, and with nothing
    once it settles, so an idle runtime is released."""
    artifact = build_artifact(SLEEP_CODE, tmp_path / "build")
    async with (
        artifact_gateway({artifact.revision_hash: artifact.content}) as gateway,
        started_runtime(runtime_root, confinement="none") as runtime,
    ):
        routing = HostRoutingProvider(_Fabric(), functions=runtime.provider)

        async def listed() -> tuple[ProcessDescriptor, ...]:
            return await routing.list_processes(runtime.instance, deadline_at=_soon())

        assert await listed() == ()
        run = asyncio.create_task(
            runtime.invoke(
                gateway=gateway, artifact=artifact, input_data={"seconds": 2}
            )
        )

        async def running() -> bool:
            return bool(await listed())

        await _until(running)
        (process,) = await listed()
        assert not has_stopped(process)
        UUID(process.process_id)

        report = await run
        assert report["status"] == "completed", report
        assert await listed() == ()


async def test_a_runtime_told_to_stop_mid_run_stops_within_its_grace(
    runtime_root: Path, tmp_path: Path
) -> None:
    """When the backend dies its pipe closes and nobody is left to signal the
    runtime's group, so the runtime has to stop by itself -- not after the
    synchronous run it is serving, which may be hours."""
    artifact = build_artifact(SLEEP_CODE, tmp_path / "build")
    async with (
        artifact_gateway({artifact.revision_hash: artifact.content}) as gateway,
        started_runtime(runtime_root, confinement="none") as runtime,
    ):
        run = asyncio.create_task(
            runtime.invoke(
                gateway=gateway, artifact=artifact, input_data={"seconds": 120}
            )
        )

        async def running() -> bool:
            return bool(
                await runtime.provider.list_processes(
                    runtime.instance, deadline_at=_soon()
                )
            )

        await _until(running)
        process = runtime.provider._runtimes[runtime.instance.name].process
        assert process.stdin is not None
        process.stdin.close()
        await asyncio.wait_for(
            process.wait(), timeout=HOST_GRACEFUL_SHUTDOWN_SECONDS + 8
        )
        await asyncio.gather(run, return_exceptions=True)


async def test_the_backend_never_writes_through_a_link_the_function_planted(
    runtime_root: Path, tmp_path: Path
) -> None:
    """The pod's folder is the function's to write, ``runtime.log`` included,
    and the backend opens that log unconfined. A symlink or a hard link left
    there must be replaced, never followed: the runtime's output, which the
    function controls, would otherwise land in a file outside the sandbox."""
    outside = tmp_path / "profile"
    outside.write_text("untouched\n")
    dangling = tmp_path / "LaunchAgent.plist"
    async with started_runtime(runtime_root, confinement="none") as runtime:
        await runtime.provider.release(
            runtime.instance, kind=SandboxKind.FUNCTION, deadline_at=_soon()
        )
        log = runtime.root / "runtime.log"
        for planted in ("symlink", "dangling", "hardlink"):
            log.unlink()
            if planted == "symlink":
                log.symlink_to(outside)
            elif planted == "dangling":
                log.symlink_to(dangling)
            else:
                os.link(outside, log)
            spec = spec_for(runtime.sandbox_id, epoch=2)
            instance = await runtime.provider.create(spec)
            await runtime.provider.wait_ready(
                instance, kind=SandboxKind.FUNCTION, deadline_at=_soon()
            )
            await runtime.provider.release(
                instance, kind=SandboxKind.FUNCTION, deadline_at=_soon()
            )
            assert not log.is_symlink(), planted
            assert log.stat().st_nlink == 1, planted
            assert outside.read_text() == "untouched\n", planted
            assert not dangling.exists(), planted


async def test_destroying_an_old_epoch_keeps_the_folder_its_replacement_runs_in(
    runtime_root: Path,
) -> None:
    """The pod's folder has no epoch in it. Destroying a superseded epoch must
    not remove what the running one uses; destroying the last one does."""
    async with started_runtime(runtime_root, confinement="none") as runtime:
        provider = runtime.provider
        replacement = await provider.create(spec_for(runtime.sandbox_id, epoch=2))
        await provider.wait_ready(
            replacement, kind=SandboxKind.FUNCTION, deadline_at=_soon()
        )

        await provider.destroy(runtime.instance.name, deadline_at=_soon())

        assert (runtime.root / "home").is_dir()
        assert await provider.inspect(replacement.name, deadline_at=_soon())

        await provider.destroy(replacement.name, deadline_at=_soon())
        assert not runtime.root.exists()


async def test_a_destroy_still_stopping_cannot_remove_a_new_epochs_folder(
    runtime_root: Path,
) -> None:
    """The service commits the destroy, then provisions the next epoch without
    waiting for the old one to stop. The new epoch's start waits for the
    destroy to finish, so the removal never lands under a running runtime."""
    async with started_runtime(runtime_root, confinement="none") as runtime:
        provider = runtime.provider
        stop = provider._stop
        stopping = asyncio.Event()
        let_it_stop = asyncio.Event()

        async def slow_stop(target) -> None:
            stopping.set()
            await let_it_stop.wait()
            await stop(target)

        provider._stop = slow_stop  # type: ignore[method-assign]
        destroy = asyncio.create_task(
            provider.destroy(runtime.instance.name, deadline_at=_soon())
        )
        try:
            await stopping.wait()
            create = asyncio.create_task(
                provider.create(spec_for(runtime.sandbox_id, epoch=2))
            )
            await asyncio.sleep(0.2)
            started_early = create.done()
        finally:
            let_it_stop.set()
        await destroy
        replacement = await create
        assert not started_early, "the new epoch started while the old was stopping"
        await provider.wait_ready(
            replacement, kind=SandboxKind.FUNCTION, deadline_at=_soon()
        )
        assert (runtime.root / "home").is_dir()
