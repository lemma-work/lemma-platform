"""Who gets host execution, and what their run is given when they do.

The truth table of docs/architecture/desktop-host-execution.md §2, row by row,
with each fact the rules read stated by the test through
``HostExecutionFacts`` rather than patched in. Then §7: the tools an Agent Host
run loses and the prompt a host run is shown.
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from sandbox_runtime.errors import SandboxRejected

from app.modules.agent.domain.run_state import RunState
from app.modules.agent.domain.value_objects import (
    AgentRuntimeConfig,
    ConversationOrigin,
    RunTrigger,
)
from app.modules.agent.domain.runtime_profiles import SYSTEM_LEMMA_PROFILE_ID
from app.modules.agent.domain.entities import AgentRun, Conversation
from app.modules.agent.domain.prompt.directories import _directory_sections
from app.modules.agent.domain.prompt.templates import load_agent_host_runtime_prompt
from app.modules.agent.domain.value_objects import AgentToolset
from app.modules.agent.agent_host.control.host_execution import (
    host_execution_of,
)
from app.modules.agent.agent_host.control.repository import _stored_capacity
from app.modules.agent.agent_host.control.host_execution_selection import (
    HostExecutionFacts,
    choose_host_workspace,
    default_folder,
    host_runs_native_commands,
    recorded_host_workspace,
    triggered_by_run_user,
    workspace_from_choice,
)
from app.modules.agent.domain.context import ToolContext
from app.modules.agent.domain.tools import ToolGroup
from app.modules.agent.services.tool_catalog import (
    ToolSurface,
    _for_host_execution,
    specs_for,
)
from app.modules.workspace.contracts.host_execution import (
    HostWorkspace,
    host_sandbox_id,
)

#: The user this Mac's Agent Host is paired to.
PAIRED = uuid4()
#: Somebody else on the same installation, with no host of their own.
TEAMMATE = uuid4()
HOST = uuid4()
ROOT = "/Users/owner/lemma/c/2026-09-25/abc12345"


class Facts:
    """The world, as one row of the truth table states it."""

    def __init__(
        self,
        *,
        desktop: bool = True,
        hosts: dict[UUID, UUID] | None = None,
        host: UUID | None = HOST,
        opens: bool = True,
    ) -> None:
        self.desktop = desktop
        # Which usable host each user is paired to. `host=None` states "the
        # paired user's host is offline, off or unavailable".
        self.hosts = hosts if hosts is not None else ({PAIRED: host} if host else {})
        self.opens = opens
        self.opened: list[dict] = []
        self.records: dict[UUID, dict] = {}
        self.host_lookups: list[tuple[UUID, UUID | None]] = []
        # What started the runs before the one being chosen for, newest first.
        self.earlier: list[RunTrigger] = [RunTrigger.MESSAGE]
        # The directory the conversation's last Agent Host run reported.
        self.host_cwd: str | None = None

    def build(self) -> HostExecutionFacts:
        async def usable_host(
            user_id: UUID, conversation_id: UUID | None
        ) -> UUID | None:
            self.host_lookups.append((user_id, conversation_id))
            return self.hosts.get(user_id)

        async def recorded(run_id: UUID) -> dict | None:
            return self.records.get(run_id)

        async def record(run_id: UUID, value: dict) -> None:
            self.records[run_id] = value

        async def open_workspace(**kwargs) -> HostWorkspace:
            self.opened.append(kwargs)
            if not self.opens:
                raise SandboxRejected("This Mac is not connected")
            return HostWorkspace(
                sandbox_id=host_sandbox_id(kwargs["conversation_id"]), root=ROOT
            )

        async def earlier_triggers(
            conversation_id: UUID, run_id: UUID
        ) -> list[RunTrigger]:
            return self.earlier

        async def host_cwd(conversation_id: UUID) -> str | None:
            return self.host_cwd

        async def heard_on_platform(conversation_id: UUID) -> bool:
            return conversation_id in _HEARD_ON_A_PLATFORM

        return HostExecutionFacts(
            host_cwd=host_cwd,
            heard_on_platform=heard_on_platform,
            earlier_triggers=earlier_triggers,
            is_desktop=lambda: self.desktop,
            usable_host=usable_host,
            open_workspace=open_workspace,
            recorded=recorded,
            record=record,
        )


#: Conversations a chat platform has been heard in, as agent_surfaces records.
_HEARD_ON_A_PLATFORM: set[UUID] = set()


def _conversation(
    user_id: UUID = PAIRED,
    *,
    origin: ConversationOrigin = ConversationOrigin.CHAT,
    cwd: str = "/home/user/lemma/c/2026-09-25/abc12345",
    surface_platform: str | None = None,
    **metadata,
) -> Conversation:
    """``surface_platform`` is a platform heard in it; the rest are tags."""
    conversation = Conversation(
        user_id=user_id,
        pod_id=uuid4(),
        origin=origin,
        cwd=cwd,
        metadata=metadata,
        created_at=datetime(2026, 9, 25, tzinfo=timezone.utc),
    )
    if surface_platform:
        _HEARD_ON_A_PLATFORM.add(conversation.id)
    return conversation


_SYSTEM_RUNTIME = AgentRuntimeConfig(profile_id=SYSTEM_LEMMA_PROFILE_ID)


def _run(
    conversation: Conversation, trigger: RunTrigger = RunTrigger.MESSAGE
) -> AgentRun:
    return AgentRun(
        conversation_id=conversation.id,
        started_at=datetime.now(timezone.utc),
        agent_runtime=_SYSTEM_RUNTIME,
        state=RunState(trigger=trigger),
    )


async def _choose(
    facts: Facts,
    *,
    conversation: Conversation | None = None,
    trigger: RunTrigger = RunTrigger.MESSAGE,
    user_id: UUID = PAIRED,
    run: AgentRun | None = None,
):
    conversation = conversation or _conversation()
    return await choose_host_workspace(
        conversation=conversation,
        agent_run=run or _run(conversation, trigger),
        user_id=user_id,
        facts=facts.build(),
    )


# ------------------------------------------------------------- truth table


async def test_the_paired_users_own_message_runs_on_their_mac():
    facts = Facts()
    chosen = await _choose(facts)

    assert chosen is not None and chosen.root == ROOT
    # The Mac chosen travels with the workspace: the run's ops are pinned to it.
    assert chosen.host_id == HOST
    assert facts.opened[0]["host_id"] == HOST
    assert facts.opened[0]["owner_id"] == PAIRED
    assert (facts.opened[0]["day"], facts.opened[0]["slug"]) == (
        "2026-09-25",
        "abc12345",
    )
    assert facts.opened[0]["root_hint"] is None


async def test_a_user_with_no_paired_host_never_runs_on_the_host():
    """Somebody else on the same installation: no pairing, no host."""
    facts = Facts()
    conversation = _conversation(user_id=TEAMMATE)

    assert await _choose(facts, conversation=conversation, user_id=TEAMMATE) is None
    assert facts.opened == []


async def test_each_user_runs_only_on_the_host_paired_to_them():
    """No account is special: a teammate with a host of their own uses it."""
    theirs = uuid4()
    facts = Facts(hosts={PAIRED: HOST, TEAMMATE: theirs})
    conversation = _conversation(user_id=TEAMMATE)

    assert await _choose(facts, conversation=conversation, user_id=TEAMMATE)
    assert facts.opened[0]["host_id"] == theirs
    assert facts.opened[0]["owner_id"] == TEAMMATE


async def test_a_run_not_acting_as_the_conversations_user_does_not_qualify():
    """A run acting as someone other than the conversation's user never does,
    even when that someone has a paired host."""
    facts = Facts(hosts={PAIRED: HOST, TEAMMATE: uuid4()})
    assert await _choose(facts, user_id=TEAMMATE) is None
    assert facts.opened == []


@pytest.mark.parametrize("platform", ["slack", "email", "telegram", "whatsapp"])
async def test_an_inbound_channel_run_never_runs_on_the_host(platform):
    facts = Facts()
    conversation = _conversation(surface_platform=platform)

    assert await _choose(facts, conversation=conversation) is None
    assert facts.opened == []


async def test_a_host_that_is_offline_or_has_host_execution_off_gives_the_vm():
    # `usable_host` is None for offline, toggled off, and not available alike;
    # how a stored report reads as usable is tested below.
    facts = Facts(host=None)
    assert await _choose(facts) is None
    assert facts.opened == []


async def test_a_mac_that_cannot_open_the_workspace_gives_the_vm_before_anything_ran():
    facts = Facts(opens=False)
    assert await _choose(facts) is None
    assert len(facts.opened) == 1


async def test_a_hosted_deployment_never_runs_on_a_host():
    facts = Facts(desktop=False)
    assert await _choose(facts) is None
    assert facts.opened == []


@pytest.mark.parametrize(
    ("trigger", "expected"),
    [
        (RunTrigger.MESSAGE, True),
        (RunTrigger.FOLLOW_UP, True),
        (RunTrigger.RETRY, True),
        (RunTrigger.RESUME, True),
        # A teammate's reply must not drive commands on the user's Mac.
        (RunTrigger.REPLIES, False),
        (RunTrigger.SCHEDULE_FIRE, False),
        (RunTrigger.WORKFLOW_START, False),
        (RunTrigger.NOTIFICATION, False),
    ],
)
def test_which_triggers_count_as_the_run_user(trigger, expected):
    conversation = _conversation()
    assert (
        triggered_by_run_user(
            conversation, _run(conversation, trigger), heard_on_platform=False
        )
        is expected
    )


_WAKE, _MESSAGE = RunTrigger.WAKE, RunTrigger.MESSAGE


@pytest.mark.parametrize(
    ("earlier", "expected"),
    [
        ([_MESSAGE], True),
        # Wakes chain: the first run that is not a wake decides.
        ([_WAKE, RunTrigger.DELEGATION_RESULT, RunTrigger.RETRY], True),
        ([RunTrigger.REPLIES], False),
        ([_WAKE, RunTrigger.REPLIES, _MESSAGE], False),
        ([RunTrigger.WORKFLOW_START], False),
        ([], False),
        ([_WAKE], False),
    ],
)
@pytest.mark.parametrize("trigger", [_WAKE, RunTrigger.DELEGATION_RESULT])
def test_a_continuation_qualifies_only_through_the_run_it_continues(
    trigger, earlier, expected
):
    conversation = _conversation()
    run = _run(conversation, trigger)
    assert (
        triggered_by_run_user(
            conversation, run, heard_on_platform=False, earlier_triggers=earlier
        )
        is expected
    )
    # Without the earlier runs, a continuation never qualifies.
    assert not triggered_by_run_user(conversation, run, heard_on_platform=False)


@pytest.mark.parametrize(
    ("origin", "metadata"),
    [
        (ConversationOrigin.WORKFLOW_STEP, {}),
        (ConversationOrigin.SCHEDULE, {}),
        (ConversationOrigin.SURFACE, {"surface_platform": "SLACK"}),
        (ConversationOrigin.NOTIFICATION, {"surface_platform": "SLACK"}),
        (ConversationOrigin.CONTACT, {}),
        (ConversationOrigin.POD_ASK, {}),
        # The app opened it, and a platform has since bound it.
        (ConversationOrigin.CHAT, {"surface_platform": "SLACK"}),
    ],
    ids=["workflow", "schedule", "surface", "notice", "contact", "pod-ask", "bound"],
)
@pytest.mark.parametrize("trigger", [_MESSAGE, _WAKE])
async def test_a_conversation_something_else_opened_never_runs_on_the_host(
    origin, metadata, trigger
):
    """A workflow's conversation waking from its wait, or a message typed into
    it, is still the workflow's: no run in it executes on the Mac."""
    facts = Facts()
    conversation = _conversation(origin=origin, **metadata)

    assert await _choose(facts, conversation=conversation, trigger=trigger) is None
    assert facts.opened == []


