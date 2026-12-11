"""A pod's function runtime as a real process on this machine.

Two lanes. Unconfined, everywhere: the provider starts the runtime, the runtime
fetches an artifact from the gateway and runs it, the runtime gets none of the
backend's environment, and release stops it. Under Seatbelt, on macOS only
(``local_host``): the same run, and the profile's denials -- a file outside the
pod's folder is unreadable and unwritable, the pod's own folder is writable.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import sys
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
import pytest

from sandbox_runtime.function.runner import HOST_GRACEFUL_SHUTDOWN_SECONDS
from sandbox_runtime.function.runtime_models import LINUX_RUNTIME_ABI

from app.modules.test_support.e2e.waiters import eventually
from app.modules.workspace.domain.host_functions import host_function_sandbox_id
from app.modules.workspace.domain.sandbox import SandboxKind
from app.modules.workspace.process_output import has_stopped
from app.modules.workspace.providers.base import ProcessDescriptor, ProviderNotReady
from app.modules.workspace.providers.host_function import _log_tail
from app.modules.workspace.providers.host_function_launch import SANDBOX_EXEC
from app.modules.workspace.providers.host_routing import HostRoutingProvider
from app.modules.workspace.tests.unit.host_function_harness import (
    PROBE_CODE,
    REDIRECT_CODE,
    SLEEP_CODE,
    WAIT_CODE,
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


def _gateway_port(gateway: str) -> tuple[int, ...]:
    """The stand-in gateway's loopback port: under Seatbelt the only loopback
    port the runtime reaches, and how its artifact arrives."""
    port = urlsplit(gateway).port
    assert port is not None
    return (port,)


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
    assert "runs only where it was built" in report["error"]["message"]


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
        started_runtime(
            runtime_root, confinement="seatbelt", gateway_ports=_gateway_port(gateway)
        ) as runtime,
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
    await _first(condition, seconds=seconds)


async def _first(probe, *, seconds: float = 15.0):
    """The first truthy answer ``probe`` gives -- the one that ended the wait."""
    deadline = asyncio.get_running_loop().time() + seconds
    while not (answer := await probe()):
        assert asyncio.get_running_loop().time() < deadline, "never happened"
        await asyncio.sleep(0.05)
    return answer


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

        (process,) = await _first(listed)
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
    events: list[str] = []
    stopping = asyncio.Event()
    let_it_stop = asyncio.Event()

    async def observe(what: str, sandbox_id: UUID) -> None:
        events.append(what)
        if what == "stop" and not let_it_stop.is_set():
            stopping.set()
            await let_it_stop.wait()

    async with started_runtime(
        runtime_root, confinement="none", observe=observe
    ) as runtime:
        provider = runtime.provider
        events.clear()
        destroy = asyncio.create_task(
            provider.destroy(runtime.instance.name, deadline_at=_soon())
        )
        try:
            await stopping.wait()
            create = asyncio.create_task(
                provider.create(spec_for(runtime.sandbox_id, epoch=2))
            )
            # One turn of the loop runs the create's first step. Uncontended,
            # nothing in it yields before the start is announced, so by now
            # ``events`` says whether it waited for the lock.
            await asyncio.sleep(0)
            started_early = "start" in events
        finally:
            let_it_stop.set()
        await destroy
        replacement = await create
        assert not started_early, "the new epoch started while the old was stopping"
        assert events == ["stop", "start"]
        await provider.wait_ready(
            replacement, kind=SandboxKind.FUNCTION, deadline_at=_soon()
        )
        assert (runtime.root / "home").is_dir()


@_SEATBELT
@pytest.mark.local_host
async def test_a_confined_function_cannot_move_its_pods_folder(
    runtime_root: Path, tmp_path: Path
) -> None:
    """Moving the folder is the first step of putting a link to anywhere in
    its place, which the next launch would hand to the runtime as its own."""
    artifact = build_artifact(REDIRECT_CODE, tmp_path / "build")
    async with (
        artifact_gateway({artifact.revision_hash: artifact.content}) as gateway,
        started_runtime(
            runtime_root, confinement="seatbelt", gateway_ports=_gateway_port(gateway)
        ) as runtime,
    ):
        report = await runtime.invoke(gateway=gateway, artifact=artifact, input_data={})
        assert runtime.root.is_dir() and not runtime.root.is_symlink()
    assert report["status"] == "completed", report
    assert report["output_data"] == {"moved_root": "denied", "wrote_in_root": "allowed"}


@_SEATBELT
@pytest.mark.local_host
async def test_a_runtime_launched_before_the_browsers_ports_moved_is_not_reused(
    runtime_root: Path,
) -> None:
    """Its profile refuses the agent's browser's ports as they were at launch.
    Once an Agent Host restart moves them, it could reach Chrome on the new
    port, so neither the warm path (``inspect``) nor ``create`` hands it out:
    it is stopped, and the next one is launched refusing the new ports."""
    browser = {"ports": frozenset({9333, 9334})}
    async with started_runtime(
        runtime_root, confinement="seatbelt", refused_ports=lambda: browser["ports"]
    ) as runtime:
        provider = runtime.provider
        name = runtime.instance.name
        first = provider._runtimes[name]
        assert first.refused_ports == {9333, 9334}
        assert await provider.inspect(name, deadline_at=_soon()) is not None

        browser["ports"] = frozenset({9333, 9444})
        assert await provider.inspect(name, deadline_at=_soon()) is None
        assert not first.running

        replacement = await provider.create(spec_for(runtime.sandbox_id, epoch=1))
        await provider.wait_ready(
            replacement, kind=SandboxKind.FUNCTION, deadline_at=_soon()
        )
        second = provider._runtimes[name]
        assert second is not first
        assert second.refused_ports == {9333, 9444}

        # `create` checks too, for a caller that goes straight to it.
        browser["ports"] = frozenset({9555})
        await provider.create(spec_for(runtime.sandbox_id, epoch=1))
        assert not second.running
        assert provider._runtimes[name].refused_ports == {9555}


def _running_of(runtimes: list[Any]) -> Callable[[], Awaitable[list[bool]]]:
    async def running() -> list[bool]:
        return [runtime.running for runtime in runtimes]

    return running


@_SEATBELT
@pytest.mark.local_host
async def test_every_runtime_whose_ports_moved_is_stopped_together(
    runtime_root: Path,
) -> None:
    """Stale runtimes are stopped all at once, not one after another: slow
    stops must not add up past the Agent Host's handover on the new ports.
    Each stop waits for the other to begin, which only stops made together
    can both do."""
    browser = {"ports": frozenset({9333, 9334})}
    stopping: list[UUID] = []
    both_stopping = asyncio.Event()
    saw_the_other: list[bool] = []

    async def observe(event: str, sandbox_id: UUID) -> None:
        if event != "stop":
            return
        stopping.append(sandbox_id)
        if len(stopping) == 2:
            both_stopping.set()
        try:
            await asyncio.wait_for(both_stopping.wait(), timeout=10)
        except TimeoutError:
            saw_the_other.append(False)
        else:
            saw_the_other.append(True)

    async with started_runtime(
        runtime_root,
        confinement="seatbelt",
        refused_ports=lambda: browser["ports"],
        observe=observe,
        ports_poll_seconds=0.05,
    ) as runtime:
        provider = runtime.provider
        other = host_function_sandbox_id(uuid4())
        await provider.create(spec_for(other, epoch=1))
        stale = list(provider._runtimes.values())
        assert len(stale) == 2

        browser["ports"] = frozenset({9333, 9444})
        await eventually(
            label="both stale runtimes stopped",
            probe=_running_of(stale),
            done=lambda running: not any(running),
            timeout_seconds=15,
        )
        assert saw_the_other == [True, True], "stopped one after another"


@_SEATBELT
@pytest.mark.local_host
async def test_a_replacement_waits_for_the_runtime_whose_ports_moved_to_exit(
    runtime_root: Path,
) -> None:
    """``inspect`` stops a runtime whose ports moved under the lock ``create``
    takes: a ``create`` arriving mid-stop waits, so the old runtime -- which
    refuses only the old ports -- has exited before its replacement starts."""
    browser = {"ports": frozenset({9333, 9334})}
    tracked: dict[str, object] = {}
    old_running_at_replacement: list[bool] = []

    async def observe(event: str, sandbox_id: UUID) -> None:
        first = tracked.get("first")
        if first is None:
            return
        if event == "stop" and "create" not in tracked:
            tracked["create"] = asyncio.create_task(
                provider.create(spec_for(sandbox_id, epoch=1))
            )
            # Until the competing `create` is queued on the sandbox's lock --
            # or, were it not held, has got as far as starting a runtime.
            lock = provider._lock(sandbox_id)

            async def where_create_is() -> bool:
                return bool(old_running_at_replacement) or bool(lock._waiters)

            await eventually(
                label="the competing create queued or starting",
                probe=where_create_is,
                done=bool,
                timeout_seconds=10,
            )
        if event == "start":
            old_running_at_replacement.append(first.running)

    async with started_runtime(
        runtime_root,
        confinement="seatbelt",
        refused_ports=lambda: browser["ports"],
        observe=observe,
        ports_poll_seconds=3600,
    ) as runtime:
        provider = runtime.provider
        tracked["first"] = provider._runtimes[runtime.instance.name]
        browser["ports"] = frozenset({9333, 9444})
        assert (
            await provider.inspect(runtime.instance.name, deadline_at=_soon()) is None
        )
        await tracked["create"]
        assert old_running_at_replacement == [False]


@_SEATBELT
@pytest.mark.local_host
async def test_a_sandbox_held_elsewhere_does_not_delay_the_ports_watch(
    runtime_root: Path,
) -> None:
    """The watch waits on no sandbox lock: one held by a slow call elsewhere
    -- a create, a destroy -- cannot keep a stale runtime alive past the
    Agent Host's handover."""
    browser = {"ports": frozenset({9333, 9334})}
    async with started_runtime(
        runtime_root,
        confinement="seatbelt",
        refused_ports=lambda: browser["ports"],
        ports_poll_seconds=0.05,
    ) as runtime:
        provider = runtime.provider
        first = provider._runtimes[runtime.instance.name]
        async with provider._lock(runtime.sandbox_id):
            browser["ports"] = frozenset({9333, 9444})
            await eventually(
                label="the stale runtime stopped while its lock is held",
                probe=_running_of([first]),
                done=lambda running: not any(running),
                timeout_seconds=15,
            )


