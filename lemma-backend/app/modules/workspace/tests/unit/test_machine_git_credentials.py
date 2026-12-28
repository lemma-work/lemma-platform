"""A GitHub credential for one process started on a machine.

What lands on the machine and where; what the process's environment says
(never the token); that the directory goes when the process does; that a
refusal reaches the caller as the connector gave it; and that a service
restarted after a pause asks again rather than reusing anything kept. The
runtime and the credential rule are the test's own objects, handed in.
"""

from __future__ import annotations

import os
import signal
import subprocess
import time
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from app.core.authorization.delegation import AppOrigin
from app.modules.connectors.contracts.git_credentials import (
    AppGitGrant,
    GitCredential,
    GitCredentialRefusal,
)
from app.modules.workspace.api.controllers.machine_process_git import (
    GitCredentialsRequest,
    claims_with_git,
    git_credential_for,
)
from app.modules.workspace.domain.machine_access import CallerKind, MachineCaller
from app.modules.workspace.domain.machine_errors import (
    MachineGitCredentialsRefused,
)
from app.modules.workspace.services.machine_credential_placement import (
    PROCESS_CREDENTIALS_PREFIX,
    credential_files,
    guarded_command,
    process_credentials_dir,
    process_git_env,
    sweep_credentials,
)
from app.modules.workspace.services.machine_git_credentials import (
    GitCredentialsSpec,
    GitPrincipal,
    resolve_git_credential,
)
from app.modules.workspace.services.machine_processes import (
    MachineProcesses,
    StartProcess,
)
from app.modules.workspace.services.machine_services import (
    ServiceDefinition,
    TokenClaims,
)
from sandbox_runtime.protocol import FileKind, FileStat, ProcessState

MACHINE = uuid4()
POD = uuid4()
TOKEN = "gho_secret_token"
CREDENTIAL = GitCredential(access_token=TOKEN, login="ada", email=None, user_id="7")
SPEC = GitCredentialsSpec(
    connector="github",
    access="read",
    pod_id=POD,
    repositories=("acme/api",),
    principal=GitPrincipal(user_id=uuid4()),
)


def test_the_token_is_in_the_two_files_that_need_it_and_nowhere_else():
    directory = process_credentials_dir(str(uuid4()))

    files = credential_files(CREDENTIAL, directory)

    assert directory.startswith(PROCESS_CREDENTIALS_PREFIX)
    holding = sorted(path for path, data in files.items() if TOKEN.encode() in data)
    assert holding == [f"{directory}/git-credentials", f"{directory}/hosts.yml"]
    gitconfig = files[f"{directory}/gitconfig"].decode()
    assert f"store --file={directory}/git-credentials" in gitconfig
    assert "7+ada@users.noreply.github.com" in gitconfig


def test_the_environment_names_the_files_and_carries_no_token():
    env = process_git_env("/tmp/lemma-proc-x")

    assert env == {
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "include.path",
        "GIT_CONFIG_VALUE_0": "/tmp/lemma-proc-x/gitconfig",
        "GH_CONFIG_DIR": "/tmp/lemma-proc-x",
    }
    assert "GH_TOKEN" not in env and "GITHUB_TOKEN" not in env


def test_a_process_id_that_is_not_ours_never_names_a_directory():
    with pytest.raises(ValueError):
        process_credentials_dir("../../home/user")


@pytest.mark.parametrize(
    ("command", "exit_code"),
    [("echo ran > $WITNESS", 0), ("echo ran > $WITNESS; exit 4", 4)],
)
def test_the_directory_is_gone_when_the_process_ends(tmp_path, command, exit_code):
    """Run under the same bash the runtime uses, on a stand-in directory."""
    directory = tmp_path / "proc"
    directory.mkdir()
    (directory / "git-credentials").write_text("secret")
    witness = tmp_path / "witness"

    ran = subprocess.run(
        ["/bin/bash", "-c", guarded_command(command, str(directory))],
        env={"WITNESS": str(witness), "PATH": "/usr/bin:/bin"},
        check=False,
    )

    assert ran.returncode == exit_code
    assert witness.read_text().strip() == "ran"
    assert not directory.exists()


def test_the_directory_is_gone_when_the_process_is_stopped(tmp_path):
    directory = tmp_path / "proc"
    directory.mkdir()
    process = subprocess.Popen(
        ["/bin/bash", "-c", guarded_command("sleep 30\ntrue", str(directory))],
        start_new_session=True,
    )
    time.sleep(0.3)
    os.killpg(process.pid, signal.SIGTERM)
    process.wait(timeout=10)

    assert not directory.exists()


