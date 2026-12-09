"""Lemma Desktop with its Linux sandbox off: nothing reaches for the VM.

Each path that used to ask the bridge for a guest that is not there -- the
service's warm-path inspect, machine routes, the sweeps, health reporting --
now either answers from what it knows or refuses with the one sentence that
says how to turn the sandbox on.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from app import sandbox_health
from app.modules.workspace.api.controllers.machine_failures import (
    machine_call_failed,
)
from app.modules.workspace.config import workspace_settings
from app.modules.workspace.domain.host_execution import (
    host_sandbox_id,
    my_mac_sandbox_id,
)
from app.modules.workspace.domain.linux_sandbox import (
    LINUX_SANDBOX_OFF,
    NO_BROWSER_WITHOUT_LINUX_SANDBOX,
    LinuxSandboxOff,
)
from app.modules.workspace.providers.base import ProviderRejected
from app.modules.workspace.services.linux_sandbox import (
    in_absent_linux_sandbox,
    linux_sandbox_off,
    refuse_without_linux_sandbox,
)
from app.modules.workspace.services.sandbox_describe import inspect_or_refuse
from app.modules.workspace.services.sandbox_service import SandboxService
from sandbox_runtime.errors import SandboxRejected

pytestmark = pytest.mark.unit


@pytest.fixture
def vm_off(monkeypatch):
    monkeypatch.setattr(workspace_settings, "provider", "lemma_local")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", False)


def _deadline() -> datetime:
    return datetime.now(timezone.utc) + timedelta(seconds=5)


# ------------------------------------------------------------- the predicate


def test_only_lemma_local_with_its_vm_off_counts(monkeypatch):
    monkeypatch.setattr(workspace_settings, "provider", "lemma_local")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", True)
    assert not linux_sandbox_off()
    monkeypatch.setattr(workspace_settings, "provider", "docker")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", False)
    assert not linux_sandbox_off()


def test_a_sandbox_on_the_mac_is_never_in_the_absent_vm(vm_off):
    assert in_absent_linux_sandbox(uuid4())
    assert not in_absent_linux_sandbox(host_sandbox_id(uuid4()))
    refuse_without_linux_sandbox(host_sandbox_id(uuid4()))
    with pytest.raises(LinuxSandboxOff):
        refuse_without_linux_sandbox(uuid4())


def test_the_refusal_is_a_definitive_sandbox_error_that_says_where_to_go():
    """A `SandboxRejected`, so every caller that branches on the sandbox
    family -- retry loops, the tools, the machine routes -- treats it as a
    sentence to pass on, not a transport failure to retry or a 500."""
    refusal = LinuxSandboxOff()

    assert isinstance(refusal, SandboxRejected)
    assert str(refusal) == LINUX_SANDBOX_OFF
    assert "Linux sandbox" in LINUX_SANDBOX_OFF
    assert "Settings ›" in LINUX_SANDBOX_OFF


# ------------------------------------------------------------- the service


@dataclass
class _Provider:
    """Counts what would have gone to the bridge."""

    name: str = "lemma_local"
    asked: list[str] = field(default_factory=list)
    refuse_with: Exception | None = None

    async def inspect(self, name: str, *, deadline_at: datetime):
        self.asked.append(name)
        if self.refuse_with is not None:
            raise self.refuse_with
        return

    async def destroy(self, name: str, *, deadline_at: datetime) -> None:
        self.asked.append(f"destroy {name}")


async def test_a_raw_provider_refusal_on_inspect_becomes_a_sandbox_error():
    """It escaped `SandboxService` as a bare `RuntimeError` and became a 500
    that named a transport failure."""
    provider = _Provider(refuse_with=ProviderRejected("guest did not answer"))

    with pytest.raises(SandboxRejected, match="guest did not answer"):
        await inspect_or_refuse(provider, "w-x", _deadline())


class _ReadOnlyUow:
    """A unit of work that may be read -- the ensure asks whether the id is
    My machine, which this Mac would answer for -- and must not be written."""

    def __call__(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc) -> None:
        return None

    @property
    def session(self):
        return self

    async def get(self, _model, _key):
        return None

    async def commit(self) -> None:
        raise AssertionError("a refusal must come before anything is written")


async def test_ensure_and_destroy_refuse_before_anything_is_written(vm_off):
    provider = _Provider()
    service = SandboxService(provider=provider, uow_factory=_ReadOnlyUow())
    sandbox_id = uuid4()

    with pytest.raises(LinuxSandboxOff):
        await service.ensure(sandbox_id)
    with pytest.raises(LinuxSandboxOff):
        await service.destroy(sandbox_id, delete_storage=True)
    assert provider.asked == []


# ------------------------------------------------------------- the HTTP answer


def test_a_machine_route_answers_409_with_the_sentence_not_a_file_error():
    """It used to land on the bare-`SandboxRejected` row: "the machine refused
    that file", for a VM that was simply switched off."""
    failed = machine_call_failed(LinuxSandboxOff())

    assert failed.status_code == 409
    assert failed.code == "MACHINE_LINUX_SANDBOX_OFF"
    assert failed.message == LINUX_SANDBOX_OFF


