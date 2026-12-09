"""Ports on the user's Mac, for a host-execution run.

The backend shares the Mac's loopback, so the host sandbox reaches a port at
127.0.0.1 (``AgentHostOpsMixin.reach_port``). What the rest of the workspace
module does with that: the capability check asks the fabric the sandbox is on,
a named service runs on the host sandbox, and a preview of a Mac port is the
Mac's own address -- never a port Lemma or the person's browser uses.
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest

from sandbox_runtime.errors import SandboxCapabilityUnsupported

from app.core.config import settings
from app.modules.workspace.config import workspace_settings
from app.modules.workspace.contracts import agent_machines, machine_services
from app.modules.workspace.domain.host_execution import host_sandbox_id
from app.modules.workspace.domain.machine_errors import MachineConflict
from app.modules.workspace.providers.base import ProviderCapability, require_capability
from app.modules.workspace.providers.host_routing import HostRoutingProvider
from app.modules.workspace.providers.lemma_listeners import (
    lemma_ports_on_this_machine,
    watch_function_runtimes,
)
from app.modules.workspace.services.machine_previews import (
    refuse_unpreviewable_host_port,
)


class _Fabric:
    def __init__(self, name: str, capabilities: frozenset) -> None:
        self.name = name
        self.provider_name = name
        self.capabilities = capabilities


def test_the_capability_check_asks_the_fabric_the_sandbox_is_on() -> None:
    """A VM fabric without port reach does not refuse a host sandbox's port,
    and a host fabric with it does not lend it to a VM machine."""
    routing = HostRoutingProvider(
        _Fabric("vm", frozenset()),
        _Fabric("host", frozenset({ProviderCapability.PORT_REACH})),
    )
    require_capability(
        routing, ProviderCapability.PORT_REACH, sandbox_id=host_sandbox_id(uuid4())
    )
    with pytest.raises(SandboxCapabilityUnsupported):
        require_capability(routing, ProviderCapability.PORT_REACH, sandbox_id=uuid4())
    with pytest.raises(SandboxCapabilityUnsupported):
        require_capability(routing, ProviderCapability.PORT_REACH)


def _hosted_infra(monkeypatch) -> None:
    monkeypatch.setattr(settings, "cli_api_url", None)
    monkeypatch.setattr(settings, "supertokens_core_url", "http://auth-core.embedded")
    monkeypatch.setattr(settings, "database_url", "postgresql://u:p@db.internal/x")
    monkeypatch.setattr(settings, "redis_url", "redis://cache.internal:6379")


def test_lemmas_own_loopback_ports_and_devtools_are_not_previews(monkeypatch) -> None:
    _hosted_infra(monkeypatch)
    monkeypatch.setattr(settings, "api_url", "http://127.0.0.1:8711")
    monkeypatch.setattr(settings, "frontend_url", "http://localhost:3801")
    assert lemma_ports_on_this_machine() == {8711, 3801}
    for port in (8711, 3801, 9222):
        with pytest.raises(MachineConflict):
            refuse_unpreviewable_host_port(port)
    # The Mac's ordinary dev-server ports, 8080 included, are the person's.
    for port in (3000, 5173, 8080):
        refuse_unpreviewable_host_port(port)


def test_the_agents_browser_and_function_runtimes_are_lemmas_too(
    monkeypatch, tmp_path
) -> None:
    """The browser's gate hands out cookies and `Runtime.evaluate`, Chrome's
    own port is unfiltered CDP, and a function runtime is a pod's: none is a
    preview, and none is reached for a host sandbox's port."""
    _hosted_infra(monkeypatch)
    monkeypatch.setattr(settings, "api_url", "http://127.0.0.1:8711")
    monkeypatch.setattr(settings, "frontend_url", "http://localhost:3801")
    config = tmp_path / "config.json"
    (tmp_path / "browser").mkdir()
    (tmp_path / "browser" / "ports.json").write_text('{"gate": 51001, "chrome": 51002}')
    monkeypatch.setattr(
        workspace_settings, "desktop_agent_host_config_path", str(config)
    )

    class _Runtimes:
        def runtime_ports(self) -> frozenset[int]:
            return frozenset({51003})

    runtimes = _Runtimes()
    watch_function_runtimes(runtimes)
    assert {51001, 51002, 51003} <= lemma_ports_on_this_machine()
    for port in (51001, 51002, 51003):
        with pytest.raises(MachineConflict):
            refuse_unpreviewable_host_port(port)
    refuse_unpreviewable_host_port(3000)
    del runtimes


def test_a_hosted_api_names_no_port_on_this_machine(monkeypatch) -> None:
    _hosted_infra(monkeypatch)
    monkeypatch.setattr(settings, "api_url", "https://api.example.com")
    monkeypatch.setattr(settings, "frontend_url", "https://app.example.com")
    assert lemma_ports_on_this_machine() == frozenset()


def test_desktops_own_names_and_infrastructure_are_lemmas(monkeypatch) -> None:
    """Desktop advertises `app.lemma.localhost`, and its auth core, database
    and cache listen on this loopback too."""
    monkeypatch.setattr(settings, "api_url", "http://app.lemma.localhost:8711")
    monkeypatch.setattr(settings, "frontend_url", "http://app.lemma.localhost:3801")
    monkeypatch.setattr(settings, "cli_api_url", None)
    monkeypatch.setattr(settings, "supertokens_core_url", "http://127.0.0.1:53567")
    monkeypatch.setattr(
        settings, "database_url", "postgresql+asyncpg://u:p@127.0.0.1:55432/lemma"
    )
    monkeypatch.setattr(settings, "redis_url", "redis://:p@127.0.0.1:56379")
    assert lemma_ports_on_this_machine() == {8711, 3801, 53567, 55432, 56379}
    for port in (8711, 53567, 56379):
        with pytest.raises(MachineConflict):
            refuse_unpreviewable_host_port(port)
    refuse_unpreviewable_host_port(3000)


