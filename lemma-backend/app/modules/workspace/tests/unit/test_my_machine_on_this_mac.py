"""My machine while the Linux sandbox is off: this Mac, through every route.

The machine keeps its id -- its owner's -- and the sandbox that answers for
it is its own host sandbox on the Mac (``my_mac_sandbox_id``), rooted at the
Mac's ``~/lemma``. These follow one request per tab of the Computer pane --
terminal and processes, files, previews, logins -- and the lifecycle buttons,
to where the "Linux sandbox is off" refusal used to come from, and check it
no longer does for My machine while a pod machine, which lives in the VM, is
still refused.

The persistence is a stand-in (``_Rows``) for the sandbox rows; what decides
-- ``implementing_sandbox``, ``fabric_of``, the VM-off check, the routing
provider, the host provider's open -- is the real code.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID

import pytest

from app.modules.workspace.api.controllers import (
    machine_files_controller as files_controller,
)
from app.modules.workspace.api.controllers import (
    machine_processes_controller as processes_controller,
)
from app.modules.workspace.api.controllers.machine_failures import MachineCallFailed
from app.modules.workspace.api.controllers.machine_previews_controller import (
    _refuse_the_machines_own_port,
)
from app.modules.workspace.config import workspace_settings
from app.modules.workspace.domain.fabric import SandboxFabric, fabric_of
from app.modules.workspace.domain.host_execution import (
    MY_MAC_SLUG,
    HostTarget,
    conversation_of_host_sandbox_slug,
    my_mac_sandbox_id,
)
from app.modules.workspace.domain.linux_sandbox import (
    NO_BROWSER_WITHOUT_LINUX_SANDBOX,
    LinuxSandboxOff,
)
from app.modules.workspace.domain.machine import (
    DEFAULT_MACHINE_SIZE,
    Capabilities,
    Machine,
    MachineBillingScope,
    MachineFabric,
    MachineKind,
    MachineTemplate,
    MachineVisibility,
)
from app.modules.workspace.domain.machine_errors import MachineConflict
from app.modules.workspace.domain.sandbox import (
    DEFAULT_SLUG,
    Sandbox,
    SandboxDesiredState,
    SandboxKind,
    SandboxOwnerKind,
)
from app.modules.workspace.providers import naming
from app.modules.workspace.providers.agent_host import (
    AgentHostSandboxProvider,
    HostOpRefused,
)
from app.modules.workspace.providers.base import ProviderInstance
from app.modules.workspace.providers.host_routing import HostRoutingProvider
from app.modules.workspace.services.browser_view_service import BrowserViewService
from app.modules.workspace.services.host_workspace import SqlHostTargets
from app.modules.workspace.services.linux_sandbox import in_absent_linux_sandbox
from app.modules.workspace.services.machine_lifecycle import MachineLifecycle
from app.modules.workspace.services.machine_roots import MachineRoots, roots_of
from app.modules.workspace.services.my_machine import NOT_ON_THIS_MAC
from app.modules.workspace.services.my_machine_sandbox import (
    implementing_sandbox,
    to_ensure,
)
from sandbox_runtime.paths import WORKSPACE_ROOT

pytestmark = pytest.mark.unit

OWNER = UUID("00000000-0000-4000-8000-00000000a11c")
POD = UUID("00000000-0000-4000-8000-0000000000b0")
HOST = UUID("00000000-0000-4000-8000-0000000000c0")
MAC_ROOT = "/Users/ada/lemma"


@pytest.fixture
def vm_off(monkeypatch):
    monkeypatch.setattr(workspace_settings, "provider", "lemma_local")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", False)


@pytest.fixture
def vm_on(monkeypatch):
    monkeypatch.setattr(workspace_settings, "provider", "lemma_local")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", True)


def _row(sandbox_id: UUID, *, owner_kind: SandboxOwnerKind, owner_id: UUID, slug: str):
    return Sandbox(
        id=sandbox_id,
        kind=SandboxKind.WORKSPACE,
        owner_kind=owner_kind,
        owner_id=owner_id,
        slug=slug,
        display_name="",
        profile_name="",
        profile_digest="",
        desired_state=SandboxDesiredState.PRESENT,
        epoch=1,
        storage_generation=1,
    )


MY_MACHINE_ROW = _row(
    OWNER, owner_kind=SandboxOwnerKind.USER, owner_id=OWNER, slug=DEFAULT_SLUG
)
POD_MACHINE_ROW = _row(
    UUID("00000000-0000-4000-8000-0000000000b1"),
    owner_kind=SandboxOwnerKind.POD,
    owner_id=POD,
    slug="build",
)


class _Rows:
    """The sandbox rows, as ``SandboxRepository`` answers for them."""

    made: list[tuple[UUID, str]] = []

    def __init__(self, uow) -> None:
        del uow

    async def get(self, sandbox_id: UUID):
        return {row.id: row for row in (MY_MACHINE_ROW, POD_MACHINE_ROW)}.get(
            sandbox_id
        )

    async def ensure_row(self, *, sandbox_id, kind, owner_kind, owner_id, slug):
        _Rows.made.append((sandbox_id, slug))
        return _row(sandbox_id, owner_kind=owner_kind, owner_id=owner_id, slug=slug)


class _Uow:
    def __call__(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc) -> None:
        return None

    async def commit(self) -> None:
        return None


@pytest.fixture(autouse=True)
def _fresh_rows():
    _Rows.made = []


async def _answering(machine_id: UUID) -> UUID:
    """What the sandbox service's ensure resolves a machine id to, or raises."""
    return await to_ensure(machine_id, _Uow(), repository=_Rows)