async def test_a_wake_of_the_users_own_work_runs_on_their_mac():
    facts = Facts()
    facts.earlier = [_WAKE, _MESSAGE]
    assert await _choose(facts, trigger=_WAKE) is not None


async def test_a_wake_of_a_teammates_reply_stays_in_the_vm():
    facts = Facts()
    facts.earlier = [RunTrigger.REPLIES, _MESSAGE]
    assert await _choose(facts, trigger=_WAKE) is None
    assert facts.opened == []


def test_a_sub_agent_conversation_is_not_a_person_at_the_keyboard():
    conversation = _conversation(origin=ConversationOrigin.SUBAGENT)
    assert not triggered_by_run_user(
        conversation, _run(conversation), heard_on_platform=False
    )


def test_a_templates_setup_chat_is_the_person_at_the_keyboard():
    """The person who started the Lemma lands in its setup chat and watches."""
    conversation = _conversation(origin=ConversationOrigin.SETUP)
    assert triggered_by_run_user(
        conversation, _run(conversation), heard_on_platform=False
    )


def test_metadata_a_client_wrote_does_not_make_a_chat_unattended():
    """The keys that used to stand for an origin are only tags now."""
    conversation = _conversation(source="SCHEDULE", workflow_run_id=str(uuid4()))
    assert triggered_by_run_user(
        conversation, _run(conversation), heard_on_platform=False
    )


