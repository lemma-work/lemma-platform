"""Where an agent run's commands run, for the agent module's tools.

The agent module names a machine (the agent's `machine:`, or a tool call's
`machine` argument) and this decides it with the same resolver as every
`/machines` route: a person's default machine for every run they own that
answers a member; a pod machine as a pod resource, by the agent's grant
intersected with its person (the pod's default agent as its person); a
connected machine by share and grant.

A pod machine is shared, so work on one also gets what sharing needs: a slot
(``run_slots`` at a time), its own working directory under
``~/lemma/runs/<agent>/<conversation>``, a disk check before it starts,
and -- when it is over -- its leftover processes stopped and its slot freed.

"A run" here is a conversation's work, not one agent run: a conversation
that waits on its own build ends a run while the build goes on, and the run
that picks it up must find the same directory, slot and processes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import UUID

from app.modules.workspace.domain.machine import Machine, MachineFabric, MachineKind
from app.modules.workspace.domain.machine_access import (
    CallerKind,
    MachineAccess,
    MachineCaller,
)
from app.modules.workspace.domain.machine_errors import (
    MachineAccessDenied,
    MachineNotFound,
)
from app.modules.workspace.domain.linux_sandbox import LinuxSandboxOff
from app.modules.workspace.services.linux_sandbox import (
    in_absent_linux_sandbox,
    refuse_without_linux_sandbox,
)
from sandbox_runtime.paths import RUNS_ROOT

_SLUG = re.compile(r"[^a-z0-9-]+")


@dataclass(frozen=True, slots=True)
class AgentMachine:
    machine: Machine
    #: The working directory this run uses there: its own on a shared
    #: machine, None (the conversation's) on a person's own.
    run_workdir: str | None

    @property
    def machine_id(self) -> UUID:
        return self.machine.id

    @property
    def shared(self) -> bool:
        return self.machine.kind is not MachineKind.DEFAULT

    @property
    def ref(self) -> str:
        return self.machine.ref


def _slug(value: str | None) -> str:
    return _SLUG.sub("-", (value or "agent").lower()).strip("-")[:40] or "agent"


def run_workdir(agent_name: str | None, run_id: UUID) -> str:
    return f"{RUNS_ROOT}/{_slug(agent_name)}/{run_id}"


async def resolve_agent_machine(
    *,
    ref: str | None,
    user_id: UUID,
    pod_id: UUID,
    agent_id: UUID | None,
    agent_name: str | None,
    conversation_id: UUID | None,
    run_id: UUID | None,
    approved: frozenset[str] = frozenset(),
) -> AgentMachine:
    """The machine for this run's next command, refused with a sentence if the
    run may not use it -- or held for its person's approval while it reads
    what people outside the pod wrote. ``approved`` is what the person
    approved for this one call."""
    from app.core.api.dependencies import get_uow_factory
    from app.modules.workspace.services.machine_resolver import MachineResolver

    caller = MachineCaller(
        CallerKind.AGENT,
        user_id=user_id,
        pod_id=pod_id,
        workload_id=agent_id or pod_id,
        conversation_id=conversation_id,
        approved=approved,
    )
    target = (ref or "me").strip() or "me"
    async with get_uow_factory()() as uow:
        resolved = await MachineResolver(uow).resolve(
            target, caller, need=MachineAccess.USE
        )
        await uow.commit()
    machine = resolved.machine
    # Here, before a slot is taken or a preview minted: every machine tool and
    # every command on a named machine resolves through this. Not My machine
    # while it is this Mac: its id is the VM's, but it runs on the Mac.
    from app.modules.workspace.services.my_machine import is_my_machine_on_this_mac

    if not is_my_machine_on_this_mac(machine):
        refuse_without_linux_sandbox(machine.id)
    if machine.kind is MachineKind.DEFAULT or run_id is None:
        return AgentMachine(machine=machine, run_workdir=None)
    return AgentMachine(machine=machine, run_workdir=run_workdir(agent_name, run_id))


async def begin_run(machine: AgentMachine, *, run_id: UUID, acting_user: UUID) -> None:
    """Take a slot, once per run per shared machine, after one look at the
    disk; renew the slot on every later command. Pruning a full disk is the
    janitor's, in the background -- never this command's wait."""
    if not machine.shared:
        return
    from app.modules.workspace.services.disk_janitor import refuse_if_full
    from app.modules.workspace.services.run_slots import RunSlots

    slots = RunSlots()
    already = str(run_id) in await slots.holders(machine.machine_id)
    if not already:
        await refuse_if_full(machine.machine_id, acting_user=acting_user)
    await slots.acquire(machine.machine_id, run_id, slots=machine.machine.run_slots)


async def tag_run_process(
    machine: AgentMachine,
    *,
    run_id: UUID,
    process_id: str,
    command: str,
    cwd: str,
    started_by: UUID,
) -> None:
    """Remember that a run left a process running, so its end stops it."""
    if not machine.shared:
        return
    from datetime import datetime, timezone

    from app.modules.workspace.services.machine_processes import (
        MachineProcessRegistry,
        ProcessRecord,
    )

    await MachineProcessRegistry().put(
        machine.machine_id,
        ProcessRecord(
            process_id=process_id,
            command=command,
            cwd=cwd,
            started_at=datetime.now(timezone.utc).isoformat(),
            started_by=str(started_by),
            run_id=str(run_id),
        ),
    )


async def end_run(run_id: UUID) -> list[str]:
    """Stop what the run left on shared machines and free its slots."""
    from app.modules.workspace.services.machine_processes import MachineProcesses
    from app.modules.workspace.services.run_slots import RunSlots

    slots = RunSlots()
    processes = MachineProcesses()
    stopped: list[str] = []
    for machine_id in await slots.machines_of(run_id):
        stopped.extend(await processes.end_run(machine_id, str(run_id)))
        await slots.release(machine_id, run_id)
    await slots.forget_run(run_id)
    return stopped


async def park_run(run_id: UUID) -> None:
    """Keep a WAITING conversation's slots past the ordinary lease: what it
    waits on runs there, and the run that resumes it needs the same slot."""
    from app.modules.workspace.services.run_slots import RunSlots

    await RunSlots().park(run_id)


async def machines_for_agent(
    *,
    user_id: UUID,
    pod_id: UUID,
    agent_id: UUID | None,
    conversation_id: UUID | None,
    usual: str | None,
) -> list[dict[str, object]]:
    """Every machine this run may use, as the `list_machines` tool reports it."""
    from app.core.api.dependencies import get_uow_factory
    from app.modules.workspace.services.machine_resolver import MachineResolver

    caller = MachineCaller(
        CallerKind.AGENT,
        user_id=user_id,
        pod_id=pod_id,
        workload_id=agent_id or pod_id,
        conversation_id=conversation_id,
    )
    async with get_uow_factory()() as uow:
        visible = await MachineResolver(uow).visible(caller, pod_ids=[pod_id])
        await uow.commit()
    usual_ref = (usual or "me").strip()
    summaries: list[dict[str, object]] = []
    from app.modules.workspace.services.my_machine import present

    for resolved in visible:
        if resolved.access < MachineAccess.USE:
            continue
        machine = await present(resolved.machine)
        ref = (
            machine.ref
            if machine.kind is not MachineKind.POD
            else f"pod:{machine.name}"
        )
        summaries.append(
            {
                "ref": ref,
                "name": machine.display_name,
                "kind": machine.kind.value,
                "size": (
                    "this Mac"
                    if machine.fabric is MachineFabric.AGENT_HOST
                    else machine.size.label
                ),
                "template": machine.template.value,
                "status": _agent_status(machine),
                "docker": machine.capabilities.docker,
                "yours": ref == usual_ref or str(machine.id) == usual_ref,
            }
        )
    return summaries


def _agent_status(machine: Machine) -> str:
    """My machine while it is this Mac is never in the absent VM: it answers
    for itself. A pod machine lives in the VM, and is off with it."""
    if machine.fabric is not MachineFabric.AGENT_HOST and in_absent_linux_sandbox(
        machine.id
    ):
        return "unavailable: the Linux sandbox is off"
    return machine.status.value


async def expose_port(
    machine: AgentMachine,
    *,
    port: int,
    visibility: str,
    ttl_seconds: int | None,
    created_by: UUID,
) -> tuple[str, str | None]:
    from app.core.api.dependencies import get_uow_factory
    from app.modules.workspace.services.machine_previews import (
        MachinePreviews,
        refuse_unpreviewable_port,
    )

    refuse_unpreviewable_port(machine.machine.kind, port)
    preview = await MachinePreviews(get_uow_factory()).create(
        machine.machine_id,
        port=port,
        visibility=visibility,
        ttl_seconds=ttl_seconds,
        created_by=created_by,
    )
    return preview.url, preview.expires_at.isoformat() if preview.expires_at else None


async def expose_host_port(
    sandbox_id: UUID,
    *,
    port: int,
    visibility: str,
    ttl_seconds: int | None,
    created_by: UUID,
) -> tuple[str, str | None]:
    """A preview of a port on the user's own Mac, for a host-execution run.

    The server listens on the Mac's loopback, which the person at that Mac
    opens directly: without a preview domain (Desktop sets none) the answer
    is that address. With one, a preview of the host sandbox, served through
    the same proxy as a VM machine's.
    """
    from app.core.api.dependencies import get_uow_factory
    from app.modules.workspace.domain.machine_errors import MachineConflict
    from app.modules.workspace.services.machine_previews import (
        MachinePreviews,
        previews_enabled,
        refuse_unpreviewable_host_port,
    )

    refuse_unpreviewable_host_port(port)
    if not previews_enabled():
        if visibility == "link":
            raise MachineConflict(
                "Link previews need a preview domain, and this Lemma has none. "
                f"The server is on this Mac: open http://localhost:{port}/ here, "
                "or ask for a private preview.",
                code="MACHINE_PREVIEWS_DISABLED",
            )
        return f"http://localhost:{port}/", None
    preview = await MachinePreviews(get_uow_factory()).create(
        sandbox_id,
        port=port,
        visibility=visibility,
        ttl_seconds=ttl_seconds,
        created_by=created_by,
    )
    return preview.url, preview.expires_at.isoformat() if preview.expires_at else None


async def sync_files(
    machine: AgentMachine,
    *,
    direction: str,
    machine_path: str,
    pod_id: UUID,
    pod_path: str,
    user_id: UUID,
    cwd: str,
) -> tuple[list[str], int]:

    from app.core.api.dependencies import get_uow_factory
    from app.modules.workspace.domain.machine_errors import MachineConflict
    from app.modules.workspace.services.machine_file_sync import (
        sync_from_pod,
        sync_to_pod,
    )
    from app.modules.workspace.services.machine_roots import roots_of
    from sandbox_runtime.paths import is_protected

    from app.modules.workspace.services.machine_roots import sync_path

    absolute = sync_path(await roots_of(machine.machine), machine_path, cwd=cwd)
    if direction == "from_pod":
        if is_protected(absolute):
            raise MachineConflict(
                "That would overwrite the browser's profile, which holds your logins.",
                code="MACHINE_PATH_PROTECTED",
            )
        return await sync_from_pod(
            get_uow_factory(),
            machine_id=machine.machine_id,
            user_id=user_id,
            pod_id=pod_id,
            pod_path=pod_path,
            machine_path=absolute,
        )
    return await sync_to_pod(
        get_uow_factory(),
        machine_id=machine.machine_id,
        user_id=user_id,
        pod_id=pod_id,
        pod_folder=pod_path,
        machine_path=absolute,
        max_files=500,
        max_bytes=256 * 1024 * 1024,
    )


async def reset_for_agent(
    machine: AgentMachine,
    *,
    scopes: list[str],
    acting_user: UUID,
    run_id: UUID | None,
) -> tuple[int, list[str]]:
    """The scopes an agent may clean: nothing that costs a person a login or
    a disk, and nothing another run is using -- ``processes`` stops only
    this run's (``run_id``, the conversation)."""
    from app.core.api.dependencies import get_uow_factory
    from app.modules.workspace.domain.machine_errors import MachineAccessDenied
    from app.modules.workspace.services.machine_lifecycle import (
        AGENT_SCOPES,
        MachineLifecycle,
    )

    if not set(scopes) <= AGENT_SCOPES:
        raise MachineAccessDenied(machine.ref, "reset that scope of")
    outcomes = await MachineLifecycle(get_uow_factory()).reset(
        machine.machine,
        scopes,
        acting_user=acting_user,
        run_id=str(run_id) if run_id is not None else "",
    )
    freed = sum(outcome.freed_bytes or 0 for outcome in outcomes)
    details = [
        f"{outcome.scope}: {outcome.detail}" if outcome.detail else outcome.scope
        for outcome in outcomes
    ]
    return freed, details