def _machine(row: Sandbox, kind: MachineKind) -> Machine:
    return Machine(
        id=row.id,
        kind=kind,
        name="me" if kind is MachineKind.DEFAULT else row.slug,
        display_name="My machine",
        template=MachineTemplate.WORKSPACE,
        size=DEFAULT_MACHINE_SIZE,
        fabric=MachineFabric.LEMMA_LOCAL,
        capabilities=Capabilities(),
        visibility=MachineVisibility.PRIVATE,
        billing_scope=MachineBillingScope.USER,
        owner_id=row.owner_id,
    )


MY_MACHINE = _machine(MY_MACHINE_ROW, MachineKind.DEFAULT)
POD_MACHINE = _machine(POD_MACHINE_ROW, MachineKind.POD)
MAC_ROOTS = MachineRoots(home=MAC_ROOT, workspace=MAC_ROOT, on_this_mac=True)


def _resolved(machine: Machine):
    return SimpleNamespace(machine=machine, sandbox_id=machine.id)


# ------------------------------------------------------------------ routing


async def test_my_machine_is_answered_by_its_own_sandbox_on_this_mac(vm_off):
    answering = await _answering(OWNER)

    assert answering == my_mac_sandbox_id(OWNER)
    assert _Rows.made == [(answering, MY_MAC_SLUG)]
    # Routed and exempted by the id alone, as every Mac sandbox is.
    assert fabric_of(answering) is SandboxFabric.MAC_WORKSPACE
    assert not in_absent_linux_sandbox(answering)
    # It names no conversation: nothing reads a conversation out of it.
    assert conversation_of_host_sandbox_slug(MY_MAC_SLUG) is None


async def test_with_the_linux_sandbox_on_my_machine_is_its_own_sandbox(vm_on):
    assert await implementing_sandbox(OWNER, _Uow(), repository=_Rows) == OWNER
    assert _Rows.made == []


async def test_a_pod_machine_still_needs_the_linux_sandbox(vm_off):
    with pytest.raises(LinuxSandboxOff):
        await _answering(POD_MACHINE_ROW.id)
    assert _Rows.made == []


