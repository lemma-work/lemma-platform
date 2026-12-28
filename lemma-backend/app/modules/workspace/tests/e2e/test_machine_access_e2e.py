"""Who may use which machine, decided against real roles, grants and rows.

A pod machine is a pod resource, so the core authorizer decides it: members by
their pod role, agents and functions by a ``machine.use`` grant intersected
with the person they act for, the pod's default agent as its person, a private
app's page as its viewer in its own pod. A person's own machine is theirs, every
run of theirs that answers a member -- a schedule's or a channel's as much as a
chat's -- and a private app of a pod they are in; a run answering a contact
never reaches it.

Nothing here starts a machine: the resolver decides from rows.
"""

from __future__ import annotations

from uuid import UUID, uuid4, uuid7

import pytest
from sqlalchemy import insert, update

from app.core.api.dependencies import get_uow_factory
from app.core.authorization.context import ResourceType
from app.core.authorization.delegation import AppOrigin
from app.core.authorization.models import ResourcePermissionGrantModel
from app.core.authorization.permissions import Permissions
from app.modules.agent.infrastructure.models.conversation import ConversationModel
from app.modules.apps.infrastructure.models import AppModel
from app.modules.channels.infrastructure.models import ChannelModel
from app.modules.contacts.contracts import IdentityKind, IdentityStrength, open_contact
from app.modules.workspace.api.controllers import machine_socket_auth
from app.modules.workspace.domain.machine import Machine
from app.modules.workspace.domain.machine_access import (
    CallerKind,
    MachineAccess,
    MachineCaller,
)
from app.modules.workspace.domain.machine_errors import (
    MachineConflict,
    MachineNotFound,
)
from app.modules.workspace.infrastructure.machine_repository import MachineRepository
from app.modules.workspace.services.machine_resolver import MachineResolver
from app.modules.workspace.services.machine_service_starter import starter_may_restart
from app.modules.workspace.services.machine_services import (
    MachineServices,
    ServiceDefinition,
    TokenClaims,
)

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio]

NONE, STATUS, USE, MANAGE = (
    MachineAccess.NONE,
    MachineAccess.STATUS,
    MachineAccess.USE,
    MachineAccess.MANAGE,
)


@pytest.fixture
async def pod(scenario):
    await scenario.create_org_with_pod(name_prefix="Machine access")
    pod_id = scenario.pod_id
    people = {"owner": scenario.owner_user}
    for role in ("POD_EDITOR", "POD_USER", "POD_VIEWER"):
        user = await scenario.create_user(role.lower().replace("_", "-"))
        await scenario.add_user_to_pod(user=user, role=role)
        people[role] = user
    people["outsider"] = await scenario.create_user("outsider")
    created = await scenario.owner_client.post(
        f"/pods/{pod_id}/machines", json={"name": "qa"}
    )
    assert created.status_code == 201, created.text
    # Naming the machine on an agent grants it the machine.
    granted = await scenario.owner_client.post(
        f"/pods/{pod_id}/agents",
        json={"name": "qa-agent", "instruction": "Test.", "machine": "pod:qa"},
    )
    assert granted.status_code == 201, granted.text
    other = await scenario.create_agent(name="bystander")
    return {
        "pod_id": UUID(pod_id),
        "machine_id": UUID(created.json()["id"]),
        "people": {name: UUID(user["id"]) for name, user in people.items()},
        "granted": UUID(granted.json()["id"]),
        "ungranted": UUID(other["id"]),
    }


async def _decide(caller: MachineCaller, machine_id: UUID) -> MachineAccess:
    async with get_uow_factory()() as uow:
        machine = await MachineRepository(uow).get(machine_id)
        assert machine is not None
        return await MachineResolver(uow).decide(caller, machine)


def _agent(pod, agent_id: UUID, person: str, conversation_id: UUID | None = None):
    return MachineCaller(
        CallerKind.AGENT,
        user_id=pod["people"][person],
        pod_id=pod["pod_id"],
        workload_id=agent_id,
        conversation_id=conversation_id,
    )


@pytest.mark.parametrize(
    ("person", "expected"),
    [
        ("owner", MANAGE),
        ("POD_EDITOR", MANAGE),
        ("POD_USER", STATUS),
        ("POD_VIEWER", STATUS),
        ("outsider", NONE),
    ],
)
async def test_members_by_their_pod_role(pod, person, expected):
    caller = MachineCaller(CallerKind.USER, user_id=pod["people"][person])

    assert await _decide(caller, pod["machine_id"]) is expected