async def test_a_bound_folder_is_the_root_hint():
    facts = Facts()
    facts.host_cwd = "/Users/owner/code/app"
    await _choose(facts, conversation=_conversation())
    assert facts.opened[0]["root_hint"] == "/Users/owner/code/app"


def test_a_conversation_without_a_dated_cwd_still_gets_a_folder():
    conversation = _conversation(cwd="/home/user/lemma/repos/o/r")
    day, slug = default_folder(conversation)
    assert day == "2026-09-25" and slug == conversation.id.hex[:8]


async def _native(
    conversation: Conversation, facts: Facts, trigger: RunTrigger = RunTrigger.MESSAGE
) -> bool:
    return await host_runs_native_commands(
        conversation, _run(conversation, trigger), facts=facts.build()
    )


async def test_agent_host_runs_drop_lemmas_command_tools_only_with_a_paired_host():
    assert await _native(_conversation(), Facts())
    assert not await _native(_conversation(user_id=TEAMMATE), Facts())
    assert not await _native(_conversation(), Facts(host=None))
    assert not await _native(_conversation(), Facts(desktop=False))


@pytest.mark.parametrize(
    "origin",
    [
        ConversationOrigin.WORKFLOW_STEP,
        ConversationOrigin.SCHEDULE,
        ConversationOrigin.SURFACE,
    ],
)
async def test_an_unattended_agent_host_run_keeps_lemmas_command_tools(origin):
    """The agent's own shell asks a person before every command, and nobody is
    watching a workflow or a schedule: withholding Lemma's tools, which run
    without asking, left such a run waiting out every approval."""
    facts = Facts()

    assert not await _native(_conversation(origin=origin), facts)
    assert not await _native(_conversation(), facts, trigger=RunTrigger.WORKFLOW_START)


