"""A named service is one process: a second under the same name is refused.

The runtime and the registry are both stood in for by the test's own objects,
handed in rather than patched: the registry through the constructor, the
runtime through the one method that builds it.
"""

from __future__ import annotations

import asyncio
from uuid import UUID, uuid4

import pytest

from app.core.config import settings
from app.modules.workspace.config import workspace_settings
from app.modules.workspace.domain.machine_errors import MachineConflict
from app.modules.workspace.services.local_sandbox_client import LocalProcessRef
from app.modules.workspace.services.machine_processes import (
    MachineProcesses,
    ProcessRecord,
    StartProcess,
)
from sandbox_runtime.protocol import ProcessState

MACHINE = uuid4()


class _Registry:
    def __init__(self) -> None:
        self.records: dict[str, ProcessRecord] = {}
        # The start claim, as Redis's SET NX holds it: one holder per name.
        self.claims: dict[str, str] = {}

    async def put(self, machine_id: UUID, record: ProcessRecord) -> None:
        self.records[record.process_id] = record

    async def get(self, machine_id: UUID, process_id: str) -> ProcessRecord | None:
        return self.records.get(process_id)

    async def all(self, machine_id: UUID) -> list[ProcessRecord]:
        return list(self.records.values())

    async def drop(self, machine_id: UUID, process_ids: list[str]) -> None:
        for process_id in process_ids:
            self.records.pop(process_id, None)

    async def claim_start(self, machine_id: UUID, name: str, token: str) -> bool:
        if name in self.claims:
            return False
        self.claims[name] = token
        return True

    async def release_start(self, machine_id: UUID, name: str, token: str) -> None:
        if self.claims.get(name) == token:
            del self.claims[name]


class _Runtime:
    def __init__(self) -> None:
        self.states: dict[UUID, ProcessState] = {}
        #: Set to make a start wait, the way a real start waits on its machine.
        self.gate: asyncio.Event | None = None
        #: What the last process was started with.
        self.environment: dict[str, str] = {}

    async def start_process(
        self, kind, machine_id, *, operation_id, environment=(), **_
    ) -> None:
        if self.gate is not None:
            await self.gate.wait()
        self.environment = {item.name: item.value for item in environment}
        self.states[operation_id] = ProcessState.RUNNING

    async def list_processes(self, kind, machine_id) -> tuple[LocalProcessRef, ...]:
        return tuple(
            LocalProcessRef(
                operation_id=operation_id,
                state=state,
                exit_code=0 if state is ProcessState.SUCCEEDED else None,
            )
            for operation_id, state in self.states.items()
        )


class _Services:
    """The durable service definitions, in memory."""

    def __init__(self) -> None:
        self.recorded: dict[str, dict[str, object]] = {}
        self.stopped_ids: list[str] = []

    async def record(self, machine_id: UUID, *, name: str, **values: object) -> None:
        self.recorded[name] = values

    async def stopped(self, machine_id: UUID, process_id: str) -> None:
        self.stopped_ids.append(process_id)

    async def others_kept(self, machine_id: UUID, name: str) -> int:
        return len([kept for kept in self.recorded if kept != name])


class _Processes(MachineProcesses):
    def __init__(self) -> None:
        self.store = _Services()
        super().__init__(registry=_Registry(), services=self.store)  # type: ignore[arg-type]
        self.runtime = _Runtime()

    def _client(self):
        return self.runtime


def _service(name: str = "web") -> StartProcess:
    return StartProcess(command="npm run dev", cwd="/home/user/lemma", service=name)


async def test_a_second_service_by_the_same_name_is_refused_while_the_first_runs():
    processes = _Processes()
    first = await processes.start_process(MACHINE, _service(), base_env={})

    with pytest.raises(MachineConflict) as refused:
        await processes.start_process(MACHINE, _service(), base_env={})

    assert refused.value.code == "MACHINE_SERVICE_RUNNING"
    assert first.process_id in str(refused.value)


async def test_another_name_or_a_finished_service_does_not_count():
    processes = _Processes()
    first = await processes.start_process(MACHINE, _service(), base_env={})
    await processes.start_process(MACHINE, _service("api"), base_env={})

    processes.runtime.states[UUID(first.process_id)] = ProcessState.SUCCEEDED
    again = await processes.start_process(MACHINE, _service(), base_env={})

    assert again.service == "web"


async def test_a_plain_process_is_never_held_to_a_name():
    processes = _Processes()
    plain = StartProcess(command="sleep 60", cwd="/home/user/lemma")
    await processes.start_process(MACHINE, plain, base_env={})
    await processes.start_process(MACHINE, plain, base_env={})