def test_the_request_survives_with_a_service_and_old_claims_still_read():
    claims = TokenClaims(user_id=uuid4(), pod_id=POD, git_credentials=SPEC)

    assert TokenClaims.from_json(claims.to_json()) == claims
    assert "git_credentials" not in replace(claims, git_credentials=None).to_json()
    assert claims_with_git(None, SPEC) is None
    assert claims_with_git(replace(claims, git_credentials=None), SPEC) == claims


# -- deciding -------------------------------------------------------------------


class _Uow:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    async def __aenter__(self) -> _Uow:
        self.events.append("open")
        return self

    async def __aexit__(self, *exc: object) -> None:
        self.events.append("closed")


async def _context(uow) -> SimpleNamespace:
    return SimpleNamespace(actor=None, delegating_user_id=None, user_id=None)


async def test_an_app_token_is_minted_after_the_unit_of_work_closes():
    events: list[str] = []
    grant = AppGitGrant(
        slug="github", installation_id="1", repositories=("api",), access="read"
    )

    async def source(uow, ctx, **kwargs):
        events.append(f"decided {kwargs['access']} {kwargs['repositories']}")
        return grant

    async def mint(asked: AppGitGrant) -> GitCredential:
        events.append("minted")
        return replace(CREDENTIAL, login=None, installation_id=asked.installation_id)

    credential = await resolve_git_credential(
        lambda: _Uow(events),
        SPEC,
        context_for=_context,
        machine_id=MACHINE,
        source=source,
        mint=mint,
    )

    assert credential.installation_id == "1"
    assert events == ["open", "decided read ('acme/api',)", "closed", "minted"]


@pytest.mark.parametrize(
    ("answer", "code", "status"),
    [
        (
            GitCredentialRefusal(
                code="CONNECTION_REQUIRED",
                message="Connect your github account.",
                connect_url="https://lemma.test/connect",
                status_code=409,
            ),
            "CONNECTION_REQUIRED",
            409,
        ),
        (None, "GIT_CREDENTIALS_UNAVAILABLE", 409),
    ],
)
async def test_a_refusal_reaches_the_caller_as_the_connector_gave_it(
    answer, code, status
):
    async def source(uow, ctx, **kwargs):
        return answer

    with pytest.raises(MachineGitCredentialsRefused) as refused:
        await resolve_git_credential(
            lambda: _Uow([]),
            SPEC,
            context_for=_context,
            machine_id=MACHINE,
            source=source,
        )

    assert (refused.value.code, refused.value.status_code) == (code, status)
    if answer is not None:
        assert refused.value.details == {"connect_url": "https://lemma.test/connect"}


async def test_a_call_with_no_pod_is_refused_before_anything_is_asked():
    request = SimpleNamespace(
        state=SimpleNamespace(
            machine_caller=MachineCaller(CallerKind.USER, user_id=uuid4())
        )
    )
    machine = SimpleNamespace(id=MACHINE, pod_id=None)

    with pytest.raises(MachineGitCredentialsRefused) as refused:
        await git_credential_for(
            request,  # type: ignore[arg-type]
            lambda: _Uow([]),
            machine,  # type: ignore[arg-type]
            GitCredentialsRequest(connector="github"),
        )

    assert refused.value.code == "GIT_CREDENTIALS_POD_REQUIRED"


# -- starting -------------------------------------------------------------------


class _Runtime:
    """The machine, as files delivered as secrets (the only way a credential
    is written) and processes."""

    def __init__(self) -> None:
        self.written: dict[str, bytes] = {}
        self.deleted: list[str] = []
        self.started: dict[str, object] = {}
        self.processes: list[SimpleNamespace] = []
        self.start_fails = False
        self.deliveries_before_failing: int | None = None

    async def deliver_secret(
        self, logical_id: UUID, path: str, value: bytes, *, deadline_at: datetime
    ) -> None:
        if self.deliveries_before_failing is not None:
            if self.deliveries_before_failing == 0:
                raise OSError("disk full")
            self.deliveries_before_failing -= 1
        self.written[path] = value

    async def write_file(self, *args: object, **kwargs: object) -> None:
        raise AssertionError("a credential is never written at the default mode")

    async def delete_file(
        self, logical_id: UUID, path: str, *, deadline_at: datetime, recursive=False
    ) -> None:
        assert recursive
        self.deleted.append(path)
        for written in [p for p in self.written if p.startswith(f"{path}/")]:
            del self.written[written]

    async def list_files(self, logical_id: UUID, path: str, *, deadline_at):
        directories = {p.rpartition("/")[0] for p in self.written}
        return tuple(
            FileStat(
                path=d,
                kind=FileKind.DIRECTORY,
                size_bytes=0,
                modified_at=datetime(2026, 1, 1, tzinfo=UTC),
                mode=0o700,
            )
            for d in sorted(directories)
        )

    async def start_process(self, kind, machine_id, *, operation_id, **kwargs) -> None:
        if self.start_fails:
            raise OSError("runtime refused")
        self.started = {"operation_id": operation_id, **kwargs}

    async def list_processes(self, kind, machine_id):
        return tuple(self.processes)


