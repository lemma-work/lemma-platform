"""My machine is one machine with two implementations: the Linux sandbox, or
this Mac when the sandbox is off. See ``services/my_machine``."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from app.modules.agent.infrastructure.tools.workspace_cli.run_machine import (
    names_my_machine,
)
from app.modules.workspace.config import workspace_settings
from app.modules.workspace.domain.host_execution import (
    HOST_SANDBOX_SLUG_PREFIX,
    conversation_of_host_sandbox_slug,
    host_sandbox_slug,
)
from app.modules.workspace.domain.machine import (
    DEFAULT_MACHINE_SIZE,
    Capabilities,
    Machine,
    MachineBillingScope,
    MachineFabric,
    MachineKind,
    MachineStatus,
    MachineTemplate,
    MachineVisibility,
)
from app.modules.workspace.services.my_machine import (
    THIS_MAC_DISPLAY_NAME,
    ThisMac,
    as_this_mac,
    is_my_machine_on_this_mac,
    present,
    this_mac_for,
)

USER = uuid4()


def _machine(kind: MachineKind = MachineKind.DEFAULT) -> Machine:
    return Machine(
        id=USER if kind is MachineKind.DEFAULT else uuid4(),
        kind=kind,
        name="me" if kind is MachineKind.DEFAULT else "qa",
        display_name="My machine",
        template=MachineTemplate.WORKSPACE,
        size=DEFAULT_MACHINE_SIZE,
        fabric=MachineFabric.LEMMA_LOCAL,
        capabilities=Capabilities(docker=True),
        visibility=MachineVisibility.PRIVATE,
        billing_scope=MachineBillingScope.USER,
        owner_id=USER,
        status=MachineStatus.STOPPED,
    )


@pytest.fixture
def vm_off(monkeypatch):
    monkeypatch.setattr(workspace_settings, "provider", "lemma_local")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", False)


@pytest.fixture
def vm_on(monkeypatch):
    monkeypatch.setattr(workspace_settings, "provider", "lemma_local")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", True)


def test_my_machine_is_this_mac_only_while_the_vm_is_off(vm_off, monkeypatch):
    assert is_my_machine_on_this_mac(_machine())
    # A pod machine lives in the VM whatever happens to My machine.
    assert not is_my_machine_on_this_mac(_machine(MachineKind.POD))
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", True)
    assert not is_my_machine_on_this_mac(_machine())


def test_as_this_mac_is_the_mac_and_never_the_vm_s_docker():
    mac = as_this_mac(_machine(), ThisMac(connected=True, has_browser=True))
    assert mac.display_name == THIS_MAC_DISPLAY_NAME
    assert mac.fabric is MachineFabric.AGENT_HOST
    assert mac.status is MachineStatus.RUNNING
    assert mac.capabilities.browser and not mac.capabilities.docker
    # Still the same machine: the same id and ref, so every `/machines/me`
    # route and every `me` an agent names is unchanged.
    assert (mac.id, mac.ref) == (USER, "me")


def test_a_mac_that_is_not_connected_is_offline_without_a_browser():
    mac = as_this_mac(_machine(), ThisMac(connected=False, has_browser=False))
    assert mac.status is MachineStatus.OFFLINE
    assert not mac.capabilities.browser


async def test_present_asks_about_the_mac_only_when_my_machine_is_it(
    vm_on, monkeypatch
):
    asked: list[UUID] = []

    async def this_mac(user_id: UUID) -> ThisMac:
        asked.append(user_id)
        return ThisMac(connected=True, has_browser=True)

    machine = _machine()
    assert await present(machine, this_mac=this_mac) is machine
    assert asked == []
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", False)
    shown = await present(machine, this_mac=this_mac)
    assert shown.fabric is MachineFabric.AGENT_HOST
    assert asked == [USER]


async def test_this_mac_does_not_look_for_a_browser_on_a_mac_that_is_away():
    async def no_host(_user: UUID) -> UUID | None:
        return None

    async def browser(_user: UUID) -> bool:
        raise AssertionError("asked for the browser of a Mac that is away")

    assert await this_mac_for(
        USER, connected_host=no_host, has_browser=browser
    ) == ThisMac(connected=False, has_browser=False)


@pytest.mark.parametrize("ref", [None, "", " me ", "me", "default"])
def test_these_name_my_machine(ref):
    assert names_my_machine(ref)


@pytest.mark.parametrize(
    "ref", ["pod:qa", "mine:laptop", "0b6f3c2e-6a1d-4f7e-9c55-2d8a4e1b7f90"]
)
def test_these_name_another_machine(ref):
    assert not names_my_machine(ref)


def test_a_conversation_folder_row_is_named_by_the_listed_prefix():
    conversation = uuid4()
    slug = host_sandbox_slug(conversation)
    assert slug.startswith(HOST_SANDBOX_SLUG_PREFIX)
    assert conversation_of_host_sandbox_slug(slug) == conversation


class _Resolved:
    def __init__(self, machine: Machine) -> None:
        self.machine = machine


@pytest.mark.parametrize(
    ("connected", "state"), [(True, "ready"), (False, "unavailable")]
)
async def test_my_machine_on_this_mac_starts_up_as_the_mac(
    vm_off, monkeypatch, connected, state
):
    """The Computer pane asks this first and shows nothing else until it is
    ready: with the VM off it must answer for the Mac, not for the VM."""
    from app.modules.workspace.api.controllers.machines_controller import (
        machine_startup,
    )
    from app.modules.workspace.services import my_machine

    async def this_mac(_user: UUID) -> ThisMac:
        return ThisMac(connected=connected, has_browser=connected)

    monkeypatch.setattr(my_machine, "this_mac_for", this_mac)
    answer = await machine_startup(_Resolved(_machine()))
    assert answer.state == state
    assert "Linux sandbox" not in (answer.detail or "")
