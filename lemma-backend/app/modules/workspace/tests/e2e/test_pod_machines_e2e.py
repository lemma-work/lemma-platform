"""A pod machine for a factory's QA agent, end to end, on real Docker.

The journey: a pod editor makes a machine and grants it to one agent. That
agent's commands land on the pod machine -- not on the person's own -- each
run in its own directory; another agent of the same pod is refused it,
because a pod machine is a pod resource and an agent uses one by grant. A
member's run, whatever started it, still has the person's own machine.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from fastapi import status

from app.modules.agent.domain.context import ToolContext
from app.modules.agent.infrastructure.tools.workspace_cli.models import (
    ExecCommandRequest,
)
from app.modules.agent.infrastructure.tools.workspace_cli.workspace_cli import (
    exec_command_internal,
)
from app.modules.test_support.e2e.waiters import eventually
from sandbox_runtime.paths import RUNS_ROOT

pytestmark = [pytest.mark.e2e, pytest.mark.workspace, pytest.mark.timeout(900)]


async def _agent(client, pod_id: str, name: str, **fields) -> dict:
    created = await client.post(
        f"/pods/{pod_id}/agents",
        json={"name": name, "instruction": "Test.", **fields},
    )
    assert created.status_code == status.HTTP_201_CREATED, created.text
    return created.json()


@pytest.fixture
async def factory(
    local_sandbox_server,
    backend_server,
    configure_workspace_api_url,
    authenticated_client,
    fixed_test_org,
    fixed_test_user,
):
    del local_sandbox_server, backend_server, configure_workspace_api_url
    client = authenticated_client
    pod = await client.post(
        "/pods",
        json={
            "name": f"Factory {uuid4().hex[:6]}",
            "type": "ASSISTANT",
            "organization_id": fixed_test_org["id"],
        },
    )
    assert pod.status_code == status.HTTP_201_CREATED, pod.text
    pod_id = pod.json()["id"]

    machine = await client.post(
        f"/pods/{pod_id}/machines", json={"name": "qa", "run_slots": 2}
    )
    assert machine.status_code == status.HTTP_201_CREATED, machine.text
    # Naming the machine on the agent is what grants it.
    qa = await _agent(client, pod_id, "factory-qa", machine="pod:qa")
    bystander = await _agent(client, pod_id, "bystander")

    def context(agent: dict, **extra) -> ToolContext:
        return ToolContext(
            user_id=UUID(fixed_test_user["id"]),
            org_id=UUID(fixed_test_org["id"]),
            pod_id=UUID(pod_id),
            conversation_id=uuid4(),
            agent_name=agent["name"],
            workload_type="agent",
            workload_id=UUID(agent["id"]),
            **extra,
        )

    return {
        "client": client,
        "pod_id": pod_id,
        "machine_id": machine.json()["id"],
        "qa": qa,
        "bystander": bystander,
        "context": context,
    }


async def _exec(ctx: ToolContext, cmd: str):
    return await exec_command_internal(
        ctx, ExecCommandRequest(cmd=cmd, timeout_seconds=180)
    )


async def test_naming_a_machine_on_an_agent_grants_it(factory) -> None:
    grants = await factory["client"].get(
        f"/pods/{factory['pod_id']}/machines/qa/grants"
    )

    assert grants.status_code == status.HTTP_200_OK, grants.text
    assert grants.json()["agents"] == ["factory-qa"]


async def test_the_granted_agent_runs_on_the_pod_machine_in_its_own_directory(
    factory,
) -> None:
    first = factory["context"](factory["qa"], machine="pod:qa")
    second = factory["context"](factory["qa"], machine="pod:qa")

    ran = await eventually(
        label="the pod machine answering the QA agent",
        probe=lambda: _exec(first, "pwd; cat /etc/hostname"),
        done=lambda result: result.success,
        timeout_seconds=300,
        interval_seconds=2.0,
    )
    other = await _exec(second, "pwd; cat /etc/hostname")
    mine = await _exec(
        factory["context"](factory["qa"], machine="me"), "cat /etc/hostname"
    )  # the person's own

    first_dir, first_host = ran.stdout.split()[:2]
    second_dir, second_host = other.stdout.split()[:2]
    assert first_dir == f"{RUNS_ROOT}/factory-qa/{first.conversation_id}"
    assert second_dir == f"{RUNS_ROOT}/factory-qa/{second.conversation_id}"
    assert first_host == second_host, "both runs share the one pod machine"
    assert mine.success and mine.stdout.strip() != first_host


async def test_an_agent_without_the_grant_is_refused(factory) -> None:
    refused = await _exec(
        factory["context"](factory["bystander"], machine="pod:qa"), "true"
    )

    assert not refused.success
    assert "qa" in str(getattr(refused, "error", "") or refused.stderr)


async def test_granting_by_hand_opens_it_to_another_agent(factory) -> None:
    pod_id = factory["pod_id"]
    granted = await factory["client"].put(
        f"/pods/{pod_id}/machines/qa/grants",
        json={"agents": ["factory-qa", "bystander"]},
    )
    assert granted.status_code == status.HTTP_200_OK, granted.text

    ran = await eventually(
        label="the pod machine answering the newly granted agent",
        probe=lambda: _exec(
            factory["context"](factory["bystander"], machine="pod:qa"), "true"
        ),
        done=lambda result: result.success,
        timeout_seconds=300,
        interval_seconds=2.0,
    )
    assert ran.success


# -- a process's GitHub credential ---------------------------------------------


async def _connect_github(db_session, factory, token: str) -> None:
    """The pod's ``github`` connector, PER_MEMBER, and the person's account
    on it, as the connect flow would have left them."""
    from app.core.crypto import get_secret_cipher
    from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
    from app.modules.connectors.domain.account import AccountEntity
    from app.modules.connectors.infrastructure.models.auth_config import AuthConfig
    from app.modules.connectors.infrastructure.models.connector import Connector
    from app.modules.connectors.infrastructure.repositories.account_repository import (
        AccountRepository,
    )

    if await db_session.get(Connector, "github") is None:
        db_session.add(
            Connector(
                id="github",
                title="GitHub",
                kinds=[{"kind": "http", "auth_scheme": "OAUTH2"}],
                is_active=True,
            )
        )
    install = AuthConfig(
        organization_id=UUID(factory["org_id"]),
        connector_id="github",
        kind="http",
        config_source="SYSTEM_DEFAULT",
        status="ACTIVE",
        name=f"github-{uuid4().hex[:8]}",
    )
    db_session.add(install)
    await db_session.flush()
    await AccountRepository(
        SqlAlchemyUnitOfWork(db_session), encryption=get_secret_cipher()
    ).create(
        AccountEntity(
            user_id=UUID(factory["user_id"]),
            organization_id=install.organization_id,
            auth_config_id=install.id,
            connector_id="github",
            is_default=True,
            display_name="ada-gh",
            credentials={"access_token": token},
        )
    )
    await db_session.commit()
    declared = await factory["client"].post(
        f"/pods/{factory['pod_id']}/connectors",
        json={
            "slug": "github",
            "auth_config_id": str(install.id),
            "mode": "PER_MEMBER",
        },
    )
    assert declared.status_code == status.HTTP_201_CREATED, declared.text


async def _run_to_end(client, ref: str, body: dict) -> dict:
    started = await eventually(
        label="the pod machine starting the process",
        probe=lambda: client.post(f"/machines/{ref}/processes", json=body),
        done=lambda r: r.status_code != status.HTTP_503_SERVICE_UNAVAILABLE,
        timeout_seconds=300,
        interval_seconds=2.0,
    )
    assert started.status_code == status.HTTP_201_CREATED, started.text
    process_id = started.json()["id"]
    text, after = "", 0
    while True:
        page = await client.get(
            f"/machines/{ref}/processes/{process_id}/output",
            params={"after": after, "wait_seconds": 5},
        )
        assert page.status_code == status.HTTP_200_OK, page.text
        body_out = page.json()
        text += "".join(chunk["data"] for chunk in body_out["chunks"])
        after = body_out["next_sequence"]
        if body_out["state"] not in ("running", "starting", "reserved", "unknown"):
            return {"id": process_id, "text": text, **body_out}


async def test_a_process_uses_its_callers_github_account_and_leaves_nothing_behind(
    factory, db_session, fixed_test_org, fixed_test_user
) -> None:
    factory = {
        **factory,
        "org_id": fixed_test_org["id"],
        "user_id": fixed_test_user["id"],
    }
    await _connect_github(db_session, factory, "gho_e2e_process_token")
    ref = f"pod:{factory['pod_id']}:qa"

    used = await _run_to_end(
        factory["client"],
        ref,
        {
            "command": (
                'printf "helper=%s\\n" "$(git config --get-all credential.helper | tail -1)"; '
                'printf "user=%s\\n" "$(git config user.name)"; '
                'grep -c gho_e2e_process_token "$GH_CONFIG_DIR/hosts.yml"; '
                'echo "dir=$(dirname "$GIT_CONFIG_VALUE_0")"; '
                "env | grep -c gho_e2e_process_token || true"
            ),
            "git_credentials": {"connector": "github", "access": "write"},
        },
    )

    assert used["exit_code"] == 0, used["text"]
    lines = used["text"].splitlines()
    directory = next(line for line in lines if line.startswith("dir="))[4:]
    assert directory.startswith("/tmp/lemma-proc/")
    assert lines[0] == f"helper=store --file={directory}/git-credentials"
    assert lines[1] == "user=ada-gh"
    assert lines[2] == "1", "gh reads the token from its own hosts file"
    assert lines[-1] == "0", "the token is in no environment variable"
    gone = await _run_to_end(
        factory["client"], ref, {"command": f"test -e {directory} || echo gone"}
    )
    assert gone["text"].strip() == "gone"


async def test_a_credential_the_pod_cannot_give_starts_nothing(factory) -> None:
    ref = f"pod:{factory['pod_id']}:qa"

    refused = await factory["client"].post(
        f"/machines/{ref}/processes",
        json={
            "command": "git ls-remote https://github.com/acme/api",
            "git_credentials": {"connector": "github"},
        },
    )

    assert refused.status_code == status.HTTP_404_NOT_FOUND, refused.text
    assert refused.json()["code"] == "POD_CONNECTOR_NOT_FOUND"
    listed = await factory["client"].get(f"/machines/{ref}/processes")
    assert all(
        "ls-remote" not in process["command"] for process in listed.json()["processes"]
    )