class _Registry:
    def __init__(self) -> None:
        self.records: dict[str, object] = {}

    async def put(self, machine_id: UUID, record) -> None:
        self.records[record.process_id] = record

    async def all(self, machine_id: UUID):
        return list(self.records.values())

    async def drop(self, machine_id: UUID, process_ids: list[str]) -> None:
        for process_id in process_ids:
            self.records.pop(process_id, None)

    async def claim_start(self, machine_id, name, token) -> bool:
        return True

    async def release_start(self, machine_id, name, token) -> None:
        return None


class _Services:
    def __init__(self, definitions: list[ServiceDefinition] | None = None) -> None:
        self.definitions = definitions or []
        self.recorded: dict[str, dict[str, object]] = {}

    async def record(self, machine_id: UUID, *, name: str, **values: object) -> None:
        self.recorded[name] = values

    async def require_kept(self, definition: ServiceDefinition) -> None:
        return None

    async def others_kept(self, machine_id: UUID, name: str) -> int:
        return 0

    async def running(self, machine_id: UUID) -> list[ServiceDefinition]:
        return self.definitions


class _Processes(MachineProcesses):
    def __init__(self, services: _Services | None = None) -> None:
        self.store = services or _Services()
        super().__init__(registry=_Registry(), services=self.store)  # type: ignore[arg-type]
        self.runtime = _Runtime()

    def _client(self):
        return self.runtime


async def test_a_process_with_a_credential_reads_its_own_files_and_removes_them():
    processes = _Processes()

    record = await processes.start_process(
        MACHINE,
        StartProcess(
            command="git clone https://github.com/acme/api",
            cwd="/home/user/lemma",
            env={"GIT_CONFIG_COUNT": "0", "MINE": "1"},
            git_credential=CREDENTIAL,
        ),
        base_env={"LEMMA_TOKEN": "lemma"},
    )

    directory = process_credentials_dir(record.process_id)
    started = processes.runtime.started
    env = {variable.name: variable.value for variable in started["environment"]}
    assert set(processes.runtime.written) == {
        f"{directory}/git-credentials",
        f"{directory}/hosts.yml",
        f"{directory}/gitconfig",
    }
    # The caller's own variables stay; the credential's are the ones git reads.
    assert env["MINE"] == "1" and env["LEMMA_TOKEN"] == "lemma"
    assert env["GIT_CONFIG_VALUE_0"] == f"{directory}/gitconfig"
    assert env["GIT_CONFIG_COUNT"] == "1"
    assert TOKEN not in "".join(env.values())
    assert f"trap 'rm -rf -- {directory}' EXIT" in started["shell_command"]
    assert TOKEN not in started["shell_command"]
    # What a person sees in the Processes list is what they typed.
    assert record.command == "git clone https://github.com/acme/api"


async def test_a_process_without_one_runs_its_command_as_given():
    processes = _Processes()

    await processes.start_process(
        MACHINE, StartProcess(command="ls", cwd="/home/user/lemma"), base_env={}
    )

    assert processes.runtime.started["shell_command"] == "ls"
    assert processes.runtime.written == {}


async def test_a_restarted_service_asks_for_its_credential_again():
    claims = TokenClaims(user_id=uuid4(), pod_id=POD, git_credentials=SPEC)
    definition = ServiceDefinition(
        machine_id=MACHINE,
        name="web",
        command="npm run dev",
        cwd="/home/user/lemma",
        claims=claims,
        started_by=claims.user_id,
        restart_on_resume=True,
        process_id=None,
    )
    processes = _Processes(_Services([definition]))
    asked: list[GitCredentialsSpec | None] = []

    async def git(machine_id: UUID, kept: ServiceDefinition) -> GitCredential:
        asked.append(kept.claims.git_credentials if kept.claims else None)
        return replace(CREDENTIAL, access_token="gho_fresh")

    async def mint(_claims: TokenClaims) -> dict[str, str]:
        return {"LEMMA_TOKEN": "fresh"}

    async def anyone(_definition: ServiceDefinition) -> bool:
        return True

    restarted = await processes.restart_services(
        MACHINE, may_restart=anyone, mint=mint, git=git
    )

    assert len(restarted) == 1 and asked == [SPEC]
    directory = process_credentials_dir(restarted[0].process_id)
    assert b"gho_fresh" in processes.runtime.written[f"{directory}/git-credentials"]
    # The request is kept again with the service; the token never is.
    kept = processes.store.recorded["web"]
    assert kept["claims"] == claims
    assert "gho_fresh" not in repr(kept)


