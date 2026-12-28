"""The credential a process started over HTTP carries, per caller kind.

`POST /machines/{ref}/processes` used to mint a full session for whoever
called: an app page got its viewer's, an agent's delegated token became the
person's unscoped one, and a person-less function run got the machine
creator's. Each case here is one of those, held to "the caller's own
authority, never more".
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from app.core.authorization.delegation import (
    DEFAULT_POD_AGENT_NAME,
    AppOrigin,
    DelegationClaims,
    DelegationClaimsError,
    WorkloadPrincipalType,
    parse_delegation_claims,
)
from app.modules.identity.infrastructure.supertokens_auth.token_factory import (
    build_delegation_claims,
    validate_delegation_claims_payload,
)
from app.modules.workspace.api.controllers.machine_dependencies import (
    caller_from_principal,
)
from app.modules.workspace.domain.machine_access import CallerKind, MachineCaller
from app.modules.workspace.domain.machine_errors import MachineAccessDenied
from app.modules.workspace.services.machine_process_credentials import (
    process_env_for,
)
from app.modules.workspace.services.machine_service_starter import starter_of
from app.modules.workspace.services.machine_services import (
    TokenClaims,
)

pytestmark = pytest.mark.asyncio

POD = uuid4()
PERSON = uuid4()
AGENT = uuid4()


class _Minter:
    """Records what it was asked to mint; the token is a function of it."""

    def __init__(self) -> None:
        self.calls: list[tuple[tuple, dict]] = []

    async def __call__(self, user_id, pod_id, **kwargs) -> dict[str, str]:
        self.calls.append(((user_id, pod_id), kwargs))
        env = {"LEMMA_USER_ID": str(user_id), "LEMMA_BASE_URL": "http://api"}
        if kwargs.get("with_token", True):
            env["LEMMA_TOKEN"] = f"minted-for-{kwargs.get('workload_type')}"
        return env


def _claims(
    actor_type: WorkloadPrincipalType, *, scope=("pod:read",)
) -> DelegationClaims:
    session = uuid4()
    return DelegationClaims(
        actor_type=actor_type,
        actor_id=AGENT,
        actor_name="qa",
        pod_id=POD,
        session_id=str(session),
        scope=list(scope),
        invoked_by_user_id=PERSON,
        delegation_version=1,
    )


async def _env(caller: MachineCaller, minter: _Minter, **overrides):
    arguments = {
        "machine_pod_id": None,
        "get_env_vars": minter,
        "delegation_claims": None,
        "function_run_claims": None,
        "function_run_token": None,
        "delegated_tokens_enabled": True,
    }
    arguments.update(overrides)
    env, _claims_minted = await process_env_for(caller, **arguments)
    return env


async def _claims_for(caller: MachineCaller, minter: _Minter, **overrides):
    arguments = {
        "machine_pod_id": None,
        "get_env_vars": minter,
        "delegation_claims": None,
        "function_run_claims": None,
        "function_run_token": None,
        "delegated_tokens_enabled": True,
    }
    arguments.update(overrides)
    _env_minted, claims = await process_env_for(caller, **arguments)
    return claims


@pytest.mark.parametrize("machine_pod_id", [None, POD], ids=["own", "pod"])
async def test_an_apps_process_is_pinned_to_the_apps_pod(machine_pod_id) -> None:
    """On the viewer's own machine as on the pod's: the page acts for them in
    its pod and nowhere else."""
    minter = _Minter()
    app = MachineCaller(
        CallerKind.APP,
        user_id=PERSON,
        pod_id=POD,
        app=AppOrigin(app_id=uuid4()),
    )

    env = await _env(app, minter, machine_pod_id=machine_pod_id)
    claims = await _claims_for(app, minter, machine_pod_id=machine_pod_id)

    assert env["LEMMA_TOKEN"] == "minted-for-AGENT"
    (user_id, pod_id), kwargs = minter.calls[0]
    assert (user_id, pod_id) == (PERSON, POD)
    assert kwargs["workload_id"] == POD, "the pod's own agent"
    assert kwargs["app"] == app.app, "and the app behind it"
    # And a service it leaves is asked about, at a restart, as that app's.
    assert claims is not None
    kept = TokenClaims.from_json(claims.to_json())
    assert starter_of(kept, PERSON) == app


async def test_what_an_app_started_is_that_app_when_its_token_is_used() -> None:
    """The token is the pod agent's. Read as only that, it could ask for the
    git credential, or the browser, that the page itself is refused."""
    app = AppOrigin(app_id=uuid4())
    minted = build_delegation_claims(
        workload_type="AGENT",
        workload_id=POD,
        pod_id=POD,
        session_id=str(uuid4()),
        invoked_by_user_id=PERSON,
        workload_name=DEFAULT_POD_AGENT_NAME,
        app=app,
    )

    # Through the same normalising a session's payload goes through.
    claims = parse_delegation_claims(validate_delegation_claims_payload(minted))
    caller = caller_from_principal(user_id=PERSON, delegation_claims=claims)

    assert caller == MachineCaller(CallerKind.APP, user_id=PERSON, pod_id=POD, app=app)
    # And what it starts in turn is still the app's.
    again = await _claims_for(caller, _Minter(), delegation_claims=claims)
    assert again is not None and again.app == app


async def test_a_token_naming_an_app_badly_is_refused_not_read_as_no_app() -> None:
    minted = build_delegation_claims(
        workload_type="AGENT",
        workload_id=POD,
        pod_id=POD,
        session_id=str(uuid4()),
        invoked_by_user_id=PERSON,
        app=AppOrigin(app_id=uuid4()),
    )

    with pytest.raises(DelegationClaimsError):
        parse_delegation_claims(minted | {"gpy_app_id": "not-an-id"})


async def test_a_token_with_an_app_behind_it_has_a_version_of_its_own() -> None:
    """An older release skips the app's claims. The version it does read is
    what makes it refuse the token rather than take it for the pod agent's."""

    def minted(app: AppOrigin | None) -> dict[str, object]:
        return build_delegation_claims(
            workload_type="AGENT",
            workload_id=POD,
            pod_id=POD,
            session_id=str(uuid4()),
            invoked_by_user_id=PERSON,
            app=app,
        )

    plain, for_an_app = minted(None), minted(AppOrigin(app_id=uuid4()))

    assert plain["gpy_delegation_version"] == 1
    assert for_an_app["gpy_delegation_version"] != 1
    for swapped in (
        for_an_app | {"gpy_delegation_version": 1},
        plain | {"gpy_delegation_version": for_an_app["gpy_delegation_version"]},
    ):
        with pytest.raises(DelegationClaimsError):
            parse_delegation_claims(swapped)


