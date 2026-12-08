from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import typer

from lemma_cli.cli_core.app import app
from lemma_cli.cli_core.commands import machine
from lemma_cli.cli_core.commands.machine import split_machine_path

#: Rich styles an option name in pieces when colour is forced (as on CI).
_STYLING = re.compile(r"\x1b\[[0-9;]*m")


class FakeStream:
    def __init__(
        self, chunks: list[tuple[str, str]], exit_code: int | None, state: str
    ):
        self._chunks = chunks
        self.exit_code: int | None = None
        self.state: str | None = None
        self._final = (exit_code, state)
        self.process_id = "p-1"
        self.killed = False

    def __iter__(self):
        for channel, data in self._chunks:
            yield SimpleNamespace(channel=channel, data=data, sequence=0)
        self.exit_code, self.state = self._final

    def kill(self) -> None:
        self.killed = True


class FakeFiles:
    def __init__(self) -> None:
        self.written: dict[tuple[str, str], bytes] = {}
        self.remote: dict[tuple[str, str], bytes] = {}

    def write(self, ref: str, path: str, handle: Any) -> dict[str, Any]:
        self.written[(ref, path)] = handle.read()
        return {"path": path, "size_bytes": len(self.written[(ref, path)])}

    def download_to(self, ref: str, path: str, target: Path) -> Path:
        Path(target).write_bytes(self.remote[(ref, path)])
        return Path(target)


class FakeMachines:
    def __init__(self, stream: FakeStream | None = None) -> None:
        self.stream = stream
        self.files = FakeFiles()
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self.processes = SimpleNamespace(
            list=lambda ref: {"processes": [{"id": "p-1", "ref": ref}]},
            kill=lambda ref, pid: self.calls.append(("kill", (ref, pid), {})),
        )

    def exec(self, ref: str, line: str, **kwargs: Any) -> FakeStream:
        self.calls.append(("exec", (ref, line), kwargs))
        assert self.stream is not None
        return self.stream

    def reset(self, ref: str, scopes: list[str], **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("reset", (ref, scopes), kwargs))
        return {"results": [{"scope": s, "ok": True} for s in scopes]}


def _patch(patch_run, state, machines: FakeMachines) -> None:
    patch_run(machine, client=SimpleNamespace(machines=machines), state=state)


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ("./a.txt", None),
        ("/tmp/a.txt", None),
        ("me:/home/user/lemma/a", ("me", "/home/user/lemma/a")),
        ("me:notes.txt", ("me", "notes.txt")),
        ("mine:mac:/Users/me/a", ("mine:mac", "/Users/me/a")),
        ("pod:abc/builder:/home/user/x", ("pod:abc/builder", "/home/user/x")),
        ("pod:abc:builder:/home/user/x", ("pod:abc:builder", "/home/user/x")),
        ("pod:builder:dist/app.zip", ("pod:builder", "dist/app.zip")),
        # A path may hold colons too: the ref ends where its grammar does.
        ("me:/home/user/a:b", ("me", "/home/user/a:b")),
        ("mine:mac:/a:b", ("mine:mac", "/a:b")),
        ("mine:mac:notes:v2.txt", ("mine:mac", "notes:v2.txt")),
        ("pod:p:n:/path", ("pod:p:n", "/path")),
        ("pod:p:n:/a:b", ("pod:p:n", "/a:b")),
        ("pod:n:/a:b", ("pod:n", "/a:b")),
        ("pod:abc/builder:a:b", ("pod:abc/builder", "a:b")),
        ("pod:Team Pod:builder:x.txt", ("pod:Team Pod:builder", "x.txt")),
        ("pod:builder:My File:1.txt", ("pod:builder", "My File:1.txt")),
        (
            "11111111-1111-1111-1111-111111111111:/home/user/a",
            ("11111111-1111-1111-1111-111111111111", "/home/user/a"),
        ),
    ],
)
def test_machine_paths_split_into_ref_and_path(spec, expected) -> None:
    assert split_machine_path(spec) == expected