@_SEATBELT
@pytest.mark.local_host
async def test_a_replacement_waits_for_a_runtime_retired_by_a_drain(
    runtime_root: Path,
) -> None:
    """``inspect`` retires a runtime whose earlier drain went unanswered once
    it takes the drain; a ``create`` arriving meanwhile waits for it to exit
    rather than starting alongside it."""
    tracked: dict[str, Any] = {}
    old_running_at_replacement: list[bool] = []

    async def observe(event: str, sandbox_id: UUID) -> None:
        first = tracked.get("first")
        if first is None:
            return
        if event == "stop" and "create" not in tracked:
            tracked["create"] = asyncio.create_task(
                provider.create(spec_for(sandbox_id, epoch=1))
            )
            lock = provider._lock(sandbox_id)

            async def where_create_is() -> bool:
                return bool(old_running_at_replacement) or lock.locked()

            await eventually(
                label="the competing create inside its lock",
                probe=where_create_is,
                done=bool,
                timeout_seconds=10,
            )
        if event == "start":
            old_running_at_replacement.append(first.running)

    async with started_runtime(
        runtime_root, confinement="seatbelt", observe=observe
    ) as runtime:
        provider = runtime.provider
        first = provider._runtimes[runtime.instance.name]
        tracked["first"] = first
        first.drain_unknown = True
        assert (
            await provider.inspect(runtime.instance.name, deadline_at=_soon()) is None
        )
        await tracked["create"]
        assert old_running_at_replacement == [False]