async def usable_agent_machine(
    *,
    ref: str | None,
    user_id: UUID,
    pod_id: UUID,
    agent_id: UUID | None,
    agent_name: str | None,
    conversation_id: UUID,
) -> AgentMachine | None:
    """The machine a command of this conversation's agent would run on now,
    or None where it would be refused -- not found, not usable, held for its
    person's approval, or being moved to a new size.

    For a read made on the conversation's behalf, which should say "not
    available" rather than fail where a run of the conversation would.
    """
    from app.modules.workspace.domain.machine_errors import MachineMoving

    try:
        return await resolve_agent_machine(
            ref=ref,
            user_id=user_id,
            pod_id=pod_id,
            agent_id=agent_id,
            agent_name=agent_name,
            conversation_id=conversation_id,
            # The conversation, as a command passes it: a shared machine's
            # directory is the conversation's, not one run's.
            run_id=conversation_id,
        )
    except MachineNotFound, MachineAccessDenied, MachineMoving:
        return None


@dataclass(frozen=True, slots=True)
class MachineRead:
    """What a read on a machine printed, and how it ended."""

    exit_code: int | None
    stdout: str
    stderr: str
    #: Why the runtime did not run it; None for a command that ran, or was
    #: still running at its deadline.
    error: str | None = None


async def read_if_awake(
    machine: AgentMachine,
    *,
    acting_user: UUID,
    command: str,
    timeout_seconds: int,
) -> MachineRead | None:
    """Run one fixed, read-only command on a machine that is running now.

    None when it is not: a released or paused machine is not woken to answer
    a question about it, and the caller says so instead. The check is a
    describe before the session opens, and opening a session ensures the
    sandbox, so a machine whose idle timer stops it in the instant between the
    two is started again -- the sandbox service has no open-only-if-running
    session to close that window with. The command runs as
    housekeeping does (``machine_shell``): no Lemma token in its environment,
    in the home, never in a run's slot. Being asked is still use, so a
    running machine's idle clock starts again -- as listing its files does.

    Not a general way to run things: the caller is a route that builds its own
    command, never one a client sent.
    """
    from app.modules.workspace.services.machine_shell import run_on_machine
    from app.modules.workspace.services.sandbox_composition import get_sandbox_service

    info = await get_sandbox_service().describe(machine.machine_id)
    if info is None or info.status != "RUNNING":
        return None
    outcome = await run_on_machine(
        machine.machine_id,
        acting_user=acting_user,
        command=command,
        timeout_seconds=timeout_seconds,
    )
    return MachineRead(
        exit_code=outcome.exit_code,
        stdout=outcome.stdout,
        stderr=outcome.stderr,
        error=outcome.error,
    )


