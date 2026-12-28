"""Every cell of the machine access rules that are not the authorizer's.

A person's default machine is theirs and every run they own that answers a
member; a connected machine is its owner's, and a pod's resource -- never
past use -- where shared. A pod machine is the core authorizer's to decide
(``test_pod_machine_authorization_e2e`` holds that against real roles and
grants); what is pure about it is the two limits on an app's page, and how
the resolver maps the authorizer's three answers onto a level.
"""

from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pytest

from app.modules.workspace.config import workspace_settings
from app.modules.workspace.domain.machine import (
    Capabilities,
    DEFAULT_MACHINE_SIZE,
    Machine,
    MachineBillingScope,
    MachineFabric,
    MachineKind,
    MachineTemplate,
    MachineVisibility,
)
from app.modules.workspace.domain.machine_access import (
    CallerKind,
    MachineAccess,
    MachineCaller,
    NO_APP,
    AppStanding,
    PodAccess,
    connected_machine_access,
    default_machine_access,
    pod_machine_access,
)
from app.modules.workspace.domain.machine_errors import (
    MachineNotFound,
    MachinePrivateAppsOnly,
)
from app.modules.workspace.services.machine_resolver import MachineResolver

pytestmark = pytest.mark.unit

OWNER = uuid4()
OTHER = uuid4()
POD = uuid4()
OTHER_POD = uuid4()
AGENT = uuid4()
FUNCTION = uuid4()
APP = uuid4()

NONE, STATUS, USE, MANAGE = (
    MachineAccess.NONE,
    MachineAccess.STATUS,
    MachineAccess.USE,
    MachineAccess.MANAGE,
)


def _machine(kind: MachineKind, visibility: MachineVisibility) -> Machine:
    pod_machine = kind is MachineKind.POD
    return Machine(
        id=uuid4(),
        kind=kind,
        name="me" if kind is MachineKind.DEFAULT else "qa",
        display_name="machine",
        template=MachineTemplate.WORKSPACE,
        size=DEFAULT_MACHINE_SIZE,
        fabric=MachineFabric.CONNECTED
        if kind is MachineKind.CONNECTED
        else MachineFabric.E2B,
        capabilities=Capabilities(),
        visibility=visibility,
        billing_scope=MachineBillingScope.ORG
        if pod_machine
        else MachineBillingScope.USER,
        owner_id=POD if pod_machine else OWNER,
        pod_id=POD if pod_machine else None,
    )


DEFAULT = _machine(MachineKind.DEFAULT, MachineVisibility.PRIVATE)
POD_MACHINE = _machine(MachineKind.POD, MachineVisibility.POD)
CONNECTED = _machine(MachineKind.CONNECTED, MachineVisibility.PRIVATE)
SHARED_CONNECTED = replace(
    _machine(MachineKind.CONNECTED, MachineVisibility.POD), pod_id=POD
)


def user(who=OWNER, pod=None):
    return MachineCaller(CallerKind.USER, user_id=who, pod_id=pod)


def app(who=OWNER, pod=POD):
    return MachineCaller(CallerKind.APP, user_id=who, pod_id=pod, app_id=APP)


def agent(who=OWNER, pod=POD):
    return MachineCaller(
        CallerKind.AGENT,
        user_id=who,
        pod_id=pod,
        workload_id=AGENT,
        conversation_id=uuid4(),
    )


def function(pod=POD, who=None):
    return MachineCaller(
        CallerKind.FUNCTION, user_id=who, pod_id=pod, workload_id=FUNCTION
    )


# --- the default machine (`me`) ------------------------------------------------

DEFAULT_MATRIX = [
    ("the person on their own machine", user(), True, MANAGE),
    ("someone else", user(OTHER), True, NONE),
    ("a run of theirs answering a member", agent(), True, USE),
    ("a run of theirs answering a contact or a pod", agent(), False, NONE),
    ("somebody else's run", agent(OTHER), True, NONE),
    ("a function, with a person behind it", function(who=OWNER), True, NONE),
    ("a function with nobody behind it", function(), True, NONE),
    ("an app nobody vouches for", app(), True, NONE),
]


