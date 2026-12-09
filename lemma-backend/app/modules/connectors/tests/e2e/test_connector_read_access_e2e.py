"""``connector.read``, reading a pod connector, and moving one, over HTTP.

An agent granted ``connector.read`` runs the operations labelled ``read``, and
is refused everything else with the ``connector.use`` refusal a grant card
offers -- an unlabelled operation included, and the raw passthrough whatever
method it names. It is shown only what it could run, in the listing and the
detail alike, the connector says so (``can_read`` without ``can_use``), and it
can read the connector it was granted without ``pod.read``, never its sharer's
email -- an agent or a function run alike. An editor can move a connector to another installation of the same
connector -- the same server, for an install that names one -- and its grants
stay, but not while a schedule listens through it.
"""

from __future__ import annotations

from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from starlette import status

from app.modules.connectors.infrastructure.models.auth_config import AuthConfig
from app.modules.connectors.infrastructure.models.connector import Connector
from app.modules.connectors.infrastructure.models.connector_operation import (
    ConnectorOperation,
)
from app.modules.connectors.tests.e2e.test_pod_connectors_e2e import (
    _EXECUTOR,
    World,
    _connect,
    _echo_the_credential,
    _world,
)
from app.modules.identity.infrastructure.supertokens_auth.helpers import get_user_token
from app.modules.identity.infrastructure.supertokens_auth.token_factory import (
    build_delegation_claims,
)
from app.modules.schedule.infrastructure.models.schedule import Schedule

pytestmark = pytest.mark.e2e


async def _label(db_session, world: World) -> str:
    """Three more operations on the world's connector: a read, a write and the
    raw passthrough. ``echo`` stays unlabelled."""
    install = await db_session.get(AuthConfig, UUID(world.auth_config_id))
    connector_id = install.connector_id
    for name, access, execution in (
        ("list_things", "read", {"kind": "http", "method": "GET", "path": "/t"}),
        ("create_thing", "write", {"kind": "http", "method": "POST", "path": "/t"}),
        ("http_request", "unknown", {"kind": "http", "mode": "raw"}),
    ):
        db_session.add(
            ConnectorOperation(
                id=f"{connector_id}:{name}",
                connector_id=connector_id,
                name=name,
                provider_operation_name=name,
                description=name,
                input_schema={"type": "object"},
                output_schema={"type": "object"},
                execution=execution,
                access=access,
            )
        )
    await db_session.commit()
    return connector_id


async def _reader_agent(scenario, world: World, slug: str) -> dict[str, str]:
    agent = await scenario.create_agent()
    await scenario.replace_agent_resource_grants(
        agent_name=agent["name"],
        grants=[
            {
                "resource_type": "connector",
                "resource_name": slug,
                "permission_ids": ["connector.read"],
            }
        ],
    )
    return await scenario.delegated_agent_headers(user=world.alice, agent=agent)


async def _run(world: World, slug: str, operation: str, headers, payload=None):
    with patch(_EXECUTOR, new=_echo_the_credential):
        return await world.scenario.async_client.post(
            f"/pods/{world.pod_id}/connectors/{slug}/operations/{operation}/execute",
            headers=headers,
            json={"payload": payload or {}},
        )


async def test_a_reader_runs_only_what_reads(scenario, db_session):
    world = await _world(scenario, db_session)
    await _label(db_session, world)
    await _connect(db_session, world, world.alice, "alice-key")
    assert (await world.declare("crm", "PER_MEMBER")).status_code == 201
    headers = await _reader_agent(scenario, world, "crm")

    read = await _run(world, "crm", "list_things", headers)
    assert read.status_code == 200, read.text
    assert read.json()["result"] == {"ran_as": "alice-key"}

    for operation, payload in (
        ("create_thing", None),
        ("echo", None),
        ("http_request", {"method": "DELETE", "path": "/t/1"}),
        # The caller names the path: Slack's Web API posts on a GET.
        ("http_request", {"method": "GET", "path": "/chat.postMessage"}),
    ):
        refused = await _run(world, "crm", operation, headers, payload)
        assert refused.status_code == status.HTTP_403_FORBIDDEN, refused.text
        details = refused.json()["details"]
        assert details["permission_ids"][0] == "connector.use"
        assert details["pod_connector"] == "crm"
        assert details["operation"] == operation