@dataclass(frozen=True, slots=True)
class MachineBrief:
    """What the run context says about the machine, in a few lines."""

    ref: str
    size: str
    template: str
    docker: bool
    workdir: str | None
    disk_fraction: float | None
    compute_left: float | None
    compute_resets: str | None


async def machine_brief(
    *,
    ref: str | None,
    user_id: UUID,
    pod_id: UUID,
    agent_id: UUID | None,
    agent_name: str | None,
    conversation_id: UUID | None,
    run_id: UUID | None,
    resolve=None,
) -> MachineBrief | None:
    """None when the run has no machine it may use. Reads rows and Redis only:
    building a run's context must never wake a machine. ``resolve`` is
    `resolve_agent_machine`, unless a test hands in its own."""
    from app.core.api.dependencies import get_uow_factory
    from app.modules.workspace.domain.sandbox import SandboxOwnerKind
    from app.modules.workspace.services.compute_meter import verdict_for
    from app.modules.workspace.services.disk_janitor import last_disk_fraction

    try:
        target = await (resolve or resolve_agent_machine)(
            ref=ref,
            user_id=user_id,
            pod_id=pod_id,
            agent_id=agent_id,
            agent_name=agent_name,
            conversation_id=conversation_id,
            run_id=run_id,
        )
    except MachineNotFound, MachineAccessDenied, LinuxSandboxOff:
        # Held for approval included: the brief says nothing of a machine the
        # run cannot use yet, and building it must not fail the run. Nor one
        # in a Linux sandbox that is off: that failed every Desktop turn,
        # "hi" included, before the agent said a word.
        return None
    machine = target.machine
    compute_left = None
    resets = None
    if machine.kind is not MachineKind.CONNECTED:
        async with get_uow_factory()() as uow:
            verdict = await verdict_for(
                uow,
                owner_kind=SandboxOwnerKind.POD
                if machine.kind is MachineKind.POD
                else SandboxOwnerKind.USER,
                owner_id=machine.owner_id,
                created_by=machine.created_by,
            )
        if verdict.fraction is not None:
            compute_left = max(0.0, 1.0 - verdict.fraction)
            resets = f"{verdict.resets_at:%d %B}"
    return MachineBrief(
        ref=machine.ref
        if machine.kind is not MachineKind.POD
        else f"pod:{machine.name}",
        size=machine.size.label,
        template=machine.template.value,
        docker=machine.capabilities.docker,
        workdir=target.run_workdir,
        disk_fraction=await last_disk_fraction(machine.id),
        compute_left=compute_left,
        compute_resets=resets,
    )


__all__ = [
    "MachineBrief",
    "expose_port",
    "machine_brief",
    "machines_for_agent",
    "reset_for_agent",
    "sync_files",
    "AgentMachine",
    "MachineRead",
    "read_if_awake",
    "usable_agent_machine",
    "begin_run",
    "end_run",
    "park_run",
    "resolve_agent_machine",
    "run_workdir",
    "tag_run_process",
]