@_SEATBELT
@pytest.mark.local_host
async def test_a_runtime_nobody_asks_about_is_stopped_when_the_ports_move(
    runtime_root: Path,
) -> None:
    """A dispatch can reach a runtime without ``inspect`` or ``create`` --
    through the function module's cached endpoint, or the sandbox service's
    cached handle -- so the provider does not wait to be asked: a runtime
    whose browser ports moved is stopped on its own, and the cached endpoint
    then refuses the connection and is dropped."""
    browser = {"ports": frozenset({9333, 9334})}
    async with started_runtime(
        runtime_root,
        confinement="seatbelt",
        refused_ports=lambda: browser["ports"],
        ports_poll_seconds=0.05,
    ) as runtime:
        first = runtime.provider._runtimes[runtime.instance.name]
        assert first.running

        browser["ports"] = frozenset({9333, 9444})
        await eventually(
            label="the runtime nobody asked about stopped",
            probe=_running_of([first]),
            done=lambda running: not any(running),
            timeout_seconds=15,
        )
        assert runtime.instance.name not in runtime.provider._runtimes


async def test_a_link_in_place_of_the_pods_folder_is_replaced_not_followed(
    runtime_root: Path, tmp_path: Path
) -> None:
    """Whatever the profile allows, the unconfined backend makes the pod's
    folders and opens its log: a link where any of them should be is removed,
    and nothing is created or deleted at its target."""
    elsewhere = tmp_path / "LaunchAgents"
    elsewhere.mkdir()
    (elsewhere / "keep.plist").write_text("untouched")
    async with started_runtime(runtime_root, confinement="none") as runtime:
        provider = runtime.provider
        await provider.release(
            runtime.instance, kind=SandboxKind.FUNCTION, deadline_at=_soon()
        )
        shutil.rmtree(runtime.root)
        runtime.root.symlink_to(elsewhere, target_is_directory=True)

        instance = await provider.create(spec_for(runtime.sandbox_id, epoch=2))
        await provider.wait_ready(
            instance, kind=SandboxKind.FUNCTION, deadline_at=_soon()
        )
        assert not runtime.root.is_symlink()
        assert (runtime.root / "home").is_dir()
        await provider.release(instance, kind=SandboxKind.FUNCTION, deadline_at=_soon())

        (runtime.root / "runs").rmdir()
        (runtime.root / "runs").symlink_to(elsewhere, target_is_directory=True)
        instance = await provider.create(spec_for(runtime.sandbox_id, epoch=3))
        await provider.wait_ready(
            instance, kind=SandboxKind.FUNCTION, deadline_at=_soon()
        )
        assert not (runtime.root / "runs").is_symlink()
    assert sorted(path.name for path in elsewhere.iterdir()) == ["keep.plist"]
    assert (elsewhere / "keep.plist").read_text() == "untouched"


