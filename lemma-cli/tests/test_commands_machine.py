from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import typer
from typer.main import get_command

from lemma_cli.cli_core.app import app
from lemma_cli.cli_core.commands import machine
from lemma_cli.cli_core.commands.machine import split_machine_path

#: Help and usage errors come back Rich-rendered: coloured, wrapped and boxed
#: on a wide terminal such as CI's (FORCE_COLOR is set there), which can split
#: a flag like `--pod` with escape codes. Strip all of that before looking for
#: words in it -- the same pattern test_commands_decisions.py uses.
_STYLING = re.compile(r"\x1b\[[0-9;]*m")


def _plain(text: str) -> str:
    return " ".join(_STYLING.sub("", text).replace("\u2502", " ").split())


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

    #: The real ``run_shell`` drives these on the stream it is handed, so a
    #: fake stream it can run a whole shell session against offers them.
    def resize(self, columns: int, lines: int) -> None:
        pass

    def send_input(self, text: str) -> None:
        pass

    def close(self) -> None:
        pass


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


class FakeProcesses:
    def __init__(self, calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]]):
        self._calls = calls

    def list(self, ref: str = "me") -> dict[str, Any]:
        self._calls.append(("ps", (ref,), {}))
        return {"processes": [{"id": "p-1", "ref": ref}]}

    def kill(self, ref: str, pid: str) -> None:
        self._calls.append(("kill", (ref, pid), {}))


class FakeMachines:
    def __init__(self, stream: FakeStream | None = None) -> None:
        self.stream = stream
        self.files = FakeFiles()
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self.processes = FakeProcesses(self.calls)

    def exec(self, ref: str, line: str, **kwargs: Any) -> FakeStream:
        self.calls.append(("exec", (ref, line), kwargs))
        assert self.stream is not None
        return self.stream

    def reset(self, ref: str, scopes: list[str], **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("reset", (ref, scopes), kwargs))
        return {"results": [{"scope": s, "ok": True} for s in scopes]}


#: The pod `--pod` names in these tests, and the stored default it must beat.
POD_A = "11111111-1111-1111-1111-111111111111"
POD_B = "22222222-2222-2222-2222-222222222222"


def _state_with_pod(pod_id: str, output: str = "pretty") -> SimpleNamespace:
    """A CLI state whose stored default pod is ``pod_id`` (a UUID, as stored
    defaults are)."""
    return SimpleNamespace(
        config={"defaults": {"org_id": "org-1", "pod_id": pod_id}},
        output=output,
        full=False,
    )


def _patch(use_client, state, machines: FakeMachines) -> None:
    use_client(client=SimpleNamespace(machines=machines), state=state)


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
    runner, use_client
) -> None:
    stream = FakeStream([("stdout", "hello\n"), ("stderr", "oops\n")], 3, "failed")
    machines = FakeMachines(stream)
    _patch(use_client, _state_with_pod(POD_B), machines)

    result = runner.invoke(
        app, ["machine", "exec", "--env", "A=1", "pod:builder", "ls", "-la"]
    )

    assert result.exit_code == 3
    assert result.stdout == "hello\n"
    assert result.stderr == "oops\n"
    assert machines.calls == [
        (
            "exec",
            (f"pod:{POD_B}:builder", "ls -la"),
            {"cwd": None, "env": {"A": "1"}, "timeout_seconds": None},
        )
    ]


def test_exec_runs_a_single_argument_as_a_shell_line(runner, use_client) -> None:
    machines = FakeMachines(FakeStream([("stdout", "ok\n")], 0, "succeeded"))
    _patch(use_client, _state_with_pod(POD_B, "json"), machines)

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


def test_exec_with_pod_flag_targets_that_pod_not_the_stored_default(
    runner, use_client
) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(use_client, _state_with_pod(POD_B), machines)

    result = runner.invoke(
        app, ["machine", "exec", "--pod", POD_A, "pod:bay-1", "true"]
    )

    assert result.exit_code == 0, result.stderr
    ((verb, (ref, _line), _kwargs),) = machines.calls
    assert verb == "exec"
    assert ref == f"pod:{POD_A}:bay-1"
    assert POD_B not in ref


@pytest.mark.parametrize("flag", [["--pod", POD_A], [f"--pod={POD_A}"]])
def test_a_pod_flag_after_the_ref_is_a_usage_error(runner, use_client, flag) -> None:
    """Everything after the ref is the command, so a `--pod` typed there is
    swallowed into the shell line and the ref binds to the stored default
    pod. Refuse it rather than run on the wrong pod."""
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(use_client, _state_with_pod(POD_B), machines)

    result = runner.invoke(app, ["machine", "exec", "pod:bay-1", "true", *flag])

    assert result.exit_code == 2
    assert "--pod" in _plain(result.output)
    assert machines.calls == []  # nothing ran, on any pod


