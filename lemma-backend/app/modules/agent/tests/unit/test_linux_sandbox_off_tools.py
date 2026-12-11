"""A run on Lemma Desktop with the Linux sandbox off is never sent to the VM.

With the VM off, a run whose commands do not execute on the Mac has no Lemma
machine. Its command tools are withheld rather than offered and left to fail,
the prompt and the Agent Host's runtime guidance agree with the tools, and
whatever still reaches for the VM refuses in words.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.modules.agent.agent_host.harness.dispatch import _runtime_prompt
from app.modules.agent.domain.context import ToolContext
from app.modules.agent.domain.entities import Conversation
from app.modules.agent.domain.prompt.directories import _directory_sections
from app.modules.agent.domain.tools import ToolGroup
from app.modules.agent.domain.value_objects import AgentToolset
from app.modules.agent.infrastructure.tools.browser.vm_browser import (
    BrowserCommandRequest,
    browser_command_internal,
)
from app.modules.agent.infrastructure.tools.workspace_cli.workspace_cli import (
    get_workspace_session,
)
from app.modules.agent.services.tool_catalog import ToolSurface, specs_for
from app.modules.workspace.config import workspace_settings
from app.modules.workspace.contracts.host_execution import HostWorkspace
from app.modules.workspace.contracts.linux_sandbox import (
    LINUX_SANDBOX_OFF,
    NO_BROWSER_WITHOUT_LINUX_SANDBOX,
    LinuxSandboxOff,
)

_MACHINE_GROUPS = {
    ToolGroup.WORKSPACE_CLI,
    ToolGroup.MACHINES,
    ToolGroup.IMAGE_GENERATION,
    ToolGroup.VM_BROWSER,
}


@pytest.fixture
def vm_off(monkeypatch):
    monkeypatch.setattr(workspace_settings, "provider", "lemma_local")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", False)


@pytest.fixture
def vm_on(monkeypatch):
    """Desktop with its Linux sandbox on, whatever the process's environment."""
    monkeypatch.setattr(workspace_settings, "provider", "lemma_local")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", True)


def _ctx(conversation: Conversation, **fields: object) -> ToolContext:
    return ToolContext(
        user_id=conversation.user_id,
        pod_id=conversation.pod_id,
        conversation_id=conversation.id,
        **fields,
    )


async def _groups(surface: ToolSurface, **fields: object) -> list[ToolGroup]:
    conversation = Conversation(user_id=uuid4(), pod_id=uuid4())
    specs = await specs_for(
        agent=None,
        conversation=conversation,
        ctx=_ctx(conversation, **fields),
        surface=surface,
        uow_factory=None,
    )
    return [spec.toolset for spec in specs]


@pytest.mark.parametrize("surface", [ToolSurface.IN_PROCESS, ToolSurface.AGENT_HOST])
async def test_a_run_off_the_mac_is_offered_no_machine_tools(vm_off, surface):
    """A workflow's run, a channel's, a coding agent its user did not start:
    every tool that would reach the VM is withheld, on both harnesses."""
    groups = await _groups(surface)

    assert ToolGroup.WORKSPACE_CLI not in groups
    assert not _MACHINE_GROUPS & set(groups)


async def test_a_run_on_the_mac_keeps_its_shell_with_the_vm_off(vm_off):
    host = HostWorkspace(sandbox_id=uuid4(), root="/Users/someone/project")

    groups = await _groups(ToolSurface.IN_PROCESS, host_workspace=host)

    assert ToolGroup.WORKSPACE_CLI in groups
    assert ToolGroup.VM_BROWSER in groups


async def test_with_the_vm_on_nothing_changes(vm_on):
    groups = await _groups(ToolSurface.IN_PROCESS)

    assert ToolGroup.WORKSPACE_CLI in groups


def test_the_agent_host_prompt_matches_the_tools_it_was_given(vm_off):
    """The runtime guidance, the relayed tools and the host's auto-allow list
    are all decided by ``commands_withheld``, so none of them can promise a
    `lemma_exec_command` the run was not given."""
    conversation = Conversation(user_id=uuid4(), pod_id=uuid4())

    no_machine = _runtime_prompt(_ctx(conversation))
    native = _runtime_prompt(_ctx(conversation, host_runs_native_commands=True))

    assert "lemma_exec_command" not in no_machine
    assert "Linux sandbox is off" in no_machine
    assert "lemma_browser" not in no_machine
    assert "lemma_exec_command" not in native
    assert "lemma_browser" in native


def test_with_the_vm_on_the_agent_host_prompt_keeps_lemmas_machine(vm_on):
    conversation = Conversation(user_id=uuid4(), pod_id=uuid4())

    assert "lemma_exec_command" in _runtime_prompt(_ctx(conversation))


def test_an_in_process_run_with_no_machine_is_told_so(vm_off):
    conversation = Conversation(user_id=uuid4(), pod_id=uuid4())

    sections = _directory_sections(
        ctx=_ctx(conversation),
        conversation=conversation,
        enabled={AgentToolset.WORKSPACE_CLI, AgentToolset.POD},
        runs_as_remote_process=False,
    )

    assert "no machine to run commands on" in sections[0]
    assert "Linux sandbox" in sections[0]
    assert "exec_command" not in sections[0]


async def test_a_command_that_reaches_for_the_vm_refuses_in_words(vm_off):
    """The backstop for anything that still gets here -- an approved call from
    before the switch, a tool a test double offers: no run slot, no ensure."""
    conversation = Conversation(user_id=uuid4(), pod_id=uuid4())

    with pytest.raises(LinuxSandboxOff, match="Linux sandbox"):
        await get_workspace_session(
            _ctx(conversation), session_id=None, close_on_exit=True
        )
    assert "Settings › This Mac › Linux sandbox" in LINUX_SANDBOX_OFF


async def test_the_browser_with_no_mac_and_no_vm_says_which_switch(vm_off):
    conversation = Conversation(user_id=uuid4(), pod_id=uuid4())

    async def nowhere(_ctx):
        return None

    result = await browser_command_internal(
        _ctx(conversation),
        BrowserCommandRequest(args="open https://example.com"),
        place=nowhere,
    )

    assert result.success is False
    assert result.error == NO_BROWSER_WITHOUT_LINUX_SANDBOX


@pytest.mark.parametrize(
    ("browser_on_the_mac", "where"), [(False, "Lemma's VM"), (True, "on this Mac")]
)
def test_a_host_run_is_told_where_its_browser_actually_is(
    vm_on, monkeypatch, browser_on_the_mac, where
):
    """The setting says the Mac, but a Mac whose Agent Host reports no
    browser sends the browser tool to the VM: the guidance follows the run's
    resolved placement, so screenshots are saved where they can be read."""
    monkeypatch.setattr(workspace_settings, "browser_in_linux_sandbox", False)
    conversation = Conversation(user_id=uuid4(), pod_id=uuid4())
    ctx = _ctx(
        conversation,
        host_workspace=HostWorkspace(sandbox_id=uuid4(), root="/Users/o/p"),
        browser_on_the_mac=browser_on_the_mac,
    )

    (section, *_rest) = _directory_sections(
        ctx=ctx,
        conversation=conversation,
        enabled={AgentToolset.WORKSPACE_CLI},
        runs_as_remote_process=False,
    )

    assert where in section