async def test_an_idle_release_leaves_a_runtime_that_took_work_running(
    runtime_root: Path, tmp_path: Path
) -> None:
    """The sweep's "idle" is a snapshot; a run admitted after it must not be
    stopped underneath. Release drains first and backs off when it finds
    work; once the work is done, it stops the runtime."""
    artifact = build_artifact(WAIT_CODE, tmp_path / "build")
    finished = tmp_path / "finish"
    async with (
        artifact_gateway({artifact.revision_hash: artifact.content}) as gateway,
        started_runtime(runtime_root, confinement="none") as runtime,
    ):
        provider = runtime.provider
        run = asyncio.create_task(
            runtime.invoke(
                gateway=gateway, artifact=artifact, input_data={"until": str(finished)}
            )
        )

        async def listed() -> tuple[ProcessDescriptor, ...]:
            return await provider.list_processes(runtime.instance, deadline_at=_soon())

        try:
            # Held until ``finished`` exists: busy through the whole assertion.
            await _first(listed)
            with pytest.raises(ProviderNotReady):
                await provider.release(
                    runtime.instance, kind=SandboxKind.FUNCTION, deadline_at=_soon()
                )
        finally:
            finished.touch()
        assert (await run)["status"] == "completed"

        await provider.release(
            runtime.instance, kind=SandboxKind.FUNCTION, deadline_at=_soon()
        )
        assert (
            await provider.inspect(runtime.instance.name, deadline_at=_soon()) is None
        )


class _FirstDrainAnswerLost(httpx.AsyncBaseTransport):
    """Delivers every drain, and loses the first one's answer: the runtime
    drained, and the backend never heard."""

    def __init__(self) -> None:
        self.lost = False

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        async with httpx.AsyncHTTPTransport() as real:
            response = await real.handle_async_request(request)
            content = await response.aread()
        if not self.lost:
            self.lost = True
            raise httpx.ReadTimeout("the answer was lost", request=request)
        return httpx.Response(response.status_code, content=content, request=request)


async def test_a_runtime_whose_drain_went_unanswered_is_not_handed_out(
    runtime_root: Path,
) -> None:
    """A drained runtime turns every run away. When the backend never heard
    that it drained, the next ensure must not reuse it: ``inspect`` asks
    again and stops the one that did, so a fresh one starts."""
    lossy = _FirstDrainAnswerLost()
    async with started_runtime(
        runtime_root, confinement="none", transport=lossy
    ) as runtime:
        provider = runtime.provider
        endpoint = await provider.reach_port(
            runtime.instance, port=8090, deadline_at=_soon()
        )
        with pytest.raises(ProviderNotReady):
            await provider.release(
                runtime.instance, kind=SandboxKind.FUNCTION, deadline_at=_soon()
            )
        assert lossy.lost

        assert (
            await provider.inspect(runtime.instance.name, deadline_at=_soon()) is None
        )
        with pytest.raises(httpx.TransportError):
            async with httpx.AsyncClient(trust_env=False) as client:
                await client.get(f"{endpoint.url}/healthz")