def test_a_bare_pod_ref_resolves_to_the_stored_default(runner, use_client) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(use_client, _state_with_pod(POD_B), machines)

    result = runner.invoke(app, ["machine", "exec", "pod:bay-1", "true"])

    assert result.exit_code == 0, result.stderr
    assert machines.calls[0][1][0] == f"pod:{POD_B}:bay-1"


def test_a_ref_and_flag_naming_different_pods_is_a_usage_error(
    runner, use_client
) -> None:
    """Either one would be ignored without a word, which is what W-13 was."""
    named = "33333333-3333-3333-3333-333333333333"
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(use_client, _state_with_pod(POD_B), machines)

    result = runner.invoke(
        app, ["machine", "exec", "--pod", POD_A, f"pod:{named}:bay-1", "true"]
    )

    assert result.exit_code == 2
    assert "pass one" in result.stderr
    assert machines.calls == []


def test_a_ref_and_flag_naming_the_same_pod_agree(runner, use_client) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(use_client, _state_with_pod(POD_B), machines)

    result = runner.invoke(
        app, ["machine", "exec", "--pod", POD_A, f"pod:{POD_A}:bay-1", "true"]
    )

    assert result.exit_code == 0, result.stderr
    assert machines.calls[0][1][0] == f"pod:{POD_A}:bay-1"


def test_a_quoted_command_may_itself_mention_pod(runner, use_client) -> None:
    """One argument is a shell line as written; a `--pod` inside it is the
    command's own, not the CLI's."""
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(use_client, _state_with_pod(POD_B), machines)

    result = runner.invoke(
        app, ["machine", "exec", "pod:bay-1", "kubectl logs --pod web"]
    )

    assert result.exit_code == 0, result.stderr
    assert machines.calls[0][1] == (
        f"pod:{POD_B}:bay-1",
        "kubectl logs --pod web",
    )


@pytest.mark.parametrize(
    "args",
    [
        ["machine", "ps", "--pod", POD_A, "me"],
        ["machine", "kill", "--pod", POD_A, "me", "p-1", "-y"],
    ],
)
def test_the_pod_flag_needs_a_pod_ref(runner, use_client, args) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(use_client, _state_with_pod(POD_B), machines)

    result = runner.invoke(app, args)

    assert result.exit_code == 2
    assert machines.calls == []


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["me", "true"], {"pod_id": POD_B}),
        (["--pod", POD_A, "me", "true"], {"pod_id": POD_A}),
        (["mine:mac", "true"], {"pod_id": POD_B}),
        # A pod's machine has a pod of its own.
        (["pod:bay-1", "true"], {}),
        (["--pod", POD_A, "pod:bay-1", "true"], {}),
    ],
)
def test_exec_on_your_own_machine_works_in_one_pod(
    runner, use_client, args, expected
) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(use_client, _state_with_pod(POD_B), machines)

    result = runner.invoke(app, ["machine", "exec", *args])

    assert result.exit_code == 0, result.stderr
    _verb, _args, kwargs = machines.calls[0]
    assert {k: v for k, v in kwargs.items() if k == "pod_id"} == expected


def test_exec_with_no_pod_selected_names_none(runner, use_client, monkeypatch) -> None:
    monkeypatch.delenv("LEMMA_POD_ID", raising=False)
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    state = SimpleNamespace(
        config={"defaults": {"org_id": "org-1"}}, output="pretty", full=False
    )
    _patch(use_client, state, machines)

    result = runner.invoke(app, ["machine", "exec", "me", "true"])

    assert result.exit_code == 0, result.stderr
    assert "pod_id" not in machines.calls[0][2]


def test_ps_and_kill_resolve_the_ref_like_exec(runner, use_client) -> None:
    machines = FakeMachines()
    _patch(use_client, _state_with_pod(POD_B), machines)

    listed = runner.invoke(app, ["machine", "ps", "--pod", POD_A, "pod:bay-1"])
    killed = runner.invoke(
        app, ["machine", "kill", "--pod", POD_A, "pod:bay-1", "p-1", "-y"]
    )

    assert (listed.exit_code, killed.exit_code) == (0, 0)
    assert machines.calls == [
        ("ps", (f"pod:{POD_A}:bay-1",), {}),
        ("kill", (f"pod:{POD_A}:bay-1", "p-1"), {}),
    ]