async def test_an_apps_page_is_given_no_credential():
    request = SimpleNamespace(
        state=SimpleNamespace(
            machine_caller=MachineCaller(
                CallerKind.APP,
                user_id=uuid4(),
                pod_id=POD,
                app=AppOrigin(app_id=uuid4()),
            )
        )
    )

    with pytest.raises(MachineGitCredentialsRefused) as refused:
        await git_credential_for(
            request,  # type: ignore[arg-type]
            lambda: _Uow([]),
            SimpleNamespace(id=MACHINE, pod_id=POD),  # type: ignore[arg-type]
            GitCredentialsRequest(connector="github"),
        )
    assert refused.value.code == "GIT_CREDENTIALS_NOT_FOR_APPS"


# -- where an account's token may go -------------------------------------------


async def _account(uow, ctx, **kwargs) -> GitCredential:
    return CREDENTIAL


async def test_a_persons_account_token_is_refused_on_a_pod_machine():
    """Anyone who may use a pod machine can read what is on it, and an
    account's token reaches every repository the account does."""
    with pytest.raises(MachineGitCredentialsRefused) as refused:
        await resolve_git_credential(
            lambda: _Uow([]),
            SPEC,
            context_for=_context,
            machine_id=MACHINE,
            source=_account,
        )

    assert refused.value.code == "GIT_CREDENTIALS_ACCOUNT_ON_POD_MACHINE"
    assert refused.value.status_code == 403
    assert TOKEN not in str(refused.value.message)


async def test_a_persons_account_token_goes_on_their_own_machine():
    credential = await resolve_git_credential(
        lambda: _Uow([]),
        replace(SPEC, pod_machine=False),
        context_for=_context,
        machine_id=MACHINE,
        source=_account,
    )

    assert credential is CREDENTIAL


async def test_an_app_token_goes_on_a_pod_machine():
    async def source(uow, ctx, **kwargs) -> AppGitGrant:
        return AppGitGrant(
            slug="github", installation_id="1", repositories=("api",), access="read"
        )

    async def mint(grant: AppGitGrant) -> GitCredential:
        return replace(CREDENTIAL, login=None, installation_id="1")

    credential = await resolve_git_credential(
        lambda: _Uow([]),
        SPEC,
        context_for=_context,
        machine_id=MACHINE,
        source=source,
        mint=mint,
    )

    assert credential.installation_id == "1"


def test_the_machine_kind_and_the_principal_survive_with_a_service():
    principal = GitPrincipal(
        user_id=uuid4(),
        workload_type="agent",
        workload_id=uuid4(),
        workload_name="qa",
        scope=("connector.use",),
        session_id="s-1",
    )
    spec = replace(SPEC, pod_machine=False, principal=principal)

    assert GitCredentialsSpec.from_json(spec.to_json()) == spec
    # A kept request that never said which machine reads as the stricter one.
    unsaid = {k: v for k, v in spec.to_json().items() if k != "pod_machine"}
    assert GitCredentialsSpec.from_json(unsaid).pod_machine is True


def test_neither_token_type_prints_its_token():
    from pydantic import SecretStr

    from app.modules.connectors.services.auth.github_app import InstallationToken

    minted = InstallationToken(
        token=SecretStr("ghs_minted"), expires_at=datetime.now(UTC)
    )

    assert TOKEN not in repr(CREDENTIAL) and TOKEN not in str(CREDENTIAL)
    assert "ghs_minted" not in repr(minted)
    assert CREDENTIAL.access_token.get_secret_value() == TOKEN


# -- written at its mode, and never left behind -----------------------------------


async def test_a_start_that_fails_takes_its_credential_with_it():
    processes = _Processes()
    processes.runtime.start_fails = True

    with pytest.raises(OSError):
        await processes.start_process(
            MACHINE,
            StartProcess(
                command="git fetch", cwd="/home/user", git_credential=CREDENTIAL
            ),
            base_env={},
        )

    assert processes.runtime.written == {}
    assert len(processes.runtime.deleted) == 1
    assert processes.runtime.deleted[0].startswith(PROCESS_CREDENTIALS_PREFIX)