async def test_a_reader_is_shown_only_what_it_could_run(scenario, db_session):
    world = await _world(scenario, db_session)
    await _label(db_session, world)
    assert (await world.declare("crm", "PER_MEMBER")).status_code == 201
    headers = await _reader_agent(scenario, world, "crm")

    listed = await scenario.async_client.get(
        f"/pods/{world.pod_id}/connectors/crm/operations", headers=headers
    )
    assert listed.status_code == 200, listed.text
    names = sorted(item["name"] for item in listed.json()["items"])
    assert names == ["list_things"]

    def detail(operation: str):
        return scenario.async_client.get(
            f"/pods/{world.pod_id}/connectors/crm/operations/{operation}",
            headers=headers,
        )

    assert (await detail("list_things")).status_code == 200
    for hidden in ("create_thing", "http_request", "echo"):
        refused = await detail(hidden)
        assert refused.status_code == status.HTTP_404_NOT_FOUND, refused.text

    # A member holding `connector.use` still sees every one.
    everything = await world.call(
        "GET", f"/pods/{world.pod_id}/connectors/crm/operations", world.alice
    )
    assert len(everything.json()["items"]) == 4
    assert (
        await world.call(
            "GET",
            f"/pods/{world.pod_id}/connectors/crm/operations/create_thing",
            world.alice,
        )
    ).status_code == 200


async def test_a_reader_is_told_it_may_read_and_not_use(scenario, db_session):
    world = await _world(scenario, db_session)
    await _connect(db_session, world, world.alice, "alice-key")
    assert (await world.declare("crm", "PER_MEMBER")).status_code == 201
    headers = await _reader_agent(scenario, world, "crm")

    as_reader = await scenario.async_client.get(
        f"/pods/{world.pod_id}/connectors/crm", headers=headers
    )
    assert as_reader.status_code == 200, as_reader.text
    assert as_reader.json()["can_use"] is False
    assert as_reader.json()["can_read"] is True

    as_member = await world.call(
        "GET", f"/pods/{world.pod_id}/connectors/crm", world.alice
    )
    assert as_member.json()["can_use"] is True
    assert as_member.json()["can_read"] is True


async def test_a_workload_reads_the_connector_it_was_granted(scenario, db_session):
    world = await _world(scenario, db_session)
    alice_account = await _connect(db_session, world, world.alice, "alice-key")
    shared = await world.call(
        "POST",
        f"/pods/{world.pod_id}/connector-accounts",
        world.alice,
        json={"account_id": alice_account, "visibility": "POD"},
    )
    assert shared.status_code == 201, shared.text
    declared = await world.declare(
        "telemetry", "SHARED", shared_pod_account_id=shared.json()["id"]
    )
    assert declared.status_code == 201, declared.text
    assert (await world.declare("other", "PER_MEMBER")).status_code == 201
    agent = await scenario.create_agent()
    headers = await scenario.delegated_agent_headers(user=world.alice, agent=agent)

    ungranted = await scenario.async_client.get(
        f"/pods/{world.pod_id}/connectors/telemetry", headers=headers
    )
    assert ungranted.status_code == status.HTTP_403_FORBIDDEN, ungranted.text

    await scenario.replace_agent_resource_grants(
        agent_name=agent["name"],
        grants=[
            {
                "resource_type": "connector",
                "resource_name": "telemetry",
                "permission_ids": ["connector.read"],
            }
        ],
    )
    one = await scenario.async_client.get(
        f"/pods/{world.pod_id}/connectors/telemetry", headers=headers
    )
    assert one.status_code == 200, one.text
    account = one.json()["shared_account"]
    assert account["owner_user_id"] == world.alice["id"]
    assert account["email"] is None and account["display_name"] is None
    listed = await scenario.async_client.get(
        f"/pods/{world.pod_id}/connectors", headers=headers
    )
    assert listed.status_code == 200, listed.text
    assert [item["slug"] for item in listed.json()["items"]] == ["telemetry"]
    # Not granted, so not there: the same answer as a slug naming nothing.
    other = await scenario.async_client.get(
        f"/pods/{world.pod_id}/connectors/other", headers=headers
    )
    assert other.status_code == status.HTTP_403_FORBIDDEN, other.text