async def test_without_a_preview_domain_the_preview_is_the_macs_own_address(
    monkeypatch,
) -> None:
    monkeypatch.setattr(workspace_settings, "machine_preview_domain", None)
    url, expires_at = await agent_machines.expose_host_port(
        host_sandbox_id(uuid4()),
        port=3000,
        visibility="private",
        ttl_seconds=None,
        created_by=uuid4(),
    )
    assert (url, expires_at) == ("http://localhost:3000/", None)
    # A link for anyone needs a preview domain: there is nothing to hand out.
    with pytest.raises(MachineConflict, match="localhost:3000"):
        await agent_machines.expose_host_port(
            host_sandbox_id(uuid4()),
            port=3000,
            visibility="link",
            ttl_seconds=None,
            created_by=uuid4(),
        )


def _service(machine_id, session_cwd: str, workdir: str | None):
    return machine_services.AgentService(
        machine_id=machine_id,
        name="web",
        command="npm run dev",
        session_cwd=session_cwd,
        workdir=workdir,
        base_env={},
        user_id=uuid4(),
        pod_id=None,
        organization_id=None,
        workload_type=None,
        workload_id=None,
        workload_name=None,
        conversation_id=None,
    )


def test_a_host_service_runs_in_the_macs_folder() -> None:
    """A host sandbox's paths are the Mac's: the VM's home rule does not apply,
    and the exec-server holds the folder to the workspace instead."""
    root = "/Users/owner/lemma/c/2026-12-08/abc12345"
    host = _service(host_sandbox_id(uuid4()), root, "app")
    assert machine_services._cwd(host) == f"{root}/app"
    vm = _service(uuid4(), root, "app")
    with pytest.raises(MachineConflict):
        machine_services._cwd(vm)


async def test_a_service_on_a_host_run_is_the_host_sandboxs() -> None:
    """With no machine named, `exec_command(service=...)` on a host run starts
    the service on the host sandbox and hands the contract the run's host."""

    from app.modules.agent.infrastructure.tools.workspace_cli import service_start
    from app.modules.agent.infrastructure.tools.workspace_cli.models import (
        ExecCommandRequest,
    )
    from app.modules.workspace.domain.host_execution import HostWorkspace

    sandbox_id = host_sandbox_id(uuid4())
    host = HostWorkspace(
        sandbox_id=sandbox_id, root="/Users/owner/lemma", host_id=uuid4()
    )
    started: list[machine_services.AgentService] = []

    async def start(service: machine_services.AgentService) -> str:
        started.append(service)
        return "p1"

    bound: list[str] = []

    class Runtime:
        async def bind_process_to_session(self, *, process_id, session_id) -> None:
            bound.append(process_id)

    ctx = SimpleNamespace(
        host_workspace=host,
        machine=None,
        user_id=uuid4(),
        pod_id=uuid4(),
        organization_id=None,
        conversation_id=uuid4(),
        delegation_scope=(),
        workload_type="agent",
        workload_id=uuid4(),
        agent_name="a",
    )
    session = SimpleNamespace(
        sandbox_id=str(sandbox_id),
        cwd="/Users/owner/lemma",
        env_vars={},
        session_id="shell-1",
    )
    result = await service_start.start_service(
        ctx,
        ExecCommandRequest(cmd="npm run dev", service="web"),
        session,
        Runtime(),
        start=start,
    )
    assert result.success, result.error
    (service,) = started
    assert service.machine_id == sandbox_id
    assert service.host == host
    assert bound == ["p1"]


async def test_a_host_service_starts_on_the_mac_the_run_recorded(
    monkeypatch,
) -> None:
    """The conversation's sandbox id names no Mac; the run's record does. The
    process is started with that record pinned, so it goes to the run's Mac."""
    from app.modules.workspace.domain.host_execution import (
        HostWorkspace,
        pinned_host_for,
    )

    sandbox_id = host_sandbox_id(uuid4())
    host_id = uuid4()
    seen: list[object] = []

    class MachineProcesses:
        async def start_process(self, machine_id, request, *, base_env):
            seen.append(pinned_host_for(machine_id))
            return SimpleNamespace(process_id="p1")

    monkeypatch.setattr(
        "app.modules.workspace.services.machine_processes.MachineProcesses",
        MachineProcesses,
    )
    service = _service(sandbox_id, "/Users/owner/lemma", None)
    pinned = machine_services.AgentService(
        **{
            **{f: getattr(service, f) for f in service.__slots__},
            "host": HostWorkspace(
                sandbox_id=sandbox_id, root="/Users/owner/lemma", host_id=host_id
            ),
        }
    )
    assert await machine_services.start_agent_service(pinned) == "p1"
    (pin,) = seen
    assert pin is not None and pin.host_id == host_id
    # Without a host, nothing is pinned: a VM machine routes as it always did.
    assert await machine_services.start_agent_service(service) == "p1"
    assert seen[1] is None