async def test_a_delivery_that_fails_halfway_takes_the_rest_with_it():
    processes = _Processes()
    processes.runtime.deliveries_before_failing = 1

    with pytest.raises(OSError):
        await processes.start_process(
            MACHINE,
            StartProcess(
                command="git fetch", cwd="/home/user", git_credential=CREDENTIAL
            ),
            base_env={},
        )

    assert processes.runtime.written == {}
    assert processes.runtime.started == {}


async def test_a_killed_process_has_its_credential_reaped_when_the_machine_is_listed():
    """A SIGKILL gets past the trap; listing the machine finds it stopped."""
    processes = _Processes()
    record = await processes.start_process(
        MACHINE,
        StartProcess(command="sleep 600", cwd="/home/user", git_credential=CREDENTIAL),
        base_env={},
    )
    directory = process_credentials_dir(record.process_id)
    processes.runtime.processes = [
        SimpleNamespace(
            operation_id=UUID(record.process_id),
            state=ProcessState.FAILED,
            exit_code=137,
            started_at=None,
        )
    ]

    await processes.list(MACHINE)
    await processes.list(MACHINE)

    assert processes.runtime.deleted == [directory], "removed once, not on every list"
    assert not any(p.startswith(directory) for p in processes.runtime.written)


async def test_a_process_gone_from_the_runtime_has_its_credential_reaped():
    processes = _Processes()
    record = await processes.start_process(
        MACHINE,
        StartProcess(command="sleep 600", cwd="/home/user", git_credential=CREDENTIAL),
        base_env={},
    )

    await processes.list(MACHINE)

    assert processes.runtime.deleted == [process_credentials_dir(record.process_id)]


async def test_a_running_process_keeps_its_credential():
    processes = _Processes()
    record = await processes.start_process(
        MACHINE,
        StartProcess(command="sleep 600", cwd="/home/user", git_credential=CREDENTIAL),
        base_env={},
    )
    processes.runtime.processes = [
        SimpleNamespace(
            operation_id=UUID(record.process_id),
            state=ProcessState.RUNNING,
            exit_code=None,
            started_at=None,
        )
    ]

    await processes.list(MACHINE)

    assert processes.runtime.deleted == []


async def test_the_resume_sweep_removes_what_no_running_process_holds():
    runtime = _Runtime()
    alive, dead, young = uuid4(), uuid4(), uuid4()
    for process_id in (alive, dead):
        runtime.written[
            f"{process_credentials_dir(str(process_id))}/git-credentials"
        ] = b"x"
    runtime.written["/tmp/other/file"] = b"not ours"
    now = datetime(2026, 1, 1, 1, tzinfo=UTC)

    removed = await sweep_credentials(runtime, MACHINE, running={str(alive)}, now=now)

    assert removed == 1
    assert runtime.deleted == [process_credentials_dir(str(dead))]
    # One delivered a moment ago may belong to a start still in flight.
    runtime.written[f"{process_credentials_dir(str(young))}/git-credentials"] = b"x"
    assert (
        await sweep_credentials(
            runtime, MACHINE, running=set(), now=datetime(2026, 1, 1, 0, 1, tzinfo=UTC)
        )
        == 0
    )


def test_each_new_process_removes_every_expired_credential(tmp_path):
    """The guard's own sweep, under bash, on stand-in directories named as
    the real ones are: expired ones go, live ones and ones with no expiry
    stay. The real prefix is under /tmp, so the test points it at tmp_path."""
    prefix = f"{tmp_path}/lemma-proc-"
    now = int(time.time())
    expired, live, endless, mine = (
        tmp_path / f"lemma-proc-{uuid4()}" for _ in range(4)
    )
    for directory, expiry in ((expired, now - 60), (live, now + 3600), (endless, None)):
        directory.mkdir()
        if expiry is not None:
            (directory / "expires-at").write_text(f"{expiry}\n")
    mine.mkdir()

    subprocess.run(
        ["/bin/bash", "-c", guarded_command("true", str(mine), expired_under=prefix)],
        env={"PATH": "/usr/bin:/bin"},
        check=True,
    )

    assert not expired.exists() and not mine.exists()
    assert live.exists() and endless.exists()


def test_an_expiring_token_says_when_in_its_directory():
    expires = datetime(2026, 1, 1, tzinfo=UTC)
    directory = process_credentials_dir(str(uuid4()))

    files = credential_files(replace(CREDENTIAL, expires_at=expires), directory)

    assert files[f"{directory}/expires-at"] == f"{int(expires.timestamp())}\n".encode()
    assert f"{directory}/expires-at" not in credential_files(CREDENTIAL, directory)