def test_the_routing_provider_sends_my_machines_mac_sandbox_to_the_host():
    default, host = object(), object()
    routing = HostRoutingProvider.__new__(HostRoutingProvider)
    routing.default, routing.host = default, host

    assert routing.for_sandbox(my_mac_sandbox_id(OWNER)) is host
    # The VM's disk keeps My machine's own id, and only the VM reaches it.
    assert routing.for_sandbox(OWNER) is default


def test_my_mac_sandbox_ids_are_per_person_and_stable():
    other = UUID("00000000-0000-4000-8000-00000000b0b0")
    assert my_mac_sandbox_id(OWNER) == my_mac_sandbox_id(OWNER)
    assert my_mac_sandbox_id(OWNER) != my_mac_sandbox_id(other)


# -------------------------------------------------------------- host target


class _TargetRows:
    """``SqlHostTargets`` reads the row through ``SandboxRepository(uow)``."""

    def __init__(self, row: Sandbox | None) -> None:
        self._row = row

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
        row = self._row
        return None if row is None else SimpleNamespace(to_entity=lambda: row)


async def test_my_machines_mac_sandbox_goes_to_the_owners_connected_host():
    mac_row = _row(
        my_mac_sandbox_id(OWNER),
        owner_kind=SandboxOwnerKind.USER,
        owner_id=OWNER,
        slug=MY_MAC_SLUG,
    )
    asked: list[UUID] = []

    async def connected(user_id: UUID) -> UUID | None:
        asked.append(user_id)
        return HOST

    async def no_conversation(**_kwargs):
        raise AssertionError("My machine's sandbox has no conversation to ask about")

    targets = SqlHostTargets(
        _TargetRows(mac_row),
        conversation_host=no_conversation,
        connected_host=connected,
    )

    assert await targets.target(mac_row.id) == HostTarget(
        host_id=HOST, conversation_id=None
    )
    assert asked == [OWNER]


async def test_with_no_mac_connected_my_machines_sandbox_has_no_target():
    mac_row = _row(
        my_mac_sandbox_id(OWNER),
        owner_kind=SandboxOwnerKind.USER,
        owner_id=OWNER,
        slug=MY_MAC_SLUG,
    )

    async def offline(_user_id: UUID) -> UUID | None:
        return None

    targets = SqlHostTargets(_TargetRows(mac_row), connected_host=offline)

    assert await targets.target(mac_row.id) is None