async def test_an_agent_by_its_grant_and_no_further_than_its_person(pod):
    granted, ungranted = pod["granted"], pod["ungranted"]

    assert await _decide(_agent(pod, granted, "owner"), pod["machine_id"]) is USE
    assert await _decide(_agent(pod, ungranted, "owner"), pod["machine_id"]) is NONE
    # The grant is a ceiling on the agent, never a promotion for its person.
    assert await _decide(_agent(pod, granted, "POD_VIEWER"), pod["machine_id"]) is NONE
    # An agent of another pod, whatever it holds here.
    elsewhere = MachineCaller(
        CallerKind.AGENT,
        user_id=pod["people"]["owner"],
        pod_id=uuid4(),
        workload_id=granted,
    )
    assert await _decide(elsewhere, pod["machine_id"]) is NONE


async def test_the_pods_default_agent_is_its_person(pod):
    assistant = pod["pod_id"]  # the assistant's row id is its pod's

    by_editor = await _decide(_agent(pod, assistant, "POD_EDITOR"), pod["machine_id"])
    by_viewer = await _decide(_agent(pod, assistant, "POD_VIEWER"), pod["machine_id"])

    assert by_editor >= USE
    assert by_viewer is NONE


async def test_a_function_by_its_grant(pod):
    function_id = uuid4()
    caller = MachineCaller(
        CallerKind.FUNCTION, user_id=None, pod_id=pod["pod_id"], workload_id=function_id
    )
    assert await _decide(caller, pod["machine_id"]) is NONE

    async with get_uow_factory()() as uow:
        await uow.session.execute(
            insert(ResourcePermissionGrantModel).values(
                pod_id=pod["pod_id"],
                resource_type=ResourceType.MACHINE.value,
                resource_id=pod["machine_id"],
                grantee_type="FUNCTION",
                grantee_id=function_id,
                permission_id=Permissions.MACHINE_USE,
                created_by_user_id=pod["people"]["owner"],
            )
        )
        await uow.commit()

    assert await _decide(caller, pod["machine_id"]) is USE


async def _app_of(pod, *, visibility: str = "POD") -> AppOrigin:
    """An app in the pod."""
    app = AppModel(
        id=uuid7(),
        pod_id=pod["pod_id"],
        user_id=pod["people"]["POD_EDITOR"],
        name=f"app-{uuid4().hex[:8]}",
        public_slug=f"app-{uuid4().hex[:8]}",
        visibility=visibility,
    )
    async with get_uow_factory()() as uow:
        uow.session.add(app)
        await uow.commit()
    return AppOrigin(app_id=app.id)


async def test_an_app_uses_its_own_pods_machine_as_its_viewer(pod):
    origin = await _app_of(pod)

    def app(person: str, pod_id: UUID) -> MachineCaller:
        return MachineCaller(
            CallerKind.APP, user_id=pod["people"][person], pod_id=pod_id, app=origin
        )

    assert await _decide(app("owner", pod["pod_id"]), pod["machine_id"]) is USE
    assert await _decide(app("POD_VIEWER", pod["pod_id"]), pod["machine_id"]) is STATUS
    assert await _decide(app("owner", uuid4()), pod["machine_id"]) is NONE


async def test_an_app_open_to_every_account_only_sees_machines(pod):
    caller = MachineCaller(
        CallerKind.APP,
        user_id=pod["people"]["owner"],
        pod_id=pod["pod_id"],
        app=await _app_of(pod, visibility="PUBLIC"),
    )
    machine = await _own_machine(pod["people"]["owner"])

    assert await _decide(caller, pod["machine_id"]) is STATUS
    assert await _decide(caller, machine.id) is NONE


# --- the person's own machine ------------------------------------------------


async def _own_machine(owner: UUID) -> Machine:
    async with get_uow_factory()() as uow:
        resolved = await MachineResolver(uow).resolve(
            "me", MachineCaller(CallerKind.USER, user_id=owner)
        )
        await uow.commit()
    return resolved.machine