async def test_an_older_release_can_mint_nothing_for_an_apps_service() -> None:
    """After a rollback the row is still there, and older code reads it without
    its ``app``: it must not bring the app's command back as the pod's agent."""
    kept = TokenClaims(
        user_id=PERSON,
        pod_id=POD,
        workload_type="AGENT",
        workload_id=POD,
        app=AppOrigin(app_id=uuid4()),
    ).to_json()

    with pytest.raises(DelegationClaimsError):
        parse_delegation_claims(
            build_delegation_claims(
                workload_type=str(kept["workload_type"]),
                workload_id=POD,
                pod_id=POD,
                session_id=str(uuid4()),
                invoked_by_user_id=PERSON,
            )
        )
    assert TokenClaims.from_json(kept).workload_type == "AGENT"


@pytest.mark.parametrize("missing", ["user_id", "pod_id", "app"])
async def test_an_app_nobody_could_place_starts_nothing(missing) -> None:
    minter = _Minter()
    app = AppOrigin(app_id=uuid4())
    known = {"user_id": PERSON, "pod_id": POD, "app": app} | {missing: None}

    with pytest.raises(MachineAccessDenied):
        await _env(MachineCaller(CallerKind.APP, **known), minter, machine_pod_id=POD)
    assert minter.calls == [], "nothing was minted"