class _Transport:
    """The Agent Host link: forgot the workspace once, then answers."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self._forgot = True

    async def request(self, *, host_id, workspace, method, params, deadline_at):
        self.calls.append((method, params))
        if method == "file.stat" and self._forgot:
            self._forgot = False
            raise HostOpRefused("workspace_not_open", "?")
        if method == "workspace.open":
            return {"root": MAC_ROOT}
        return {
            "path": MAC_ROOT,
            "kind": "directory",
            "size_bytes": 0,
            "modified_at": "2026-12-09T10:00:00Z",
            "mode": 0o755,
        }


class _Targets:
    async def target(self, sandbox_id):
        return HostTarget(host_id=HOST, conversation_id=None)

    async def folder(self, conversation_id):
        raise AssertionError("My machine's sandbox has no conversation folder")


async def test_my_machines_sandbox_opens_the_whole_root_on_the_mac():
    transport = _Transport()
    provider = AgentHostSandboxProvider(transport, _Targets(), lemma_cli="/cli")
    name = naming.container_name(my_mac_sandbox_id(OWNER), SandboxKind.WORKSPACE, 1)
    instance = ProviderInstance(provider_id=name, name=name, running=True)

    stat = await provider.stat_file(
        instance,
        path=".",
        deadline_at=datetime.now(timezone.utc) + timedelta(seconds=30),
    )

    assert stat.path == MAC_ROOT
    assert [method for method, _ in transport.calls] == [
        "file.stat",
        "workspace.open",
        "file.stat",
    ]
    assert transport.calls[1][1] == {
        "machine": True,
        "grants": [],
        "lemma_cli": "/cli",
    }


# --------------------------------------------------------------- lifecycle


class _Processes:
    def __init__(self) -> None:
        self.killed: list[UUID] = []

    async def kill_all(self, machine_id, *, keep_services):
        self.killed.append(machine_id)
        return ["p1"]


async def test_restarting_this_mac_is_refused_in_words(vm_off):
    lifecycle = MachineLifecycle(None, processes=_Processes())  # type: ignore[arg-type]

    with pytest.raises(MachineConflict) as refused:
        await lifecycle.restart(MY_MACHINE, acting_user=OWNER)

    assert refused.value.code == "MACHINE_IS_THIS_MAC"


async def test_resetting_this_macs_home_is_refused_and_touches_nothing(vm_off):
    processes = _Processes()
    lifecycle = MachineLifecycle(None, processes=processes)  # type: ignore[arg-type]

    with pytest.raises(MachineConflict) as refused:
        await lifecycle.reset(MY_MACHINE, ["home"], acting_user=OWNER, confirm=True)

    assert refused.value.code == "MACHINE_IS_THIS_MAC"
    assert processes.killed == []


async def test_cleaning_up_this_mac_stops_its_processes_and_deletes_nothing(vm_off):
    processes = _Processes()
    lifecycle = MachineLifecycle(None, processes=processes)  # type: ignore[arg-type]

    outcomes = await lifecycle.reset(
        MY_MACHINE, ["processes", "runs", "caches", "docker"], acting_user=OWNER
    )

    assert processes.killed == [OWNER]
    assert [(o.scope, o.detail) for o in outcomes] == [
        ("processes", "stopped 1 process"),
        ("runs", NOT_ON_THIS_MAC),
        ("caches", NOT_ON_THIS_MAC),
        ("docker", NOT_ON_THIS_MAC),
    ]


async def test_a_pod_machine_is_still_refused_with_the_vm_off(vm_off):
    lifecycle = MachineLifecycle(None, processes=_Processes())  # type: ignore[arg-type]

    with pytest.raises(LinuxSandboxOff):
        await lifecycle.restart(POD_MACHINE, acting_user=OWNER)


# ----------------------------------------------------------- where it is


async def test_my_machines_roots_are_the_macs_own_folder(vm_off):
    async def mac_root(user_id: UUID) -> str:
        assert user_id == OWNER
        return MAC_ROOT

    roots = await roots_of(MY_MACHINE, this_mac_root=mac_root)

    assert roots == MAC_ROOTS
    assert roots.absolute(None) == MAC_ROOT
    assert roots.absolute("notes") == f"{MAC_ROOT}/notes"
    # A conversation's directory as it is recorded names the same folder.
    assert roots.absolute(f"{WORKSPACE_ROOT}/c/2026-12-09/fix") == (
        f"{MAC_ROOT}/c/2026-12-09/fix"
    )
    assert not roots.contains(roots.absolute("/Users/ada/.ssh"))


async def test_a_pod_machines_roots_never_ask_the_mac(vm_off):
    async def mac_root(_user_id: UUID) -> str:
        raise AssertionError("a pod machine is not this Mac")

    roots = await roots_of(POD_MACHINE, this_mac_root=mac_root)

    assert roots.home == "/home/user"
    assert not roots.on_this_mac


# --------------------------------------------------- terminal and processes


def test_a_terminal_on_this_mac_opens_in_its_lemma_folder():
    assert processes_controller._cwd(MAC_ROOTS, None) == MAC_ROOT
    assert processes_controller._cwd(MAC_ROOTS, "~/c") == f"{MAC_ROOT}/c"
    with pytest.raises(MachineConflict):
        processes_controller._cwd(MAC_ROOTS, "/Users/ada/Documents")


class _MacProcesses:
    """``MachineProcesses`` as far as the sandbox service's ensure."""

    def __init__(self) -> None:
        self.reached: list[UUID] = []

    async def list(self, machine_id: UUID):
        self.reached.append(await _answering(machine_id))
        return []


