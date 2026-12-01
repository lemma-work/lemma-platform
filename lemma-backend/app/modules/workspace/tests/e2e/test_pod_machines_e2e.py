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


async def _with_factory_ids(factory, fixed_test_org, fixed_test_user) -> dict:
    return {
        **factory,
        "org_id": fixed_test_org["id"],
        "user_id": fixed_test_user["id"],
    }


async def _declare_github_app(db_session, factory, owner: str) -> None:
    """The pod's ``github`` connector as the organization's GitHub App, on an
    installation GitHub confirmed for ``owner`` -- as the install flow would
    have left it. Minting is stood in for by ``app_tokens``."""
    import random
    from datetime import UTC, datetime

    from app.modules.connectors.infrastructure.models.auth_config import AuthConfig
    from app.modules.connectors.infrastructure.models.connector import Connector
    from app.modules.connectors.infrastructure.models.connector_installation import (
        ConnectorInstallation,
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
    db_session.add(
        ConnectorInstallation(
            connector_id="github",
            external_id=str(random.randint(10**9, 10**10 - 1)),
            organization_id=install.organization_id,
            proven_at=datetime.now(UTC),
            details={
                "account": {
                    "login": owner,
                    "type": "Organization",
                    "repository_selection": "selected",
                    "checked_at": datetime.now(UTC).isoformat(),
                }
            },
        )
    )
    await db_session.commit()
    declared = await factory["client"].post(
        f"/pods/{factory['pod_id']}/connectors",
        json={"auth_config_id": str(install.id), "mode": "APP"},
    )
    assert declared.status_code == status.HTTP_201_CREATED, declared.text


@pytest.fixture
def app_tokens(monkeypatch) -> list[dict]:
    """GitHub's token endpoint, which is the network: a distinct token per
    mint, and what each mint asked for."""
    from datetime import UTC, datetime, timedelta

    from pydantic import SecretStr

    from app.modules.connectors.services.auth import github_app

    minted: list[dict] = []

    async def mint(installation_id, *, repositories, permissions, client=None):
        token = f"ghs_e2e_{len(minted) + 1}_{uuid4().hex[:6]}"
        minted.append(
            {"token": token, "repositories": repositories, "permissions": permissions}
        )
        return github_app.InstallationToken(
            token=SecretStr(token),
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )

    monkeypatch.setattr(github_app, "scoped_installation_token", mint)
    return minted


async def test_a_persons_github_account_is_refused_on_a_pod_machine(
    factory, db_session, fixed_test_org, fixed_test_user
) -> None:
    """Anyone who may use the pod machine could read the token there, and an
    account's token reaches all of its repositories: refused, nothing run."""
    factory = await _with_factory_ids(factory, fixed_test_org, fixed_test_user)
    await _connect_github(db_session, factory, "gho_e2e_process_token")
    ref = f"pod:{factory['pod_id']}:qa"

    refused = await factory["client"].post(
        f"/machines/{ref}/processes",
        json={
            "command": "git ls-remote https://github.com/acme/api",
            "git_credentials": {"connector": "github", "access": "write"},
        },
    )

    assert refused.status_code == status.HTTP_403_FORBIDDEN, refused.text
    assert refused.json()["code"] == "GIT_CREDENTIALS_ACCOUNT_ON_POD_MACHINE"
    assert "gho_e2e_process_token" not in refused.text
    listed = await factory["client"].get(f"/machines/{ref}/processes")
    assert all(
        "ls-remote" not in process["command"] for process in listed.json()["processes"]
    )


async def test_an_app_token_is_the_processes_own_and_gone_when_it_ends(
    factory, db_session, fixed_test_org, fixed_test_user, app_tokens
) -> None:
    factory = await _with_factory_ids(factory, fixed_test_org, fixed_test_user)
    await _declare_github_app(db_session, factory, "acme")
    ref = f"pod:{factory['pod_id']}:qa"

    used = await _run_to_end(
        factory["client"],
        ref,
        {
            "command": (
                'printf "helper=%s\\n" "$(git config --get-all credential.helper | tail -1)"; '
                'stat -c "mode=%a" "$GH_CONFIG_DIR" "$GH_CONFIG_DIR/git-credentials" '
                '"$GH_CONFIG_DIR/hosts.yml" "$GH_CONFIG_DIR/expires-at"; '
                'grep -c ghs_e2e_1_ "$GH_CONFIG_DIR/hosts.yml"; '
                'echo "dir=$GH_CONFIG_DIR"; '
                "env | grep -c ghs_e2e_ || true"
            ),
            "git_credentials": {
                "connector": "github",
                "access": "write",
                "repositories": ["acme/api"],
            },
        },
    )

    assert used["exit_code"] == 0, used["text"]
    lines = used["text"].splitlines()
    directory = next(line for line in lines if line.startswith("dir="))[4:]
    assert directory.startswith("/tmp/lemma-proc-")
    assert lines[0] == f"helper=store --file={directory}/git-credentials"
    assert lines[1:5] == ["mode=700", "mode=600", "mode=600", "mode=600"], lines
    assert lines[5] == "1", "gh reads the token from its own hosts file"
    assert lines[-1] == "0", "the token is in no environment variable"
    assert app_tokens[0]["repositories"] == ("api",)
    assert app_tokens[0]["permissions"] == {
        "contents": "write",
        "pull_requests": "write",
    }
    gone = await _run_to_end(
        factory["client"], ref, {"command": f"test -e {directory} || echo gone"}
    )
    assert gone["text"].strip() == "gone"


async def test_a_killed_process_leaves_no_token_once_the_machine_is_listed(
    factory, db_session, fixed_test_org, fixed_test_user, app_tokens
) -> None:
    """``SIGKILL`` gets past the process's own trap; listing the machine's
    processes finds it stopped and removes what it left."""
    factory = await _with_factory_ids(factory, fixed_test_org, fixed_test_user)
    await _declare_github_app(db_session, factory, "acme")
    ref = f"pod:{factory['pod_id']}:qa"

    killed = await _run_to_end(
        factory["client"],
        ref,
        {
            "command": 'echo "dir=$GH_CONFIG_DIR"\nkill -9 $$',
            "git_credentials": {"connector": "github", "repositories": ["acme/api"]},
        },
    )
    directory = killed["text"].strip().removeprefix("dir=")
    assert directory.startswith("/tmp/lemma-proc-"), killed["text"]

    listed = await factory["client"].get(f"/machines/{ref}/processes")
    assert listed.status_code == status.HTTP_200_OK, listed.text
    gone = await _run_to_end(
        factory["client"], ref, {"command": f"test -e {directory} || echo gone"}
    )
    assert gone["text"].strip() == "gone"


async def test_a_restarted_service_gets_a_fresh_token_decided_as_its_first_start(
    factory, db_session, fixed_test_org, fixed_test_user, app_tokens
) -> None:
    """The restart path as the housekeeping sweep runs it -- the real
    starter check, the real Lemma mint and the real credential decision --
    on a service whose process the pause took. Its first start was decided
    as the person; the restart decides as the person again, not as the pod
    agent its Lemma token is pinned to, and gets a token of its own."""
    from app.core.api.dependencies import get_uow_factory
    from app.modules.workspace.services.machine_processes import MachineProcesses
    from app.modules.workspace.services.machine_service_starter import (
        starter_may_restart,
    )
    from app.modules.workspace.services.machine_services import MachineServices

    factory = await _with_factory_ids(factory, fixed_test_org, fixed_test_user)
    await _declare_github_app(db_session, factory, "acme")
    ref = f"pod:{factory['pod_id']}:qa"
    seen = f"/tmp/e2e-seen-{uuid4().hex[:8]}"

    first = await _run_to_end(
        factory["client"],
        ref,
        {
            "command": f'grep -o "ghs_e2e_[^ ]*" "$GH_CONFIG_DIR/hosts.yml" >> {seen}',
            "service": "sync",
            "restart_on_resume": True,
            "git_credentials": {
                "connector": "github",
                "access": "write",
                "repositories": ["acme/api"],
            },
        },
    )
    assert first["exit_code"] == 0, first["text"]

    uow_factory = get_uow_factory()
    services = MachineServices(uow_factory)
    machine_id = UUID(factory["machine_id"])
    (kept,) = [d for d in await services.running(machine_id) if d.name == "sync"]
    spec = kept.claims.git_credentials if kept.claims else None
    assert spec is not None and spec.pod_machine
    assert spec.principal is not None and spec.principal.workload_type is None, (
        "decided as the person, which the restart must decide as again"
    )
    assert (kept.claims.workload_type or "").lower() == "agent", (
        "while its Lemma token is pinned to the pod agent"
    )
    # The pause: the runtime no longer knows the process it was running.
    await services.record(
        machine_id,
        name=kept.name,
        command=kept.command,
        cwd=kept.cwd,
        env={},
        claims=kept.claims,
        started_by=kept.started_by,
        restart_on_resume=True,
        process_id=str(uuid4()),
    )

    restarted = await MachineProcesses(services=services).restart_services(
        machine_id,
        may_restart=lambda definition: starter_may_restart(uow_factory, definition),
    )

    assert [record.service for record in restarted] == ["sync"]
    read = await eventually(
        label="the restarted service writing what it was given",
        probe=lambda: _run_to_end(factory["client"], ref, {"command": f"cat {seen}"}),
        done=lambda r: len(r["text"].split()) == 2,
        timeout_seconds=60,
        interval_seconds=1.0,
    )
    assert read["text"].split() == [app_tokens[0]["token"], app_tokens[1]["token"]]
    assert app_tokens[1]["permissions"] == app_tokens[0]["permissions"]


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