@pytest.mark.parametrize(
    "overrides",
    [{}, {"token_pod_id": POD, "delegated_tokens_enabled": False}],
    ids=["no pod named", "no pinned token to give"],
)
async def test_a_persons_own_process_is_never_given_their_session(overrides) -> None:
    """On their own machine it runs all the same, signed in to nothing. Agents
    and private apps run there too and read its environment."""
    minter = _Minter()
    person = MachineCaller(CallerKind.USER, user_id=PERSON)

    env = await _env(person, minter, **overrides)
    claims = await _claims_for(person, minter, **overrides)

    assert "LEMMA_TOKEN" not in env
    assert all(kwargs == {"with_token": False} for _, kwargs in minter.calls)
    assert claims is not None and claims.workload_type is None


async def test_a_pods_machine_is_its_own_pods_whatever_was_asked() -> None:
    minter = _Minter()

    await _env(
        MachineCaller(CallerKind.USER, user_id=PERSON),
        minter,
        machine_pod_id=POD,
        token_pod_id=uuid4(),
    )

    assert minter.calls[0][0] == (PERSON, POD)


@pytest.mark.parametrize("where", ["machine_pod_id", "token_pod_id"])
async def test_a_persons_process_gets_a_token_pinned_to_one_pod(where) -> None:
    """The machine's pod, or on their own the one they started it from. What
    shares the machine reads its environment: the token is the pod's own agent
    acting for the person, never their whole session."""
    minter = _Minter()

    env = await _env(
        MachineCaller(CallerKind.USER, user_id=PERSON), minter, **{where: POD}
    )

    assert env["LEMMA_TOKEN"] == "minted-for-AGENT"
    (user_id, pod_id), kwargs = minter.calls[0]
    assert (user_id, pod_id) == (PERSON, POD)
    assert kwargs["workload_type"] == "AGENT"
    assert kwargs["workload_id"] == POD, "the pod's own agent is known by its pod"
    assert kwargs["workload_name"] == DEFAULT_POD_AGENT_NAME
    assert kwargs["session_id"]


@pytest.mark.parametrize("where", ["machine_pod_id", "token_pod_id"])
async def test_a_persons_service_restarts_pinned_to_the_same_pod(where) -> None:
    person = MachineCaller(CallerKind.USER, user_id=PERSON)
    claims = await _claims_for(person, _Minter(), **{where: POD})

    assert claims is not None
    assert (claims.pod_id, claims.workload_type, claims.workload_id) == (
        POD,
        "AGENT",
        POD,
    )
    kept = TokenClaims.from_json(claims.to_json())
    assert kept == claims
    # Asked of the person, not of the agent whose token it is: a run with no
    # conversation is never given a person's own machine.
    assert starter_of(kept, PERSON) == person


async def test_a_person_on_a_pod_machine_is_refused_when_no_pinned_token_exists() -> (
    None
):
    """Delegated tokens off: the only token left is the person's whole session."""
    minter = _Minter()

    with pytest.raises(MachineAccessDenied):
        await _env(
            MachineCaller(CallerKind.USER, user_id=PERSON),
            minter,
            machine_pod_id=POD,
            delegated_tokens_enabled=False,
        )
    assert minter.calls == []


async def test_an_agent_gets_the_same_delegation_claims_and_no_wider() -> None:
    minter = _Minter()
    claims = _claims(WorkloadPrincipalType.AGENT)
    caller = MachineCaller(
        CallerKind.AGENT,
        user_id=PERSON,
        pod_id=POD,
        workload_id=AGENT,
        conversation_id=UUID(claims.session_id),
    )

    env = await _env(caller, minter, delegation_claims=claims)

    assert env["LEMMA_TOKEN"] == "minted-for-AGENT"
    (user_id, pod_id), kwargs = minter.calls[0]
    assert (user_id, pod_id) == (PERSON, POD)
    assert kwargs == {
        "workload_type": "AGENT",
        "workload_id": AGENT,
        "workload_name": "qa",
        "scope": ["pod:read"],
        "session_id": claims.session_id,
        "conversation_id": UUID(claims.session_id),
    }