async def _conversation(pod, *, contact: bool = False, shape: str = "chat"):
    owner = pod["people"]["owner"]
    async with get_uow_factory()() as uow:
        contact_id = None
        if contact:
            customer = await open_contact(
                uow,
                pod_id=pod["pod_id"],
                kind=IdentityKind.EMAIL,
                value=f"customer-{uuid4().hex[:6]}@client.example",
                strength=IdentityStrength.CHANNEL,
                display_name="Dana",
            )
            contact_id = customer.id
        channel_id = None
        if shape == "channel":
            channel = ChannelModel(
                id=uuid7(), pod_id=pod["pod_id"], kind="GROUP", visibility="PRIVATE"
            )
            uow.session.add(channel)
            await uow.session.flush()
            channel_id = channel.id
        conversation = ConversationModel(
            user_id=owner,
            pod_id=pod["pod_id"],
            contact_id=contact_id,
            # A group on Slack or WhatsApp the person's run answers in.
            channel_id=channel_id,
            # A sub-agent's: spawned by the person's run, not typed into.
            parent_run_id=uuid4() if shape == "subagent" else None,
        )
        uow.session.add(conversation)
        await uow.commit()
    return conversation.id


@pytest.mark.parametrize("shape", ["chat", "channel", "subagent"])
async def test_every_run_a_member_owns_uses_their_own_machine(pod, shape):
    owner = pod["people"]["owner"]
    machine = await _own_machine(owner)
    conversation = await _conversation(pod, shape=shape)

    async with get_uow_factory()() as uow:
        access = await MachineResolver(uow).decide(
            _agent(pod, pod["granted"], "owner", conversation), machine
        )

    assert access is USE


async def test_a_run_answering_a_contact_gets_no_machine(pod):
    owner = pod["people"]["owner"]
    machine = await _own_machine(owner)
    conversation = await _conversation(pod, contact=True)

    async with get_uow_factory()() as uow:
        access = await MachineResolver(uow).decide(
            _agent(pod, pod["granted"], "owner", conversation), machine
        )
        with pytest.raises(MachineNotFound):
            await MachineResolver(uow).resolve(
                "me", _agent(pod, pod["granted"], "owner", conversation)
            )

    assert access is NONE


async def test_a_private_app_uses_the_own_machine_of_whoever_opens_it(pod):
    """Any member, whatever their role in the pod -- and only their own."""
    app = await _app_of(pod)

    async def access(viewer: str, whose: str) -> MachineAccess:
        machine = await _own_machine(pod["people"][whose])
        return await _decide(
            MachineCaller(
                CallerKind.APP,
                user_id=pod["people"][viewer],
                pod_id=pod["pod_id"],
                app=app,
            ),
            machine.id,
        )

    assert await access("owner", "owner") is USE
    assert await access("POD_USER", "POD_USER") is USE
    assert await access("POD_USER", "owner") is NONE
    assert await access("outsider", "outsider") is NONE


async def test_an_apps_service_comes_back_only_while_the_app_may_use_it(pod):
    """A service outlives the page. Its restart asks again, as that app: not
    as the pod's agent whose token it carries, which has no conversation and
    would never be given a person's own machine."""
    owner = pod["people"]["owner"]
    app = await _app_of(pod)
    machine = await _own_machine(owner)
    service = ServiceDefinition(
        machine_id=machine.id,
        name="lab",
        command="serve",
        cwd="/home/user/lemma",
        claims=TokenClaims(
            user_id=owner,
            pod_id=pod["pod_id"],
            workload_type="AGENT",
            workload_id=pod["pod_id"],
            app=app,
        ),
        started_by=owner,
        restart_on_resume=True,
        process_id=None,
    )

    assert await starter_may_restart(get_uow_factory(), service) is True

    await _open_to_everyone(app)

    assert await starter_may_restart(get_uow_factory(), service) is False


async def test_a_persons_service_comes_back_only_while_they_are_in_its_pod(pod):
    """Their own machine is always theirs. The token the service carries is
    for a pod, and is minted afresh each time."""

    def service(who: str, machine_id: UUID) -> ServiceDefinition:
        person = pod["people"][who]
        return ServiceDefinition(
            machine_id=machine_id,
            name="site",
            command="serve",
            cwd="/home/user/lemma",
            claims=TokenClaims(
                user_id=person,
                pod_id=pod["pod_id"],
                workload_type="AGENT",
                workload_id=pod["pod_id"],
                by_person=True,
            ),
            started_by=person,
            restart_on_resume=True,
            process_id=None,
        )

    async def comes_back(who: str) -> bool:
        machine = await _own_machine(pod["people"][who])
        return await starter_may_restart(get_uow_factory(), service(who, machine.id))

    assert await comes_back("owner") is True
    assert await comes_back("POD_VIEWER") is True
    assert await comes_back("outsider") is False