async def test_a_guest_that_would_not_say_is_unreachable_not_a_file_refusal():
    """Inspect's refusal is a `SandboxRejected` for the ensure loop, but on a
    machine route it is an unreachable machine, not "that file was too large"."""
    provider = _Provider(refuse_with=ProviderRejected("guest did not answer"))
    with pytest.raises(SandboxRejected) as raised:
        await inspect_or_refuse(provider, "w-x", _deadline())

    failed = machine_call_failed(raised.value)
    assert (failed.status_code, failed.code) == (503, "MACHINE_UNREACHABLE")
    assert machine_call_failed(SandboxRejected("too big")).code == (
        "MACHINE_FILE_REJECTED"
    )


def test_the_browser_refusal_keeps_its_own_sentence():
    failed = machine_call_failed(LinuxSandboxOff(NO_BROWSER_WITHOUT_LINUX_SANDBOX))

    assert failed.code == "MACHINE_LINUX_SANDBOX_OFF"
    assert failed.message == NO_BROWSER_WITHOUT_LINUX_SANDBOX


# ------------------------------------------------------------- the sweep


@dataclass
class _Row:
    id: UUID
    last_used_at: datetime | None = None
    owner_id: UUID | None = None


async def test_the_idle_sweep_writes_vm_sandboxes_down_as_released(vm_off, monkeypatch):
    """They filled every batch the sweep took, each one asking the bridge,
    while the Mac's own sandboxes behind them went unswept."""
    from app.modules.workspace.domain.sandbox import SandboxDesiredState
    from app.modules.workspace.services import sandbox_sweeper

    in_vm = _Row(id=uuid4())
    desired: dict[UUID, SandboxDesiredState] = {}
    renewed: set[UUID] = set()

    class _Repository:
        """The rows the sweep reads, and what it writes back."""

        def __init__(self, uow) -> None:
            pass

        async def list_idle(self, *, idle_before, limit):
            return [in_vm]

        async def current_instance(self, sandbox_id):
            return None

        async def set_desired_state(self, sandbox_id, state):
            desired[sandbox_id] = state

        async def release_if_still_idle(self, sandbox_id, *, idle_before):
            if sandbox_id in renewed:
                return False
            desired[sandbox_id] = SandboxDesiredState.RELEASED
            return True

    class _Uow:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def commit(self) -> None:
            pass

    async def never(*_args, **_kwargs):
        raise AssertionError("nothing may be asked of the VM")

    sweeper = sandbox_sweeper.SandboxSweeper(
        service=None, uow_factory=_Uow, release=never, repository=_Repository
    )

    await sweeper.release_idle(idle_after_seconds=60)

    assert desired == {in_vm.id: SandboxDesiredState.RELEASED}


# ------------------------------------------------------------- health


@pytest.fixture
def _restore_capability():
    before = sandbox_health.sandbox_capability()
    yield
    sandbox_health._capability.clear()
    sandbox_health._capability.update(before)


def test_health_says_commands_run_on_the_mac(vm_off, monkeypatch, _restore_capability):
    """Ready, not unavailable: nothing is broken, and only what needs the VM
    says so itself."""
    monkeypatch.setattr(
        "app.modules.workspace.services.provider_factory.build_provider", object
    )

    probed = sandbox_health.probe_sandbox_provider()

    assert probed["status"] == "ready"
    assert "this Mac" in probed["detail"]
    assert "Linux sandbox is off" in probed["detail"]


async def test_a_switched_off_vm_is_not_recorded_as_an_unreachable_one(
    vm_off, monkeypatch, _restore_capability
):
    """A definitive refusal while reconciling marks the fabric unusable -- but
    a VM the person switched off is a setting, not a broken fabric."""
    from app.modules.workspace.services.workspace_directory_ensure import (
        WorkspaceDirectoryEnsureMixin,
    )
    from sandbox_runtime.errors import SandboxUnavailable

    sandbox_health._capability.update({"status": "ready", "detail": "x"})

    class _Ensure(WorkspaceDirectoryEnsureMixin):
        def _get_manager_client(self):
            return self

        async def create_directory(self, *_args, **_kwargs):
            raise SandboxUnavailable("starting", retry_after_ms=1)

        async def get_or_create_sandbox(self, *_args, **_kwargs):
            raise LinuxSandboxOff()

    with pytest.raises(LinuxSandboxOff):
        await _Ensure()._create_workspace_directory_until_ready(
            uuid4(), "/home/user/lemma/c/x", sandbox_info=None, deadline_at=_deadline()
        )

    assert sandbox_health.sandbox_capability()["status"] == "ready"


@pytest.mark.asyncio
async def test_a_runs_machine_brief_says_nothing_rather_than_failing_the_run(
    monkeypatch,
):
    """Building a run's context resolves its machine. With the VM off that
    refused, and every Desktop turn failed before the agent said a word."""
    from uuid import uuid4

    from app.modules.workspace.contracts import agent_machines

    async def refuse(**_kwargs):
        raise LinuxSandboxOff()

    brief = await agent_machines.machine_brief(
        resolve=refuse,
        ref=None,
        user_id=uuid4(),
        pod_id=uuid4(),
        agent_id=None,
        agent_name=None,
        conversation_id=None,
        run_id=None,
    )
    assert brief is None