async def test_listing_processes_on_my_machine_reaches_the_mac(vm_off):
    processes = _MacProcesses()

    listed = await processes_controller.list_processes(
        _resolved(MY_MACHINE),  # type: ignore[arg-type]
        processes,  # type: ignore[arg-type]
    )

    assert listed.processes == []
    assert processes.reached == [my_mac_sandbox_id(OWNER)]


async def test_listing_processes_on_a_pod_machine_still_needs_the_vm(vm_off):
    with pytest.raises(LinuxSandboxOff):
        await processes_controller.list_processes(
            _resolved(POD_MACHINE),  # type: ignore[arg-type]
            _MacProcesses(),  # type: ignore[arg-type]
        )


# --------------------------------------------------------------------- files


def _stat(path: str, kind: str = "file"):
    return SimpleNamespace(
        path=path,
        kind=kind,
        size_bytes=1,
        modified_at=datetime(2026, 12, 9, tzinfo=timezone.utc),
    )


class _MacFiles:
    """``MachineFiles`` as far as the sandbox service's ensure."""

    def __init__(self, roots: MachineRoots) -> None:
        self._roots = roots
        self.reached: list[UUID] = []
        self.asked_awake = 0

    async def roots(self, machine):
        return self._roots

    async def awake(self, machine_id):
        self.asked_awake += 1
        return False

    async def stat_file(self, machine_id, path, *, deadline_at):
        self.reached.append(await _answering(machine_id))
        return _stat(path, kind="directory")

    async def list_files(self, machine_id, path, *, deadline_at):
        self.reached.append(await _answering(machine_id))
        return [_stat(f"{path}/c", kind="directory")]


async def test_my_machines_files_are_the_macs_lemma_folder(vm_off):
    files = _MacFiles(MAC_ROOTS)

    listing = await files_controller.list_files(
        _resolved(MY_MACHINE),  # type: ignore[arg-type]
        files,  # type: ignore[arg-type]
        path=None,
        wake=False,
        after=None,
    )

    assert listing.sleeping is False
    assert files.asked_awake == 0
    assert (listing.path, listing.home_root, listing.workspace_root) == (
        MAC_ROOT,
        MAC_ROOT,
        MAC_ROOT,
    )
    assert [entry.path for entry in listing.entries] == [f"{MAC_ROOT}/c"]
    assert set(files.reached) == {my_mac_sandbox_id(OWNER)}


async def test_files_outside_the_macs_lemma_folder_are_refused(vm_off):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as refused:
        await files_controller.stat_file(
            _resolved(MY_MACHINE),  # type: ignore[arg-type]
            _MacFiles(MAC_ROOTS),  # type: ignore[arg-type]
            path="/Users/ada/.ssh/id_ed25519",
        )
    assert refused.value.status_code == 422


async def test_a_pod_machines_files_still_need_the_vm(vm_off):
    from app.modules.workspace.services.machine_roots import SANDBOX_ROOTS

    with pytest.raises(MachineCallFailed) as refused:
        await files_controller.list_files(
            _resolved(POD_MACHINE),  # type: ignore[arg-type]
            _MacFiles(SANDBOX_ROOTS),  # type: ignore[arg-type]
            path=None,
            wake=True,
            after=None,
        )
    assert refused.value.code == "MACHINE_LINUX_SANDBOX_OFF"


# ------------------------------------------------------------------ previews


def test_a_preview_of_my_machine_on_this_mac_names_its_own_address(vm_off):
    """Desktop has no preview domain: a server on the Mac is already open to
    the person at it, and that is what they are told -- not that the Linux
    sandbox is off."""
    with pytest.raises(MachineConflict) as refused:
        _refuse_the_machines_own_port(MY_MACHINE, 5173)

    assert refused.value.code == "MACHINE_PREVIEWS_DISABLED"
    assert "http://localhost:5173/" in str(refused.value)