@pytest.mark.parametrize(
    ("caller", "answers_member", "expected"),
    [row[1:] for row in DEFAULT_MATRIX],
    ids=[row[0] for row in DEFAULT_MATRIX],
)
def test_default_machine(caller, answers_member, expected):
    assert (
        default_machine_access(caller, DEFAULT, answers_member=answers_member)
        is expected
    )


ADMITTED = AppStanding(private=True, viewer_in_pod=True, publisher_may_use=True)

#: What an app's page may do with its viewer's own machine.
APP_ON_DEFAULT = [
    ("a private app of a pod they are in", app(), ADMITTED, USE),
    ("the same app, open to every account", app(), NO_APP, NONE),
    (
        "a public app, whoever views and published it",
        app(),
        replace(ADMITTED, private=False),
        NONE,
    ),
    (
        "a viewer outside its pod",
        app(),
        replace(ADMITTED, viewer_in_pod=False),
        NONE,
    ),
    (
        "published by somebody who may not use machines",
        app(),
        replace(ADMITTED, publisher_may_use=False),
        NONE,
    ),
    ("somebody else's machine", app(OTHER), ADMITTED, NONE),
]


@pytest.mark.parametrize(
    ("caller", "standing", "expected"),
    [row[1:] for row in APP_ON_DEFAULT],
    ids=[row[0] for row in APP_ON_DEFAULT],
)
def test_an_app_on_its_viewers_own_machine(caller, standing, expected):
    assert (
        default_machine_access(caller, DEFAULT, answers_member=False, app=standing)
        is expected
    )


def test_an_apps_standing_gives_nothing_to_anybody_else():
    assert (
        default_machine_access(
            function(who=OWNER), DEFAULT, answers_member=False, app=ADMITTED
        )
        is NONE
    )


# --- a pod machine: the authorizer's answer, and the app's limits ------------

EDITOR = PodAccess(manage=True, use=True, see=True)
USER_ROLE = PodAccess(use=True, see=True)
VIEWER = PodAccess(see=True)
OUTSIDER = PodAccess()

POD_MATRIX = [
    ("an editor manages", user(OTHER), EDITOR, MANAGE),
    ("a member who may use", user(OTHER), USER_ROLE, USE),
    ("a viewer sees status", user(OTHER), VIEWER, STATUS),
    ("not in the pod", user(OTHER), OUTSIDER, NONE),
    ("a granted agent uses", agent(), USER_ROLE, USE),
    ("an ungranted agent", agent(), OUTSIDER, NONE),
    ("an app as an editor only uses", app(OTHER), EDITOR, USE),
    ("an app as a viewer sees", app(OTHER), VIEWER, STATUS),
    ("an app of another pod", app(OTHER, pod=OTHER_POD), EDITOR, NONE),
    ("an app with no pod", app(OTHER, pod=None), EDITOR, NONE),
]


@pytest.mark.parametrize(
    ("caller", "pod", "expected"),
    [row[1:] for row in POD_MATRIX],
    ids=[row[0] for row in POD_MATRIX],
)
def test_pod_machine(caller, pod, expected):
    assert (
        pod_machine_access(caller, POD_MACHINE, pod, app=AppStanding(private=True))
        is expected
    )


def test_an_app_open_to_every_account_only_sees_a_pod_machine():
    assert pod_machine_access(app(OTHER), POD_MACHINE, EDITOR) is STATUS
    assert pod_machine_access(app(OTHER), POD_MACHINE, OUTSIDER) is NONE


# --- a connected machine ---------------------------------------------------------