async def _reader_function(world: World, slug: str) -> dict[str, str]:
    """A function run's headers, its function granted only ``connector.read``
    on ``slug`` -- what ``pod.connectors.get(slug)`` sends from inside it."""
    owner = world.scenario.owner_client
    name = f"reader-{uuid4().hex[:8]}"
    created = await owner.post(
        f"/pods/{world.pod_id}/functions",
        json={"name": name, "description": "connector read access e2e"},
    )
    assert created.status_code == status.HTTP_201_CREATED, created.text
    granted = await owner.put(
        f"/pods/{world.pod_id}/functions/{name}/permissions",
        json={
            "grants": [
                {
                    "resource_type": "connector",
                    "resource_name": slug,
                    "permission_ids": ["connector.read"],
                }
            ]
        },
    )
    assert granted.status_code == status.HTTP_200_OK, granted.text
    claims = build_delegation_claims(
        workload_type="function",
        workload_id=UUID(created.json()["id"]),
        workload_name=name,
        pod_id=UUID(world.pod_id),
        session_id=f"connector-read-{uuid4().hex}",
        invoked_by_user_id=UUID(world.alice["id"]),
    )
    token = await get_user_token(UUID(world.alice["id"]), delegation_claims=claims)
    return {"Authorization": f"Bearer {token}"}


async def test_a_function_reads_the_connector_it_may_only_read(scenario, db_session):
    world = await _world(scenario, db_session)
    alice_account = await _connect(db_session, world, world.alice, "alice-key")
    shared = await world.call(
        "POST",
        f"/pods/{world.pod_id}/connector-accounts",
        world.alice,
        json={"account_id": alice_account, "visibility": "POD"},
    )
    assert shared.status_code == 201, shared.text
    declared = await world.declare(
        "telemetry", "SHARED", shared_pod_account_id=shared.json()["id"]
    )
    assert declared.status_code == 201, declared.text
    assert (await world.declare("other", "PER_MEMBER")).status_code == 201
    headers = await _reader_function(world, "telemetry")

    one = await scenario.async_client.get(
        f"/pods/{world.pod_id}/connectors/telemetry", headers=headers
    )

    assert one.status_code == 200, one.text
    body = one.json()
    assert body["slug"] == "telemetry"
    assert body["can_read"] is True
    assert body["can_use"] is False
    account = body["shared_account"]
    assert account["email"] is None and account["display_name"] is None
    listed = await scenario.async_client.get(
        f"/pods/{world.pod_id}/connectors", headers=headers
    )
    assert listed.status_code == 200, listed.text
    assert [item["slug"] for item in listed.json()["items"]] == ["telemetry"]
    other = await scenario.async_client.get(
        f"/pods/{world.pod_id}/connectors/other", headers=headers
    )
    assert other.status_code == status.HTTP_403_FORBIDDEN, other.text


async def _second_install(
    db_session,
    world: World,
    *,
    connector_id: str,
    status_: str = "ACTIVE",
    config: dict[str, str] | None = None,
) -> str:
    install = AuthConfig(
        organization_id=UUID(world.scenario.org_id),
        connector_id=connector_id,
        kind="http",
        config_source="SYSTEM_DEFAULT",
        status=status_,
        name=f"{connector_id}-{uuid4().hex[:6]}",
        config=config,
    )
    db_session.add(install)
    await db_session.commit()
    return str(install.id)