def test_the_vm_off_check_and_routing_agree_on_every_fabric(vm_off):
    """Whatever routes to the Mac is never refused for the VM being off.

    Both ask `fabric_of`, so a fabric added there (a pod's functions on the
    Mac, say) is exempt from the VM-off refusal the moment it is routed.
    """
    from app.modules.workspace.domain.fabric import SandboxFabric, fabric_of
    from app.modules.workspace.providers.host_routing import HostRoutingProvider

    from app.modules.workspace.domain.host_functions import (
        host_function_sandbox_id,
    )

    default, host, functions = object(), object(), object()
    routing = HostRoutingProvider.__new__(HostRoutingProvider)
    routing.default, routing.host, routing.functions = default, host, functions
    expected = {
        SandboxFabric.DEFAULT: default,
        SandboxFabric.MAC_WORKSPACE: host,
        SandboxFabric.MAC_FUNCTIONS: functions,
    }
    ids = (
        uuid4(),
        host_sandbox_id(uuid4()),
        my_mac_sandbox_id(uuid4()),
        host_function_sandbox_id(uuid4()),
    )
    assert {fabric_of(sandbox_id) for sandbox_id in ids} == set(SandboxFabric)
    for sandbox_id in ids:
        assert routing.for_sandbox(sandbox_id) is expected[fabric_of(sandbox_id)]
        on_mac = routing.for_sandbox(sandbox_id) is not default
        assert on_mac == (fabric_of(sandbox_id) is not SandboxFabric.DEFAULT)
        assert not (on_mac and in_absent_linux_sandbox(sandbox_id))


def _mac_sweep(*, online: bool, renewed: bool = False):
    """A sweep over one Mac sandbox whose op comes back "not connected", and
    one ordinary sandbox behind it."""
    from app.modules.workspace.domain.host_execution import host_sandbox_id
    from app.modules.workspace.domain.sandbox import SandboxDesiredState
    from app.modules.workspace.providers.agent_host import (
        HOST_OFFLINE,
        HostOpRefused,
        sandbox_error,
    )
    from app.modules.workspace.services import sandbox_sweeper

    on_mac = _Row(id=host_sandbox_id(uuid4()), owner_id=uuid4())
    behind = _Row(id=uuid4())
    desired: dict[UUID, SandboxDesiredState] = {}
    released: list[UUID] = []
    renewed_ids = {on_mac.id} if renewed else set()

    class _Repository:
        def __init__(self, uow) -> None:
            pass

        async def list_idle(self, *, idle_before, limit):
            return [on_mac, behind]

        async def current_instance(self, sandbox_id):
            return None

        async def release_if_still_idle(self, sandbox_id, *, idle_before):
            if sandbox_id in renewed_ids:
                return False
            desired[sandbox_id] = SandboxDesiredState.RELEASED
            return True

    class _Uow:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def commit(self) -> None:
            pass

    async def release(sandbox) -> None:
        if sandbox.id == on_mac.id:
            raise sandbox_error(HostOpRefused(HOST_OFFLINE, "gone"), method="x")
        released.append(sandbox.id)

    async def mac_online(owner_id) -> bool:
        assert owner_id == on_mac.owner_id
        return online

    sweeper = sandbox_sweeper.SandboxSweeper(
        service=None,
        uow_factory=_Uow,
        release=release,
        repository=_Repository,
        mac_online=mac_online,
    )
    return sweeper, on_mac, behind, desired, released


async def test_the_idle_sweep_releases_a_mac_sandbox_whose_agent_host_is_gone():
    """Probed every tick and answered "not connected", these counted as busy
    forever: fifty of them filled the batch and nothing behind them was
    released. Nothing runs on a Mac whose Agent Host is gone."""
    from app.modules.workspace.domain.sandbox import SandboxDesiredState

    sweeper, on_mac, behind, desired, released = _mac_sweep(online=False)

    await sweeper.release_idle(idle_after_seconds=60)

    assert desired == {on_mac.id: SandboxDesiredState.RELEASED}
    assert released == [behind.id]


async def test_an_op_nobody_picked_up_on_a_mac_that_is_online_is_not_a_release():
    """ "Not connected" is also what an op nobody picked up within its window
    says; the Mac may be there and busy, so its heartbeat decides."""
    sweeper, _on_mac, behind, desired, released = _mac_sweep(online=True)

    await sweeper.release_idle(idle_after_seconds=60)

    assert desired == {}
    assert released == [behind.id]


async def test_a_mac_sandbox_renewed_after_the_sweep_looked_is_left_alone():
    """The write is conditional on the row still being idle: a renewal that
    lands between the probe and the write wins."""
    sweeper, _on_mac, _behind, desired, _released = _mac_sweep(
        online=False, renewed=True
    )

    await sweeper.release_idle(idle_after_seconds=60)

    assert desired == {}