CONNECTED_MATRIX = [
    ("its owner", user(), CONNECTED, OUTSIDER, MANAGE),
    ("someone else, unshared", user(OTHER), CONNECTED, EDITOR, NONE),
    ("an agent, unshared", agent(), CONNECTED, USER_ROLE, NONE),
    ("an app never", app(), CONNECTED, EDITOR, NONE),
    ("an app never, shared", app(OTHER), SHARED_CONNECTED, EDITOR, NONE),
    (
        "a pod editor on a shared laptop only uses",
        user(OTHER),
        SHARED_CONNECTED,
        EDITOR,
        USE,
    ),
    ("a pod viewer on a shared laptop", user(OTHER), SHARED_CONNECTED, VIEWER, STATUS),
    (
        "a granted agent on a shared laptop",
        agent(OTHER),
        SHARED_CONNECTED,
        USER_ROLE,
        USE,
    ),
    (
        "an ungranted agent on a shared laptop",
        agent(OTHER),
        SHARED_CONNECTED,
        OUTSIDER,
        NONE,
    ),
    (
        "a granted function on a shared laptop",
        function(),
        SHARED_CONNECTED,
        USER_ROLE,
        USE,
    ),
]


@pytest.mark.parametrize(
    ("caller", "machine", "pod", "expected"),
    [row[1:] for row in CONNECTED_MATRIX],
    ids=[row[0] for row in CONNECTED_MATRIX],
)
def test_connected_machine(caller, machine, pod, expected):
    assert connected_machine_access(caller, machine, pod) is expected


# --- the resolver puts them together -----------------------------------------


class _Facts:
    def __init__(
        self,
        *,
        member: bool = True,
        pod: PodAccess = OUTSIDER,
        reads_outside: bool = False,
        app: AppStanding = NO_APP,
    ) -> None:
        self.app = app
        self.member = member
        self.pod = pod
        self.reads_outside = reads_outside
        self.asked: list[str] = []

    async def answers_member(self, caller: MachineCaller) -> bool:
        self.asked.append("audience")
        return self.member

    async def pod_access(self, caller: MachineCaller, machine: Machine) -> PodAccess:
        self.asked.append("authorizer")
        return self.pod

    async def pods_named(self, caller: MachineCaller, name: str) -> list:
        self.asked.append("pod names")
        return []

    async def held_for_outside_text(self, caller: MachineCaller) -> bool:
        self.asked.append("outside text")
        return self.reads_outside

    async def app_standing(self, caller: MachineCaller) -> AppStanding:
        self.asked.append("app")
        return self.app


class _NoDatabase:
    """``decide`` reads no rows: anything touching the session fails the test."""

    session = None


def _resolver(facts: _Facts) -> MachineResolver:
    return MachineResolver(_NoDatabase(), facts=facts)  # type: ignore[arg-type]


async def test_a_pod_machine_is_the_authorizers_to_decide():
    facts = _Facts(pod=USER_ROLE)

    assert await _resolver(facts).decide(agent(), POD_MACHINE) is USE
    assert facts.asked == ["authorizer"]


async def test_the_persons_own_machine_never_asks_the_authorizer():
    facts = _Facts(member=True, pod=EDITOR)

    assert await _resolver(facts).decide(user(), DEFAULT) is MANAGE
    assert await _resolver(facts).decide(agent(), DEFAULT) is USE
    assert "authorizer" not in facts.asked


async def test_an_outsider_run_is_refused_the_persons_own_machine():
    facts = _Facts(member=False)

    assert await _resolver(facts).decide(agent(), DEFAULT) is NONE


async def test_somebody_elses_run_is_refused_without_reading_its_conversation():
    facts = _Facts(member=True)

    assert await _resolver(facts).decide(agent(OTHER), DEFAULT) is NONE
    assert facts.asked == []


async def test_an_apps_standing_is_asked_only_of_an_app():
    facts = _Facts(pod=USER_ROLE, app=ADMITTED)

    assert await _resolver(facts).decide(app(), DEFAULT) is USE
    assert "app" in facts.asked
    facts.asked.clear()
    await _resolver(facts).decide(user(), DEFAULT)
    await _resolver(facts).decide(agent(), POD_MACHINE)
    assert "app" not in facts.asked