@pytest.mark.parametrize("spec", ["pod:builder", "mine:mac"])
def test_a_ref_with_no_path_is_a_usage_error(spec) -> None:
    with pytest.raises(typer.BadParameter):
        split_machine_path(spec)


def test_exec_streams_output_and_exits_with_the_commands_code(
    runner, patch_run, pod_state
) -> None:
    stream = FakeStream([("stdout", "hello\n"), ("stderr", "oops\n")], 3, "failed")
    machines = FakeMachines(stream)
    _patch(patch_run, pod_state, machines)

    result = runner.invoke(
        app, ["machine", "exec", "--env", "A=1", "pod:builder", "ls", "-la"]
    )

    assert result.exit_code == 3
    assert result.stdout == "hello\n"
    assert result.stderr == "oops\n"
    assert machines.calls == [
        (
            "exec",
            ("pod:builder", "ls -la"),
            {"cwd": None, "env": {"A": "1"}, "timeout_seconds": None},
        )
    ]


def test_exec_runs_a_single_argument_as_a_shell_line(
    runner, patch_run, json_state
) -> None:
    machines = FakeMachines(FakeStream([("stdout", "ok\n")], 0, "succeeded"))
    _patch(patch_run, json_state, machines)

    result = runner.invoke(
        app, ["machines", "exec", "--json", "me", "npm ci && npm test"]
    )

    assert result.exit_code == 0, result.stderr
    assert machines.calls[0][1] == ("me", "npm ci && npm test")
    assert json.loads(result.stdout) == {
        "process_id": "p-1",
        "state": "succeeded",
        "exit_code": 0,
        "stdout": "ok\n",
        "stderr": "",
    }


def test_cp_uploads_a_local_file_into_a_directory(
    runner, patch_run, json_state, tmp_path
) -> None:
    local = tmp_path / "report.csv"
    local.write_bytes(b"a,b\n")
    machines = FakeMachines()
    _patch(patch_run, json_state, machines)

    result = runner.invoke(app, ["machine", "cp", str(local), "me:/home/user/lemma/"])

    assert result.exit_code == 0, result.stderr
    assert machines.files.written == {("me", "/home/user/lemma/report.csv"): b"a,b\n"}


def test_cp_downloads_a_machine_file(runner, patch_run, json_state, tmp_path) -> None:
    machines = FakeMachines()
    machines.files.remote[("pod:builder", "/home/user/lemma/app.zip")] = b"PK"
    _patch(patch_run, json_state, machines)

    result = runner.invoke(
        app,
        ["machine", "cp", "pod:builder:/home/user/lemma/app.zip", str(tmp_path) + "/"],
    )

    assert result.exit_code == 0, result.stderr
    assert (tmp_path / "app.zip").read_bytes() == b"PK"


def test_cp_needs_exactly_one_side_on_a_machine(runner, patch_run, json_state) -> None:
    _patch(patch_run, json_state, FakeMachines())

    result = runner.invoke(app, ["machine", "cp", "./a", "./b"])

    assert result.exit_code == 1
    assert "<ref>:<path>" in result.stderr


def test_reset_of_work_losing_scopes_needs_confirm(
    runner, patch_run, json_state
) -> None:
    machines = FakeMachines()
    _patch(patch_run, json_state, machines)

    refused = runner.invoke(app, ["machine", "reset", "me", "--scope", "home", "-y"])
    assert refused.exit_code == 1
    assert "--confirm" in refused.stderr
    assert machines.calls == []

    accepted = runner.invoke(
        app,
        [
            "machine",
            "reset",
            "me",
            "-s",
            "home",
            "-s",
            "caches",
            "--confirm",
            "--forget-logins",
            "-y",
        ],
    )
    assert accepted.exit_code == 0, accepted.stderr
    assert machines.calls == [
        ("reset", ("me", ["home", "caches"]), {"confirm": True, "forget_logins": True})
    ]


@pytest.mark.parametrize(
    "args",
    [
        ["machine", "kill", "me", "p-1"],
        ["machine", "reset", "me", "--scope", "caches"],
        ["machine", "preview", "revoke", "me", "11111111-1111-1111-1111-111111111111"],
        ["machine", "logins", "forget", "me", "example.com"],
    ],
)
def test_destructive_machine_commands_require_yes(runner, args) -> None:
    """Refused before any client exists: no server is configured here, so a
    command that went on to call one would fail with a different message."""
    refused = runner.invoke(app, args)

    assert refused.exit_code == 1
    assert "--yes" in refused.stderr