async def test_two_concurrent_starts_of_one_name_run_one_service():
    """Each start used to find none running and both ran: the check and the
    record were two steps with the start between them."""
    processes = _Processes()
    processes.runtime.gate = asyncio.Event()

    first = asyncio.create_task(
        processes.start_process(MACHINE, _service(), base_env={})
    )
    await asyncio.sleep(0)
    with pytest.raises(MachineConflict) as refused:
        await processes.start_process(MACHINE, _service(), base_env={})
    processes.runtime.gate.set()
    await first

    assert refused.value.code == "MACHINE_SERVICE_RUNNING"
    assert len(processes.runtime.states) == 1


async def test_the_name_is_free_again_once_a_start_fails():
    processes = _Processes()

    async def refuse(kind, machine_id, **_):
        raise OSError("the machine did not answer")

    processes.runtime.start_process = refuse  # type: ignore[method-assign]
    with pytest.raises(OSError):
        await processes.start_process(MACHINE, _service(), base_env={})

    del processes.runtime.start_process
    started = await processes.start_process(MACHINE, _service(), base_env={})
    assert started.service == "web"


async def test_a_service_past_the_limit_is_refused_not_dropped():
    from app.modules.workspace.services.machine_services import MAX_SERVICES

    processes = _Processes()
    for index in range(MAX_SERVICES):
        processes.store.recorded[f"svc-{index}"] = {}

    with pytest.raises(MachineConflict) as refused:
        await processes.start_process(MACHINE, _service("one-too-many"), base_env={})

    assert refused.value.code == "MACHINE_SERVICE_LIMIT"
    assert processes.runtime.states == {}
    # A name already kept is a restart of it, not a new one.
    again = await processes.start_process(MACHINE, _service("svc-0"), base_env={})
    assert again.service == "svc-0"


async def test_a_host_service_is_stopped_on_the_mac_it_was_started_on():
    """A later run of the conversation may pick another Mac; the stop still
    goes to the one the service runs on, and only a stop that happened marks
    it stopped."""
    from app.modules.workspace.domain.host_execution import (
        RunHostPin,
        host_sandbox_id,
        pinned_host_for,
        run_pinned_host,
    )

    machine = host_sandbox_id(uuid4())
    first_mac, later_mac = uuid4(), uuid4()
    processes = _Processes()
    terminated_on: list[object] = []

    async def terminate(_kind, machine_id, _process, **_):
        pin = pinned_host_for(machine_id)
        terminated_on.append(pin.host_id if pin else None)
        if processes.runtime.gate is not None:
            raise RuntimeError("the Mac did not answer")

    processes.runtime.terminate_process = terminate  # type: ignore[attr-defined]

    with run_pinned_host(RunHostPin(sandbox_id=machine, host_id=first_mac, root="/r")):
        started = await processes.start_process(machine, _service(), base_env={})
    assert started.host_id == str(first_mac)

    processes.runtime.gate = asyncio.Event()  # the Mac fails to answer
    with run_pinned_host(RunHostPin(sandbox_id=machine, host_id=later_mac, root="/r")):
        with pytest.raises(RuntimeError):
            await processes.kill(machine, started.process_id)
        assert processes.store.stopped_ids == [], "not stopped, so not recorded"
        processes.runtime.gate = None
        await processes.kill(machine, started.process_id)
    assert terminated_on == [first_mac, first_mac]
    assert processes.store.stopped_ids == [started.process_id]


IN_THE_VM = "http://host.lemma.internal:8711"
ON_THE_MAC = "http://127.0.0.1:8711"


async def _address_given() -> str:
    processes = _Processes()
    await processes.start_process(
        MACHINE, _service(), base_env={"LEMMA_BASE_URL": IN_THE_VM, "LEMMA_TOKEN": "t"}
    )
    assert processes.runtime.environment["LEMMA_TOKEN"] == "t"
    return processes.runtime.environment["LEMMA_BASE_URL"]


async def test_a_process_on_the_mac_is_given_an_address_the_mac_can_reach(monkeypatch):
    """The callback address is one only the VM's containers resolve, so a
    program holding a good token could not reach Lemma with it."""
    monkeypatch.setattr(workspace_settings, "provider", "lemma_local")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", False)
    monkeypatch.setattr(settings, "cli_api_url", "http://127.0.0.1:8711")

    assert await _address_given() == ON_THE_MAC


async def test_a_process_in_the_vm_keeps_the_vms_address(monkeypatch):
    monkeypatch.setattr(workspace_settings, "provider", "lemma_local")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", True)

    assert await _address_given() == IN_THE_VM