async def test_a_wake_keeps_whichever_toolset_the_work_it_continues_had():
    person, unattended = Facts(), Facts()
    unattended.earlier = [_WAKE, RunTrigger.WORKFLOW_START]

    assert await _native(_conversation(), person, trigger=_WAKE)
    assert not await _native(_conversation(), unattended, trigger=_WAKE)


@pytest.mark.parametrize(
    ("stored", "usable"),
    [
        ({"host_execution": {"enabled": True, "available": True}}, True),
        ({"host_execution": {"enabled": False, "available": True}}, False),
        ({"host_execution": {"enabled": True, "available": False}}, False),
        ({}, False),
        ({"host_execution": "garbage"}, False),
    ],
    ids=["on", "toggle-off", "not-available", "old-host", "malformed"],
)
def test_a_stored_host_report_is_usable_only_when_on_and_available(stored, usable):
    host = SimpleNamespace(capacity={"max_runs": 1, **stored})
    assert host_execution_of(host).usable is usable


def test_run_slots_and_the_host_execution_report_share_capacity_without_clobbering():
    on = {"enabled": True, "platform": "macos", "available": True}
    slots = {"max_runs": 1, "active_runs": 0, "available_runs": 1}

    hello = _stored_capacity({}, slots, on)
    assert hello == {**slots, "host_execution": on}

    # A control frame without the report: new slots, the report kept.
    busier = {"max_runs": 1, "active_runs": 1, "available_runs": 0}
    assert _stored_capacity(hello, busier, None) == {**busier, "host_execution": on}

    # With it: the report replaced, the slots as sent.
    off = {**on, "enabled": False}
    assert _stored_capacity(hello, slots, off) == {**slots, "host_execution": off}

    # A host too old to report it stores slots alone.
    assert _stored_capacity(None, slots, None) == slots


# ------------------------------------------------------------- tool filtering