async def test_a_connector_moves_to_another_installation_keeping_its_grants(
    scenario, db_session
):
    world = await _world(scenario, db_session)
    connector_id = await _label(db_session, world)
    alice_account = await _connect(db_session, world, world.alice, "alice-key")
    shared = await world.call(
        "POST",
        f"/pods/{world.pod_id}/connector-accounts",
        world.alice,
        json={"account_id": alice_account, "visibility": "POD"},
    )
    declared = await world.declare(
        "crm", "SHARED", shared_pod_account_id=shared.json()["id"]
    )
    assert declared.status_code == 201, declared.text
    agent = await scenario.create_agent()
    await scenario.replace_agent_resource_grants(
        agent_name=agent["name"],
        grants=[
            {
                "resource_type": "connector",
                "resource_name": "crm",
                "permission_ids": ["connector.use"],
            }
        ],
    )
    target = await _second_install(db_session, world, connector_id=connector_id)

    moved = await world.call(
        "PATCH",
        f"/pods/{world.pod_id}/connectors/crm",
        world.editor,
        json={"auth_config_id": target},
    )

    assert moved.status_code == 200, moved.text
    body = moved.json()
    assert body["auth_config_id"] == target
    # The shared account was on the old installation: it is let go.
    assert body["shared_pod_account_id"] is None
    assert body["status"] == "NEEDS_ACCOUNT"
    grants = await scenario.owner_client.get(
        f"/pods/{world.pod_id}/agents/{agent['name']}/permissions"
    )
    assert grants.status_code == 200, grants.text
    assert any(
        grant["resource_type"] == "connector"
        and grant["resource_name"] == "crm"
        and "connector.use" in grant["permission_ids"]
        for grant in grants.json()["grants"]
    ), grants.text


async def test_a_connector_moves_only_to_a_usable_installation_of_itself(
    scenario, db_session
):
    world = await _world(scenario, db_session)
    connector_id = await _label(db_session, world)
    assert (await world.declare("crm", "PER_MEMBER")).status_code == 201
    other_kind = f"erp-{uuid4().hex[:8]}"
    db_session.add(
        Connector(
            id=other_kind,
            title="ERP",
            description="another connector",
            kinds=[{"kind": "http", "auth_scheme": "API_KEY"}],
            is_active=True,
        )
    )
    await db_session.commit()
    elsewhere = await _second_install(db_session, world, connector_id=other_kind)
    disabled = await _second_install(
        db_session, world, connector_id=connector_id, status_="DISABLED"
    )
    # The same connector id, but an install of it that talks to another
    # server: a generic id is shared by every such install.
    other_server = await _second_install(
        db_session,
        world,
        connector_id=connector_id,
        config={"server_url": "https://api.somebody-else.test"},
    )

    def patch_to(auth_config_id: str):
        return world.call(
            "PATCH",
            f"/pods/{world.pod_id}/connectors/crm",
            world.editor,
            json={"auth_config_id": auth_config_id},
        )

    mismatched = await patch_to(elsewhere)
    assert mismatched.status_code == status.HTTP_400_BAD_REQUEST, mismatched.text
    assert mismatched.json()["details"]["reason"] == "connector_mismatch"
    elsewhere_server = await patch_to(other_server)
    assert elsewhere_server.status_code == status.HTTP_400_BAD_REQUEST
    assert elsewhere_server.json()["details"]["reason"] == "connector_mismatch"
    assert (await patch_to(disabled)).status_code == status.HTTP_409_CONFLICT
    assert (await patch_to(str(uuid4()))).status_code == status.HTTP_404_NOT_FOUND
    # A member who may not manage the pod's connectors moves nothing.
    as_member = await world.call(
        "PATCH",
        f"/pods/{world.pod_id}/connectors/crm",
        world.alice,
        json={"auth_config_id": disabled},
    )
    assert as_member.status_code == status.HTTP_403_FORBIDDEN, as_member.text


async def test_a_connector_a_schedule_listens_through_does_not_move(
    scenario, db_session
):
    world = await _world(scenario, db_session)
    connector_id = await _label(db_session, world)
    assert (await world.declare("crm", "PER_MEMBER")).status_code == 201
    db_session.add(
        Schedule(
            user_id=UUID(world.alice["id"]),
            pod_id=UUID(world.pod_id),
            name=f"listen-{uuid4().hex[:8]}",
            schedule_type="WEBHOOK",
            pod_connector_slug="crm",
            config={},
        )
    )
    await db_session.commit()
    target = await _second_install(db_session, world, connector_id=connector_id)

    refused = await world.call(
        "PATCH",
        f"/pods/{world.pod_id}/connectors/crm",
        world.editor,
        json={"auth_config_id": target},
    )

    assert refused.status_code == status.HTTP_409_CONFLICT, refused.text
    assert refused.json()["code"] == "POD_CONNECTOR_HAS_TRIGGERS"
    assert len(refused.json()["details"]["schedule_ids"]) == 1