async def test_no_app_runs_anything_on_the_persons_own_computer(monkeypatch):
    """On Desktop with the Linux sandbox off, `me` is the Mac itself."""
    monkeypatch.setattr(workspace_settings, "provider", "lemma_local")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", False)

    assert await _resolver(_Facts(app=ADMITTED)).decide(app(), DEFAULT) is NONE
    # A pod machine is in the VM or a cloud, never that computer.
    facts = _Facts(pod=EDITOR, app=ADMITTED)
    assert await _resolver(facts).decide(app(), POD_MACHINE) is USE
    assert await _resolver(_Facts()).decide(user(), DEFAULT) is MANAGE


async def test_a_public_app_is_told_why_whichever_machine_it_names():
    for ref in ("me", "pod:qa", str(uuid4())):
        with pytest.raises(MachinePrivateAppsOnly) as refused:
            await _resolver(_Facts(pod=EDITOR)).resolve(ref, app())
        assert refused.value.code == "MACHINE_PRIVATE_APPS_ONLY"


def test_not_found_is_what_a_refusal_reads_as():
    from app.modules.workspace.services.machine_resolver import _require
    from app.modules.workspace.domain.machine import MachineRef

    with pytest.raises(MachineNotFound):
        _require(NONE, USE, MachineRef.parse("pod:qa"))


# --- a run reading what people outside the pod wrote --------------------------


async def test_a_run_reading_outside_text_is_held_on_the_persons_own_machine():
    """`me` is decided without the authorizer, and still held as a pod machine
    is: seen, not used, until the person approves."""
    from app.modules.workspace.domain.machine_errors import MachineHeldForApproval

    facts = _Facts(member=True, reads_outside=True)
    resolver = _resolver(facts)
    resolver._find = _found(DEFAULT)  # type: ignore[method-assign]

    assert await resolver.decide(agent(), DEFAULT) is STATUS
    with pytest.raises(MachineHeldForApproval) as held:
        await resolver.resolve("me", agent(), need=USE)
    assert held.value.code == "OUTSIDE_TEXT_REQUIRES_APPROVAL"
    assert held.value.details == {"permission_ids": ["machine.use"]}


async def test_a_run_with_nothing_from_outside_uses_the_persons_own_machine():
    facts = _Facts(member=True, reads_outside=False)

    assert await _resolver(facts).decide(agent(), DEFAULT) is USE


async def test_the_person_themself_is_never_held_on_their_own_machine():
    facts = _Facts(reads_outside=True)

    assert await _resolver(facts).decide(user(), DEFAULT) is MANAGE
    assert "outside text" not in facts.asked


async def test_a_held_pod_machine_asks_for_approval_rather_than_vanishing():
    from app.modules.workspace.domain.machine_errors import MachineHeldForApproval

    facts = _Facts(pod=PodAccess(see=True, held=True))
    resolver = _resolver(facts)
    resolver._find = _found(POD_MACHINE)  # type: ignore[method-assign]

    with pytest.raises(MachineHeldForApproval):
        await resolver.resolve("pod:qa", agent(), need=USE)
    status = await resolver.resolve("pod:qa", agent(), need=STATUS)
    assert status.access is STATUS


def _found(machine: Machine):
    async def find(ref, caller):
        return machine

    return find


def test_a_workload_refused_a_machine_is_told_about_the_grant():
    """A run sees a pod machine only through its own grant, and the refusal
    reads as not found -- so the message names the grant it is missing."""
    from app.modules.workspace.services.machine_resolver import _require
    from app.modules.workspace.domain.machine import MachineRef

    with pytest.raises(MachineNotFound, match="machine.use"):
        _require(NONE, USE, MachineRef.parse("pod:qa"), caller=function())
    with pytest.raises(MachineNotFound, match="machine.use"):
        _require(NONE, USE, MachineRef.parse("pod:qa"), caller=agent())
    with pytest.raises(MachineNotFound) as refused:
        _require(NONE, USE, MachineRef.parse("pod:qa"), caller=user())
    assert "machine.use" not in str(refused.value)