async def _open_to_everyone(app: AppOrigin) -> None:
    async with get_uow_factory()() as uow:
        await uow.session.execute(
            update(AppModel)
            .where(AppModel.id == app.app_id)
            .values(visibility="PUBLIC")
        )
        await uow.commit()


@pytest.mark.parametrize(
    ("kind", "expected"), [(CallerKind.APP, False), (CallerKind.USER, True)]
)
async def test_an_open_stream_is_decided_again_for_an_app(pod, kind, expected):
    """The machine was the app's to use when the stream opened. Opened to every
    account since, it is refused the next thing it sends, however recently it
    was let through; a person's own terminal is their own either way."""
    owner = pod["people"]["owner"]
    app = await _app_of(pod)
    caller = MachineCaller(kind, user_id=owner, pod_id=pod["pod_id"], app=app)
    await _own_machine(owner)
    async with get_uow_factory()() as uow:
        resolved = await MachineResolver(uow).resolve("me", caller)
    opened = machine_socket_auth.SocketMachine(resolved, caller, USE)

    assert await opened.still_allowed(sending=True) is True
    await _open_to_everyone(app)

    assert await opened.still_allowed(sending=True) is expected
    # And the reading side ends with it, without waiting out its own interval.
    assert await opened.still_allowed() is expected
    assert (opened.close_code == machine_socket_auth.CLOSE_NOT_FOUND) is not expected


async def test_a_service_replaced_or_stopped_since_it_was_read_is_left_alone(pod):
    """The restart that refuses a service read it a moment ago. Somebody who
    has started their own by that name since keeps it."""
    owner = pod["people"]["owner"]
    machine = await _own_machine(owner)
    services = MachineServices(get_uow_factory())

    async def record(process_id: str) -> None:
        await services.record(
            machine.id,
            name="web",
            command="serve",
            cwd="/home/user/lemma",
            env={},
            claims=TokenClaims(user_id=owner),
            started_by=owner,
            restart_on_resume=True,
            process_id=process_id,
        )

    await record("before")
    (refused,) = await services.running(machine.id)
    await record("since")

    with pytest.raises(MachineConflict):
        await services.require_kept(refused)
    await services.forget(refused)
    (kept,) = await services.running(machine.id)
    assert kept.process_id == "since"
    await services.require_kept(kept)

    # Stopped since it was read, it is not brought back either.
    await services.stopped(machine.id, "since")
    with pytest.raises(MachineConflict):
        await services.require_kept(kept)
    await services.forget(kept)
    assert await services.running(machine.id) == []


async def test_a_conversations_folder_on_the_mac_is_not_a_machine(pod):
    """A ``host-<conversation>`` row is how My machine keeps a folder per
    conversation while it is this Mac. It is part of My machine, so a person
    still has exactly one machine of their own however many conversations ran
    on their Mac."""
    from app.modules.workspace.domain.host_execution import (
        host_sandbox_id,
        host_sandbox_slug,
    )
    from app.modules.workspace.domain.sandbox import SandboxKind, SandboxOwnerKind
    from app.modules.workspace.infrastructure.sandbox_repository import (
        SandboxRepository,
    )

    owner = pod["people"]["owner"]
    async with get_uow_factory()() as uow:
        for _ in range(2):
            conversation = uuid4()
            await SandboxRepository(uow).ensure_row(
                sandbox_id=host_sandbox_id(conversation),
                kind=SandboxKind.WORKSPACE,
                owner_kind=SandboxOwnerKind.USER,
                owner_id=owner,
                slug=host_sandbox_slug(conversation),
            )
        caller = MachineCaller(CallerKind.USER, user_id=owner, pod_id=pod["pod_id"])
        visible = await MachineResolver(uow).visible(caller, pod_ids=[])
        await uow.commit()
    assert [r.machine.name for r in visible] == ["me"]