async def test_the_catalog_withholds_only_the_workspace_command_tools():
    user_id, pod_id = uuid4(), uuid4()
    conversation = Conversation(user_id=user_id, pod_id=pod_id)

    async def groups(**host: object) -> list[ToolGroup]:
        ctx = ToolContext(
            user_id=user_id, pod_id=pod_id, conversation_id=conversation.id, **host
        )
        specs = await specs_for(
            agent=None,
            conversation=conversation,
            ctx=ctx,
            surface=ToolSurface.AGENT_HOST,
            uow_factory=None,
        )
        return [spec.toolset for spec in specs]

    host = HostWorkspace(sandbox_id=uuid4(), root="/Users/someone/project")
    everything = await groups()
    native = await groups(host_runs_native_commands=True)
    sandbox = await groups(host_workspace=host)

    assert ToolGroup.WORKSPACE_CLI in everything
    assert ToolGroup.VM_BROWSER not in everything
    # An Agent Host run loses the shell and gains the VM browser in its place.
    shell_less = [g for g in everything if g is not ToolGroup.WORKSPACE_CLI]
    answer = [g for g in shell_less if g is ToolGroup.QUESTIONS]
    before_answer = [g for g in shell_less if g is not ToolGroup.QUESTIONS]
    assert native == [*before_answer, ToolGroup.VM_BROWSER, *answer]
    # An in-process host run keeps its shell (now on the Mac) and gains it too.
    with_shell = [g for g in everything if g is not ToolGroup.QUESTIONS]
    assert sandbox == [*with_shell, ToolGroup.VM_BROWSER, *answer]


def test_no_browser_tool_for_an_agent_that_never_had_a_shell():
    assert _for_host_execution([], native=True) == []
    assert _for_host_execution([], native=False) == []


# ------------------------------------------------------------------- prompts


def _ctx(**fields) -> ToolContext:
    return ToolContext(
        user_id=PAIRED,
        pod_id=uuid4(),
        conversation_id=uuid4(),
        workspace_cwd="/home/user/lemma/c/2026-09-25/abc12345",
        **fields,
    )


@pytest.mark.parametrize("browser_in_vm", [True, False])
def test_a_host_run_is_told_it_is_on_the_users_mac_and_where(
    browser_in_vm: bool, monkeypatch
):
    """And where the browser is: the VM's only with the Linux sandbox on --
    otherwise the Mac's, whose screenshots land in the folder, not under a
    `/home/user/` that does not exist on a Mac."""
    from app.modules.workspace.config import workspace_settings

    monkeypatch.setattr(
        workspace_settings, "browser_in_linux_sandbox", bool(browser_in_vm)
    )
    ctx = _ctx(host_workspace=HostWorkspace(sandbox_id=uuid4(), root=ROOT))
    sections = _directory_sections(
        ctx=ctx,
        conversation=_conversation(),
        enabled={AgentToolset.WORKSPACE_CLI, AgentToolset.POD},
        runs_as_remote_process=False,
    )
    text = "\n".join(sections)

    assert "on the user's own Mac" in text
    assert f"`{ROOT}`" in text
    assert "localhost" in text
    assert ("separate machine" in text) is browser_in_vm
    assert ("/home/user/" in sections[0]) is browser_in_vm
    assert "/home/user/lemma" not in sections[0]
    assert ctx.get_workspace_cwd() == ROOT


def test_a_vm_run_keeps_its_sandbox_section():
    sections = _directory_sections(
        ctx=_ctx(),
        conversation=_conversation(),
        enabled={AgentToolset.WORKSPACE_CLI},
        runs_as_remote_process=False,
    )
    assert "user's own Mac" not in sections[0]
    assert "/home/user/lemma/c/2026-09-25/abc12345" in sections[0]


def test_an_agent_host_run_with_host_execution_is_not_sent_to_sandbox_tools():
    sections = _directory_sections(
        ctx=_ctx(host_runs_native_commands=True),
        conversation=_conversation(),
        enabled={AgentToolset.WORKSPACE_CLI},
        runs_as_remote_process=True,
    )
    assert "no Lemma sandbox execution tools" in sections[0]

    runtime = load_agent_host_runtime_prompt(host_execution=True)
    assert "lemma_exec_command" not in runtime
    assert "on the user's own Mac" in runtime
    # The sections that are not about commands are the shared ones.
    assert "ends the turn and resumes later" in runtime
    assert "lemma_exec_command" in load_agent_host_runtime_prompt()


@pytest.mark.parametrize("host_execution", [False, True])
def test_both_browser_sections_send_the_agent_to_lemmas_browser_skill(
    host_execution: bool,
):
    """A host agent may have a stale `browser` skill installed on the Mac, and
    older copies told it to run a start step first. Both runtimes name Lemma's
    copy and say that opening a page is what starts the browser."""
    runtime = " ".join(
        load_agent_host_runtime_prompt(host_execution=host_execution).split()
    )

    assert "`lemma_load_skill`" in runtime
    assert "not a locally installed copy" in runtime
    assert "starts the browser itself" in runtime