class _LateBusyThenLostDrained(httpx.AsyncBaseTransport):
    """The first drain reaches a busy runtime and its 409 is held back; the
    second, sent once the runtime is idle, drains it and its 200 is lost."""

    def __init__(self) -> None:
        self.calls = 0
        self.second_sent = asyncio.Event()
        self.first_answered = asyncio.Event()
        self.deliver_first = asyncio.Event()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        call = self.calls
        if call == 2:
            self.second_sent.set()
        async with httpx.AsyncHTTPTransport() as real:
            response = await real.handle_async_request(request)
            content = await response.aread()
        if call == 1:
            assert response.status_code == 409, "the runtime was not busy"
            self.first_answered.set()
            await self.deliver_first.wait()
        elif call == 2:
            raise httpx.ReadTimeout("the answer was lost", request=request)
        return httpx.Response(response.status_code, content=content, request=request)


async def test_a_late_busy_answer_never_hides_a_drain_that_went_unanswered(
    runtime_root: Path, tmp_path: Path
) -> None:
    """Overlapping drains: a 409 from while the runtime was busy, arriving
    after a later drain took effect and lost its 200, must not clear the mark
    -- the runtime is draining and must not be handed out. Drains on one
    runtime go one at a time, so the later one is asked after the 409."""
    artifact = build_artifact(WAIT_CODE, tmp_path / "build")
    finished = tmp_path / "finish"
    wire = _LateBusyThenLostDrained()
    async with (
        artifact_gateway({artifact.revision_hash: artifact.content}) as gateway,
        started_runtime(runtime_root, confinement="none", transport=wire) as runtime,
    ):
        provider = runtime.provider
        run = asyncio.create_task(
            runtime.invoke(
                gateway=gateway, artifact=artifact, input_data={"until": str(finished)}
            )
        )

        async def listed() -> tuple[ProcessDescriptor, ...]:
            return await provider.list_processes(runtime.instance, deadline_at=_soon())

        def release() -> asyncio.Task[None]:
            return asyncio.create_task(
                provider.release(
                    runtime.instance, kind=SandboxKind.FUNCTION, deadline_at=_soon()
                )
            )

        try:
            await _first(listed)
            busy = release()
            # The runtime has answered the first drain busy before the run ends.
            # Raced against the drain itself, and bounded: a drain that fails
            # before answering would otherwise hold this until pytest's timeout.
            answered = asyncio.create_task(wire.first_answered.wait())
            await asyncio.wait(
                {answered, busy}, timeout=30, return_when=asyncio.FIRST_COMPLETED
            )
            if not wire.first_answered.is_set():
                answered.cancel()
                if busy.done():
                    busy.result()
                pytest.fail("the first drain was never answered")
        finally:
            finished.touch()
        assert (await run)["status"] == "completed"
        idle = release()
        # Unserialized, the second drain goes out now; serialized, it waits
        # for the first answer, and this wait only gives it the chance.
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(wire.second_sent.wait(), 1.0)
        wire.deliver_first.set()
        with pytest.raises(ProviderNotReady):
            await busy
        with pytest.raises(ProviderNotReady):
            await idle

        assert (
            await provider.inspect(runtime.instance.name, deadline_at=_soon()) is None
        )


async def test_a_fresh_install_makes_the_runtimes_folder(runtime_root: Path) -> None:
    """Nothing makes the configured folder ahead of the first runtime."""
    fresh = runtime_root / "data" / "function-runtimes"
    async with started_runtime(fresh, confinement="none") as runtime:
        assert (runtime.root / "home").is_dir()


async def test_reading_the_log_never_waits_on_a_planted_fifo(tmp_path: Path) -> None:
    fifo = tmp_path / "runtime.log"
    os.mkfifo(fifo)
    assert await asyncio.wait_for(asyncio.to_thread(_log_tail, fifo), 5) == "no output"