def test_shell_refuses_without_a_terminal(runner) -> None:
    result = runner.invoke(app, ["machine", "shell", "me"])

    assert result.exit_code == 1
    assert "lemma machine exec me" in " ".join(result.stderr.split())


@pytest.mark.parametrize(
    ("words", "flag"),
    [
        (["--time-limit", "30", "ls"], "--time-limit"),
        (["--time-limit=30", "ls"], "--time-limit"),
        (["--cwd", "/tmp", "ls"], "--cwd"),
        (["-e", "A=1", "ls"], "-e"),
        (["--env=A=1", "ls"], "--env"),
    ],
)
def test_exec_refuses_its_own_option_after_the_ref(
    runner, patch_run, pod_state, words, flag
) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(patch_run, pod_state, machines)

    result = runner.invoke(app, ["machine", "exec", "me", *words])

    assert result.exit_code == 2
    message = " ".join(_STYLING.sub("", result.stderr).split())
    assert flag in message
    assert "options go before the ref" in message
    assert machines.calls == []


def test_exec_passes_anything_after_a_double_dash_through(
    runner, patch_run, pod_state
) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(patch_run, pod_state, machines)

    result = runner.invoke(app, ["machine", "exec", "me", "--", "--time-limit", "30"])

    assert result.exit_code == 0, result.stderr
    assert machines.calls[0][1] == ("me", "--time-limit 30")


def test_exec_asks_for_a_git_credential_by_connector_and_repositories(
    runner, patch_run, pod_state
) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(patch_run, pod_state, machines)

    result = runner.invoke(
        app,
        [
            "machine",
            "exec",
            "--git-credentials",
            "github:write",
            "--repo",
            "acme/api",
            "--repo",
            "acme/web",
            "pod:builder",
            "git push",
        ],
    )

    assert result.exit_code == 0, result.stderr
    asked = machines.calls[0][2]["git_credentials"]
    assert (asked.connector, asked.access, list(asked.repositories)) == (
        "github",
        "write",
        ["acme/api", "acme/web"],
    )


@pytest.mark.parametrize(
    ("spec", "repos", "problem"),
    [
        ("github:admin", None, "--git-credentials"),
        (":read", None, "--git-credentials"),
        (None, ["acme/api"], "--repo"),
    ],
)
def test_a_git_credential_it_cannot_read_is_a_usage_error(spec, repos, problem) -> None:
    with pytest.raises(typer.BadParameter) as refused:
        machine._git_credentials(spec, repos)

    assert refused.value.param_hint == problem


def test_no_git_credential_asks_for_none() -> None:
    assert machine._git_credentials(None, None) is None


@pytest.mark.parametrize(
    "words",
    [
        ["git", "clone", "x", "--repo", "acme/x"],
        ["git", "push", "--git-credentials=github:write"],
        ["make", "--time-limit", "30"],
        ["ls", "--pod", "other"],
        ["gh", "pr", "create", "--git-permission", "checks"],
    ],
)
def test_exec_refuses_an_exec_only_option_anywhere_in_the_command(
    runner, patch_run, pod_state, words
) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(patch_run, pod_state, machines)

    result = runner.invoke(app, ["machine", "exec", "pod:builder", *words])

    assert result.exit_code == 2
    # Rich boxes the error and wraps it; the border is not the message.
    message = " ".join(_STYLING.sub("", result.stderr).replace("│", " ").split())
    assert "options go before the ref" in message
    assert "put `--` before the command" in message
    assert machines.calls == []