async def test_a_delegated_function_keeps_its_function_claims() -> None:
    minter = _Minter()
    claims = _claims(WorkloadPrincipalType.FUNCTION)
    caller = MachineCaller(
        CallerKind.FUNCTION, user_id=PERSON, pod_id=POD, workload_id=AGENT
    )

    env = await _env(caller, minter, delegation_claims=claims)

    assert env["LEMMA_TOKEN"] == "minted-for-FUNCTION"


async def test_a_personless_function_run_carries_its_own_run_token() -> None:
    minter = _Minter()
    run = SimpleNamespace(pod_id=POD, function_id=AGENT)
    caller = MachineCaller(
        CallerKind.FUNCTION, user_id=None, pod_id=POD, workload_id=AGENT
    )

    env = await _env(
        caller, minter, function_run_claims=run, function_run_token="lfr_run-token"
    )

    assert env["LEMMA_TOKEN"] == "lfr_run-token"
    assert "LEMMA_USER_ID" not in env, "the run acts for nobody"
    assert minter.calls[0][1] == {"with_token": False}, "no session was minted"


@pytest.mark.parametrize(
    ("caller", "overrides"),
    [
        # A workload whose claims cannot be read is refused, not upgraded.
        (
            MachineCaller(CallerKind.AGENT, user_id=PERSON, workload_id=AGENT),
            {},
        ),
        # Delegation switched off: minting would be an unscoped session.
        (
            MachineCaller(CallerKind.AGENT, user_id=PERSON, workload_id=AGENT),
            {
                "delegation_claims": _claims(WorkloadPrincipalType.AGENT),
                "delegated_tokens_enabled": False,
            },
        ),
        # A person-less run without its token.
        (MachineCaller(CallerKind.FUNCTION, user_id=None), {}),
        # A person-less caller that is not a function.
        (
            MachineCaller(CallerKind.AGENT, user_id=None),
            {"function_run_token": "lfr_x"},
        ),
        # A "person" whose request carried a workload's claims.
        (
            MachineCaller(CallerKind.USER, user_id=PERSON),
            {"delegation_claims": _claims(WorkloadPrincipalType.AGENT)},
        ),
    ],
)
async def test_a_caller_whose_claims_cannot_be_built_is_refused(
    caller, overrides
) -> None:
    minter = _Minter()
    with pytest.raises(MachineAccessDenied):
        await _env(caller, minter, **overrides)
    assert minter.calls == [], "nothing was minted for a refused caller"


async def test_a_service_restart_is_minted_exactly_what_its_start_was() -> None:
    """A service started by an agent comes back with the agent's claims, and one
    started by a person-less run comes back with no token at all -- never the
    person's whole session."""
    claims = _claims(WorkloadPrincipalType.AGENT)
    agent = MachineCaller(
        CallerKind.AGENT,
        user_id=PERSON,
        pod_id=POD,
        workload_id=AGENT,
        conversation_id=UUID(claims.session_id),
    )

    stored = await _claims_for(agent, _Minter(), delegation_claims=claims)

    assert stored is not None
    assert (stored.user_id, stored.pod_id) == (PERSON, POD)
    assert (stored.workload_type, stored.workload_id) == ("AGENT", AGENT)
    assert stored.scope == ("pod:read",)
    assert stored.session_id == claims.session_id
    assert TokenClaims.from_json(stored.to_json()) == stored

    run = SimpleNamespace(pod_id=POD, function_id=AGENT)
    headless = MachineCaller(
        CallerKind.FUNCTION, user_id=None, pod_id=POD, workload_id=AGENT
    )
    assert (
        await _claims_for(
            headless, _Minter(), function_run_claims=run, function_run_token="lfr_x"
        )
        is None
    )