def test_shell_resolves_the_ref_like_exec(use_client, monkeypatch) -> None:
    """The real ``run_shell`` runs here, against the fake client with a real
    pty as its terminal: nothing inside the shell path is doubled. CliRunner
    cannot drive it -- it replaces sys.stdin/stdout with pipes, which the tty
    guard would rightly refuse -- so the click command is invoked directly.
    """
    pty = pytest.importorskip("pty")  # run_shell needs a POSIX terminal
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(use_client, _state_with_pod(POD_B), machines)
    master_fd, slave_fd = pty.openpty()
    stdin = os.fdopen(os.dup(slave_fd), encoding="utf-8")
    stdout = os.fdopen(os.dup(slave_fd), "w", encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", stdin)
    monkeypatch.setattr(sys, "stdout", stdout)
    try:
        code = get_command(app).main(
            ["machine", "shell", "--pod", POD_A, "pod:bay-1"],
            prog_name="lemma",
            standalone_mode=False,
        )
        assert code == 0
        ((verb, (ref, line), kwargs),) = machines.calls
        assert verb == "exec"
        assert (ref, line) == (f"pod:{POD_A}:bay-1", "bash -l")
        assert kwargs["via"] == "socket"
    finally:
        stdin.close()
        stdout.close()
        os.close(slave_fd)
        os.close(master_fd)


@pytest.mark.parametrize("command", ["exec", "shell", "ps", "kill"])
def test_machine_commands_advertise_the_pod_flag(runner, command) -> None:
    result = runner.invoke(app, ["machine", command, "--help"])

    assert result.exit_code == 0
    assert "--pod" in _plain(result.output)


def test_cp_uploads_a_local_file_into_a_directory(
    runner, use_client, json_state, tmp_path
) -> None:
    local = tmp_path / "report.csv"
    local.write_bytes(b"a,b\n")
    machines = FakeMachines()
    _patch(use_client, json_state, machines)

    result = runner.invoke(app, ["machine", "cp", str(local), "me:/home/user/lemma/"])

    assert result.exit_code == 0, result.stderr
    assert machines.files.written == {("me", "/home/user/lemma/report.csv"): b"a,b\n"}


def test_cp_downloads_a_machine_file(runner, use_client, json_state, tmp_path) -> None:
    machines = FakeMachines()
    machines.files.remote[("pod:builder", "/home/user/lemma/app.zip")] = b"PK"
    _patch(use_client, json_state, machines)

    result = runner.invoke(
        app,
        ["machine", "cp", "pod:builder:/home/user/lemma/app.zip", str(tmp_path) + "/"],
    )

    assert result.exit_code == 0, result.stderr
    assert (tmp_path / "app.zip").read_bytes() == b"PK"


def test_cp_needs_exactly_one_side_on_a_machine(runner, use_client, json_state) -> None:
    _patch(use_client, json_state, FakeMachines())

    result = runner.invoke(app, ["machine", "cp", "./a", "./b"])

    assert result.exit_code == 1
    assert "<ref>:<path>" in result.stderr


def test_reset_of_work_losing_scopes_needs_confirm(
    runner, use_client, json_state
) -> None:
    machines = FakeMachines()
    _patch(use_client, json_state, machines)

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
    runner, use_client, pod_state, words, flag
) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(use_client, pod_state, machines)

    result = runner.invoke(app, ["machine", "exec", "me", *words])

    assert result.exit_code == 2
    message = " ".join(_STYLING.sub("", result.stderr).split())
    assert flag in message
    assert "options go before the ref" in message
    assert machines.calls == []


def test_exec_passes_anything_after_a_double_dash_through(runner, use_client) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(use_client, _state_with_pod(POD_B), machines)

    result = runner.invoke(app, ["machine", "exec", "me", "--", "--time-limit", "30"])

    assert result.exit_code == 0, result.stderr
    assert machines.calls[0][1] == ("me", "--time-limit 30")


def test_exec_asks_for_a_git_credential_by_connector_and_repositories(
    runner, use_client
) -> None:
    # A UUID stored default, so exec's pod: ref resolves without an API call.
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(use_client, _state_with_pod(POD_B), machines)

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
    runner, use_client, pod_state, words
) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(use_client, pod_state, machines)

    result = runner.invoke(app, ["machine", "exec", "pod:builder", *words])

    assert result.exit_code == 2
    # Rich boxes the error and wraps it; the border is not the message.
    message = " ".join(_STYLING.sub("", result.stderr).replace("│", " ").split())
    assert "options go before the ref" in message
    assert "put `--` before the command" in message
    assert machines.calls == []


def test_an_exec_only_option_after_a_double_dash_is_the_commands(
    runner, use_client
) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(use_client, _state_with_pod(POD_B), machines)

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


def test_a_pod_named_by_name_goes_to_the_api_as_written(
    runner, use_client, pod_state
) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(use_client, pod_state, machines)

    bare = runner.invoke(app, ["machine", "exec", "--pod", "web", "pod:builder", "ls"])
    named = runner.invoke(app, ["machine", "exec", "pod:api:builder", "ls"])

    assert bare.exit_code == 0, bare.stderr
    assert named.exit_code == 0, named.stderr
    assert [call[1][0] for call in machines.calls] == [
        "pod:web:builder",
        "pod:api:builder",
    ]


def test_exec_asks_for_further_app_permissions(runner, use_client, pod_state) -> None:
    machines = FakeMachines(FakeStream([], 0, "succeeded"))
    _patch(use_client, pod_state, machines)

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