def test_an_exec_only_option_after_a_double_dash_is_the_commands(
    runner, patch_run, pod_state
) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(patch_run, pod_state, machines)

    leading = runner.invoke(
        app, ["machine", "exec", "me", "--", "tool", "--repo", "acme/x"]
    )
    inside = runner.invoke(
        app, ["machine", "exec", "me", "tool", "--", "--repo", "acme/x"]
    )

    assert leading.exit_code == 0, leading.stderr
    assert inside.exit_code == 0, inside.stderr
    assert [call[1][1] for call in machines.calls] == [
        "tool --repo acme/x",
        "tool -- --repo acme/x",
    ]


def test_exec_pod_names_the_pod_a_bare_pod_ref_means(
    runner, patch_run, pod_state
) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(patch_run, pod_state, machines)

    bare = runner.invoke(app, ["machine", "exec", "--pod", "web", "pod:builder", "ls"])
    named = runner.invoke(
        app, ["machine", "exec", "--pod", "web", "pod:api:builder", "ls"]
    )

    assert bare.exit_code == 0, bare.stderr
    assert named.exit_code == 0, named.stderr
    assert [call[1][0] for call in machines.calls] == [
        "pod:web:builder",
        "pod:api:builder",
    ]


def test_exec_asks_for_further_app_permissions(runner, patch_run, pod_state) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(patch_run, pod_state, machines)

    result = runner.invoke(
        app,
        [
            "machine",
            "exec",
            "--git-credentials",
            "github:write",
            "--repo",
            "acme/api",
            "--git-permission",
            "issues",
            "--git-permission",
            "checks:read",
            "pod:builder",
            "gh issue comment 1 -b done",
        ],
    )

    assert result.exit_code == 0, result.stderr
    asked = machines.calls[0][2]["git_credentials"]
    assert dict(asked.permissions) == {"issues": "write", "checks": "read"}


@pytest.mark.parametrize(
    ("spec", "permissions", "problem"),
    [
        ("github", ["issues"], "--git-permission"),  # write on a read token
        ("github:write", ["issues:admin"], "--git-permission"),
        ("github:write", [":read"], "--git-permission"),
        (None, ["issues"], "--git-permission"),
    ],
)
def test_a_git_permission_it_cannot_read_is_a_usage_error(
    spec, permissions, problem
) -> None:
    with pytest.raises(typer.BadParameter) as refused:
        machine._git_credentials(spec, ["acme/api"] if spec else None, permissions)

    assert refused.value.param_hint == problem


def test_a_read_permission_rides_on_a_read_token() -> None:
    asked = machine._git_credentials("github", ["acme/api"], ["statuses:read"])

    assert asked.access == "read"
    assert dict(asked.permissions) == {"statuses": "read"}


def _session_pod(monkeypatch, config: dict[str, Any]) -> str | None:
    """The pod_id ``client_session`` builds the SDK client with."""
    from lemma_cli.cli_core import state as state_module

    seen: dict[str, Any] = {}

    class FakeLemma:
        def __init__(self, **kwargs: Any) -> None:
            seen.update(kwargs)

        def __enter__(self) -> FakeLemma:
            return self

        def __exit__(self, *_: object) -> None:
            return None

    import lemma_sdk

    monkeypatch.setattr(lemma_sdk, "Lemma", FakeLemma)
    cli_state = SimpleNamespace(
        server="default",
        server_source="config",
        config=config,
        base_url="http://127.0.0.1:1",
        token="t",
        timeout=5,
        no_verify_ssl=False,
    )
    with state_module.client_session(cli_state):  # type: ignore[arg-type]
        pass
    return seen["pod_id"]


def test_the_environments_pod_beats_the_stored_default(monkeypatch) -> None:
    monkeypatch.setenv("LEMMA_POD_ID", "env-pod")

    assert _session_pod(monkeypatch, {"defaults": {"pod_id": "stored"}}) == "env-pod"


def test_a_global_pod_beats_the_environments(monkeypatch) -> None:
    monkeypatch.setenv("LEMMA_POD_ID", "env-pod")
    config = {"_runtime": {"pod": "flag-pod"}, "defaults": {"pod_id": "stored"}}

    assert _session_pod(monkeypatch, config) == "flag-pod"


def test_the_stored_default_is_the_last_word(monkeypatch) -> None:
    assert _session_pod(monkeypatch, {"defaults": {"pod_id": "stored"}}) == "stored"