def test_the_host_execution_runtime_names_the_shipped_lemma_cli():
    """On the Mac, the host puts this release's `lemma` first on the agent's
    PATH (`WORKSPACE_HOST_CLI_ROOT`). The prompt says it is there and is the
    one to use, rather than leaving the agent to find or install another."""
    runtime = " ".join(load_agent_host_runtime_prompt(host_execution=True).split())

    assert "`lemma` on your `PATH` is Lemma's own CLI" in runtime
    assert "Do not install or upgrade another `lemma`" in runtime


# ------------------------------------------------------ recorded on the run


async def test_the_choice_is_recorded_on_the_run_either_way():
    facts = Facts()
    conversation = _conversation()
    on_host, in_vm = _run(conversation), _run(conversation, RunTrigger.REPLIES)

    await _choose(facts, conversation=conversation, run=on_host)
    await _choose(facts, conversation=conversation, run=in_vm)

    assert facts.records[on_host.id] == {
        "target": "host",
        # The record is what later routes the sandbox's ops to this Mac.
        "host_id": str(HOST),
        "sandbox_id": str(host_sandbox_id(conversation.id)),
        "root": ROOT,
    }
    assert facts.records[in_vm.id] == {"target": "vm"}


async def test_with_the_linux_sandbox_off_a_run_off_the_mac_records_no_machine(
    monkeypatch,
):
    """No VM to have chosen, and no widening of who runs on the Mac to make up
    for it: a teammate's reply still does not run there. It records no
    machine, and reads back as no host workspace."""
    from app.modules.workspace.config import workspace_settings

    monkeypatch.setattr(workspace_settings, "provider", "lemma_local")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", False)
    facts = Facts()
    conversation = _conversation()
    on_host, elsewhere = _run(conversation), _run(conversation, RunTrigger.REPLIES)

    assert await _choose(facts, conversation=conversation, run=on_host) is not None
    assert await _choose(facts, conversation=conversation, run=elsewhere) is None

    assert facts.records[on_host.id]["target"] == "host"
    assert facts.records[elsewhere.id] == {"target": "none"}
    assert workspace_from_choice(facts.records[elsewhere.id]) is None


async def test_a_reclaimed_run_reuses_its_choice_even_with_the_mac_gone():
    """§2: never moves mid-flight. The ops then answer host_offline."""
    facts = Facts()
    conversation = _conversation()
    run = _run(conversation)
    first = await _choose(facts, conversation=conversation, run=run)

    facts.host = None  # the Mac went away before the worker reclaimed the run
    again = await _choose(facts, conversation=conversation, run=run)

    assert again == first
    assert len(facts.opened) == 1
    assert len(facts.host_lookups) == 1


async def test_the_host_is_asked_for_with_the_conversation_so_it_can_keep_its_mac():
    """With several Macs, the conversation's last one is preferred; the lookup
    is told which conversation (host_execution_host_id)."""
    facts = Facts()
    conversation = _conversation()
    await _choose(facts, conversation=conversation)
    assert facts.host_lookups == [(PAIRED, conversation.id)]


async def test_a_reclaimed_vm_run_stays_in_the_vm_when_the_mac_appears():
    facts = Facts(host=None)
    conversation = _conversation()
    run = _run(conversation)
    assert await _choose(facts, conversation=conversation, run=run) is None

    facts.host = HOST
    assert await _choose(facts, conversation=conversation, run=run) is None
    assert facts.opened == []


async def test_an_approved_tool_runs_where_its_paused_run_ran():
    facts = Facts()
    conversation = _conversation()
    run = _run(conversation)
    chosen = await _choose(facts, conversation=conversation, run=run)
    facts.host = None

    assert await recorded_host_workspace(run.id, facts=facts.build()) == chosen
    # A run with nothing recorded selects nothing here: the approval path never
    # decides afresh.
    assert await recorded_host_workspace(uuid4(), facts=facts.build()) is None
    assert len(facts.host_lookups) == 1


async def test_an_unreadable_host_record_is_refused_not_read_as_the_vm():
    facts = Facts()
    run_id = uuid4()
    facts.records[run_id] = {"target": "host"}
    with pytest.raises(ValueError):
        await recorded_host_workspace(run_id, facts=facts.build())


async def test_nothing_is_recorded_off_desktop():
    facts = Facts(desktop=False)
    await _choose(facts)
    assert facts.records == {}