async def test_a_previews_proxy_reaches_my_machines_port_on_the_mac(vm_off):
    """The proxy ensures the preview's machine and reaches the port through
    the provider it routes to: My machine's lands on the host provider."""
    default, host = object(), object()
    routing = HostRoutingProvider.__new__(HostRoutingProvider)
    routing.default, routing.host = default, host

    assert routing.for_sandbox(await _answering(OWNER)) is host


# -------------------------------------------------------------------- logins


async def test_my_machines_logins_are_the_macs_browser(vm_off):
    found = SimpleNamespace(host_id=HOST, cdp_port=9333, profile=None, installed=True)

    async def on_the_mac(_user_id):
        return found

    service = BrowserViewService(object(), placement=on_the_mac)  # type: ignore[arg-type]
    relay = await service._relay(OWNER, start=False)

    assert type(relay).__name__ == "HostBrowserRelay"


async def test_with_no_browser_on_the_mac_logins_say_so(vm_off):
    async def none(_user_id):
        return None

    service = BrowserViewService(object(), placement=none)  # type: ignore[arg-type]

    with pytest.raises(LinuxSandboxOff) as refused:
        await service._relay(OWNER, start=False)
    assert str(refused.value) == NO_BROWSER_WITHOUT_LINUX_SANDBOX


def test_the_agent_syncs_files_from_its_folder_on_this_mac():
    """`sync_files` checked paths against the sandbox's `/home/user`, so a
    run's own files on the Mac were refused as outside the machine."""
    from app.modules.workspace.services.machine_roots import sync_path

    mac = MachineRoots(home=MAC_ROOT, workspace=MAC_ROOT, on_this_mac=True)
    run = f"{MAC_ROOT}/c/2026-12-09/chat"

    assert sync_path(mac, "out/report.pdf", cwd=run) == f"{run}/out/report.pdf"
    assert sync_path(mac, f"{run}/a.txt", cwd=MAC_ROOT) == f"{run}/a.txt"
    # Taken as written: a trailing space is part of a filename, and `~notes`
    # is a file in the run's folder, not a home path.
    assert sync_path(mac, "report.pdf ", cwd=run) == f"{run}/report.pdf "
    assert sync_path(mac, "~notes.txt", cwd=run) == f"{run}/~notes.txt"
    assert sync_path(mac, "~/x.txt", cwd=run) == f"{MAC_ROOT}/x.txt"
    for outside in (
        "/Users/ada/.ssh/id_ed25519",
        "../../../../../.ssh/id",
        "/etc/hosts",
    ):
        with pytest.raises(MachineConflict) as refused:
            sync_path(mac, outside, cwd=run)
        assert refused.value.code == "MACHINE_PATH_OUTSIDE_HOME"


async def test_a_pod_machine_is_refused_in_words_while_the_linux_sandbox_is_off(
    vm_off, monkeypatch
):
    """A domain refusal, so a bundle import that makes one says why rather
    than "a transient error"; and before anything is asked of the pod."""
    from app.modules.workspace.domain.machine import MachineTemplate
    from app.modules.workspace.domain.machine_errors import MachinePolicyRefused
    from app.modules.workspace.services import pod_machines

    monkeypatch.setattr(workspace_settings, "pod_machines_enabled", True)
    with pytest.raises(MachinePolicyRefused) as refused:
        await pod_machines.create_pod_machine(
            None,  # type: ignore[arg-type]  -- never reached
            pod_id=POD,
            user_id=OWNER,
            name="build",
            display_name=None,
            template=MachineTemplate.WORKSPACE,
            size=None,
            run_slots=1,
        )
    assert refused.value.code == "MACHINE_LINUX_SANDBOX_OFF"
    assert "Linux sandbox" in str(refused.value)
