from __future__ import annotations

import io
import json
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile

from typer.testing import CliRunner

from lemma_cli.cli_core.app import app
from lemma_cli.cli_core.commands import apps

runner = CliRunner()


def _make_client_and_captured():
    captured = {}

    class FakeApps:
        def list(self, *, limit=100):
            captured["limit"] = limit
            return {
                "items": [
                    {"id": "app-1", "name": "my-app", "url": "https://app.example.com"}
                ]
            }

        def get(self, name):
            captured["get"] = name
            return {"id": "app-1", "name": name}

        def create(self, request):
            captured["create"] = (
                request.to_dict() if hasattr(request, "to_dict") else request
            )
            return {"id": "app-1", "name": "my-app"}

        def update(self, name, request):
            captured["update"] = name
            captured["update_payload"] = (
                request.to_dict() if hasattr(request, "to_dict") else request
            )
            return {"id": "app-1", "name": name}

        def delete(self, name):
            captured["deleted"] = name

    class FakePod:
        def __init__(self):
            self.apps = FakeApps()

    class FakeClient:
        def pod(self, pod_id):
            captured["pod_id"] = pod_id
            return FakePod()

    return FakeClient(), captured


def _patch(monkeypatch, client):
    state = SimpleNamespace(
        config={"_runtime": {"pod": "pod-1"}, "defaults": {"org_id": "org-1"}},
        output="pretty",
        full=False,
    )
    monkeypatch.setattr(apps, "run_with_client", lambda ctx, fn: fn(client, state))


def test_apps_list_dispatches_api(monkeypatch):
    client, captured = _make_client_and_captured()
    _patch(monkeypatch, client)

    result = runner.invoke(app, ["--pod", "pod-1", "apps", "list"])

    assert result.exit_code == 0, result.stdout
    assert "my-app" in result.stdout
    assert captured["pod_id"] == "pod-1"


def test_apps_list_limit_flag(monkeypatch):
    client, captured = _make_client_and_captured()
    _patch(monkeypatch, client)

    result = runner.invoke(app, ["--pod", "pod-1", "apps", "list", "--limit", "5"])

    assert result.exit_code == 0, result.stdout
    assert captured["limit"] == 5


def test_apps_list_json_output(monkeypatch):
    client, _ = _make_client_and_captured()
    state = SimpleNamespace(
        config={"_runtime": {"pod": "pod-1"}, "defaults": {"org_id": "org-1"}},
        output="json",
        full=False,
    )
    monkeypatch.setattr(apps, "run_with_client", lambda ctx, fn: fn(client, state))

    result = runner.invoke(app, ["--json", "--pod", "pod-1", "apps", "list"])

    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    assert "items" in payload


def test_apps_get_dispatches_api(monkeypatch):
    client, captured = _make_client_and_captured()
    _patch(monkeypatch, client)

    result = runner.invoke(app, ["apps", "get", "my-app", "--pod", "pod-1"])

    assert result.exit_code == 0, result.stdout
    assert captured["get"] == "my-app"


def test_apps_create_dispatches_api(monkeypatch):
    client, captured = _make_client_and_captured()
    _patch(monkeypatch, client)

    payload = json.dumps({"name": "my-app"})
    result = runner.invoke(app, ["--pod", "pod-1", "apps", "create", "--data", payload])

    assert result.exit_code == 0, result.stdout
    assert captured["create"]["name"] == "my-app"


def test_apps_update_dispatches_api(monkeypatch):
    client, captured = _make_client_and_captured()
    _patch(monkeypatch, client)

    payload = json.dumps({"description": "updated"})
    result = runner.invoke(
        app, ["apps", "update", "my-app", "--data", payload, "--pod", "pod-1"]
    )

    assert result.exit_code == 0, result.stdout
    assert captured["update"] == "my-app"
    assert captured["update_payload"]["description"] == "updated"


def test_apps_delete_with_yes_dispatches_api(monkeypatch):
    client, captured = _make_client_and_captured()
    _patch(monkeypatch, client)

    result = runner.invoke(app, ["apps", "delete", "my-app", "--yes", "--pod", "pod-1"])

    assert result.exit_code == 0, result.stdout
    assert captured.get("deleted") == "my-app"


def test_apps_delete_without_yes_refuses_noninteractive(monkeypatch):
    client, _ = _make_client_and_captured()
    _patch(monkeypatch, client)

    result = runner.invoke(app, ["apps", "delete", "my-app", "--pod", "pod-1"])

    assert result.exit_code != 0
    assert "--yes" in result.stderr or "non-interactive" in result.stderr


def test_apps_init_writes_server_binding(tmp_path, monkeypatch):
    # `app init` binds the folder to the pod on the active server so later commands
    # target it. Isolated config -> fresh "lemma-cloud" server (writable).
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / "config.json"
    target = tmp_path / "web"

    result = runner.invoke(
        app,
        [
            "--config-file",
            str(cfg),
            "--pod",
            "pod-abc",
            "apps",
            "init",
            str(target),
            "--no-install",
        ],
    )

    assert result.exit_code == 0, result.output
    binding = target / ".lemma.lemma-cloud.env"
    assert binding.exists()
    assert "LEMMA_POD_ID=pod-abc" in binding.read_text(encoding="utf-8")
    assert "LEMMA_SERVER=lemma-cloud" in (target / ".lemma.env").read_text(
        encoding="utf-8"
    )


def test_apps_open_never_puts_the_token_in_argv(monkeypatch):
    """argv is world-readable on Linux and is captured by execve auditing.

    A bearer token passed as a command-line argument is therefore readable by
    any other local user while the call runs, and afterwards in the audit log.
    """
    secret = "SECRET-SESSION-TOKEN"
    calls: list[dict] = []

    def fake_run(command, **kwargs):
        config = ""
        if "--config" in command:
            config = Path(command[command.index("--config") + 1]).read_text()
        calls.append(
            {"command": command, "input": kwargs.get("input", ""), "config": config}
        )
        return SimpleNamespace(returncode=0, stdout="[]", stderr="")

    monkeypatch.setattr(
        apps.shutil, "which", lambda _name: "/usr/local/bin/agent-browser"
    )
    monkeypatch.setattr(apps.subprocess, "run", fake_run)
    monkeypatch.setattr(apps, "resolve_token", lambda *a, **k: secret)
    monkeypatch.setattr(
        apps, "resolve_base_url", lambda *a, **k: "https://api.example.com"
    )
    monkeypatch.setattr(
        apps, "resolve_auth_url", lambda *a, **k: "https://auth.example.com"
    )

    client, _ = _make_client_and_captured()
    _patch(monkeypatch, client)

    result = runner.invoke(
        app, ["--pod", "pod-1", "apps", "open", "--url", "https://app.example.com"]
    )

    assert result.exit_code == 0, result.output
    assert calls, "agent-browser was never invoked"
    for call in calls:
        assert secret not in " ".join(call["command"]), call["command"]
    # It still reaches the browser -- as localStorage over stdin, and as the
    # API header through a private config file -- where the process table
    # cannot see it.
    assert any(secret in call["input"] for call in calls)
    assert any(secret in call["config"] for call in calls)


def _agent_browser_signed_in_through_the_environment(monkeypatch, home):
    """The token and addresses as a sandbox supplies them -- environment
    variables the CLI's own resolvers read, so nothing inside `apps open` is
    replaced -- and agent-browser recorded rather than run: each call's
    command, its batch items, and the config file it was handed (read while it
    still exists)."""
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("LEMMA_SERVER", raising=False)
    monkeypatch.delenv("AGENT_BROWSER_CONFIG", raising=False)
    monkeypatch.setenv("LEMMA_TOKEN", "tok")
    monkeypatch.setenv("LEMMA_BASE_URL", "https://api.example.com")
    monkeypatch.setenv("LEMMA_AUTH_URL", "https://auth.example.com")
    calls: list[dict] = []

    def fake_run(command, **kwargs):
        config = {}
        if "--config" in command:
            config = json.loads(
                Path(command[command.index("--config") + 1]).read_text()
            )
        calls.append(
            {
                "command": command,
                "items": json.loads(kwargs["input"]),
                "config": config,
            }
        )
        return SimpleNamespace(returncode=0, stdout="[]", stderr="")

    monkeypatch.setattr(
        apps.shutil, "which", lambda _name: "/usr/local/bin/agent-browser"
    )
    monkeypatch.setattr(apps.subprocess, "run", fake_run)
    return calls


def _open_signed_in():
    result = runner.invoke(app, ["apps", "open", "--url", "https://app.example.com"])
    assert result.exit_code == 0, result.output


def test_apps_open_sends_no_global_option_inside_a_batch_item(monkeypatch, tmp_path):
    """agent-browser 0.42+ rejects a global option such as `--headers` inside a
    batch item, which broke `lemma apps open` on every new machine."""
    calls = _agent_browser_signed_in_through_the_environment(monkeypatch, tmp_path)
    (tmp_path / ".agent-browser").mkdir()
    (tmp_path / ".agent-browser" / "config.json").write_text('{"headed": true}')

    _open_signed_in()

    for call in calls:
        for item in call["items"]:
            assert "--headers" not in item, item
    first = calls[0]["command"]
    assert first[:2] == ["agent-browser", "--config"]
    assert first[3:] == ["batch", "--bail"]
    # The user's own settings ride along with the header.
    assert calls[0]["config"]["headed"] is True
    assert json.loads(calls[0]["config"]["headers"]) == {"Authorization": "Bearer tok"}
    # The temporary config is gone once the call returns.
    assert not Path(first[2]).exists()


def test_apps_open_keeps_the_sandbox_browser_config(monkeypatch, tmp_path):
    """`--config` replaces `$AGENT_BROWSER_CONFIG`, which in a workspace holds
    the proxy, profile and Chrome the sandbox's browser needs."""
    calls = _agent_browser_signed_in_through_the_environment(monkeypatch, tmp_path)
    sandbox = tmp_path / "config.json"
    sandbox.write_text('{"proxy": "http://proxy:3128", "profile": "/home/user/p"}')
    monkeypatch.setenv("AGENT_BROWSER_CONFIG", str(sandbox))

    _open_signed_in()

    config = calls[0]["config"]
    assert config["proxy"] == "http://proxy:3128"
    assert config["profile"] == "/home/user/p"
    assert json.loads(config["headers"]) == {"Authorization": "Bearer tok"}


def test_apps_open_keeps_the_projects_browser_settings(monkeypatch, tmp_path):
    """With no `$AGENT_BROWSER_CONFIG`, agent-browser also reads the allowlisted
    keys of `./agent-browser.json`; `--config` turns that discovery off, so
    those keys are carried over, over the user's own."""
    calls = _agent_browser_signed_in_through_the_environment(monkeypatch, tmp_path)
    (tmp_path / ".agent-browser").mkdir()
    (tmp_path / ".agent-browser" / "config.json").write_text(
        '{"userAgent": "user", "colorScheme": "dark"}'
    )
    project = tmp_path / "project"
    project.mkdir()
    (project / "agent-browser.json").write_text(
        '{"userAgent": "project", "proxy": "http://not-allowlisted"}'
    )
    monkeypatch.chdir(project)

    _open_signed_in()

    config = calls[0]["config"]
    assert config["userAgent"] == "project"
    assert config["colorScheme"] == "dark"
    # agent-browser ignores a project file's other keys; so does this.
    assert "proxy" not in config


_POD_UUID = "01a02962-89c2-72be-a2d8-9c6966f24104"


def _zip_bytes(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _pull_client(*, source: bytes, dist: bytes):
    class FakeApps:
        def download_source_archive(self, name):
            return source

        def download_dist_archive(self, name):
            return dist

    class FakeClient:
        def pod(self, pod_id):
            return SimpleNamespace(apps=FakeApps())

    return FakeClient()


def test_apps_pull_writes_the_source_tree(monkeypatch, tmp_path):
    client = _pull_client(
        source=_zip_bytes({"package.json": "{}", "src/main.ts": "run()"}),
        dist=_zip_bytes({"index.html": "<html>built</html>"}),
    )
    _patch(monkeypatch, client)
    target = tmp_path / "my-app"

    result = runner.invoke(
        app, ["apps", "pull", "my-app", str(target), "--pod", _POD_UUID]
    )

    assert result.exit_code == 0, result.stdout
    assert (target / "package.json").read_text() == "{}"
    assert (target / "src" / "main.ts").read_text() == "run()"


def test_apps_pull_falls_back_to_dist_and_says_so(monkeypatch, tmp_path):
    """An app deployed before its source was stored has only built output.
    Writing it silently would look like the code the author wrote."""
    client = _pull_client(source=b"", dist=_zip_bytes({"index.html": "<h1>hi</h1>"}))
    _patch(monkeypatch, client)
    target = tmp_path / "my-app"

    result = runner.invoke(
        app, ["apps", "pull", "my-app", str(target), "--pod", _POD_UUID]
    )

    assert result.exit_code == 0, result.stdout
    assert (target / "index.html").read_text() == "<h1>hi</h1>"
    assert "no stored source" in result.stderr


def test_apps_pull_refuses_to_clobber_a_non_empty_directory(monkeypatch, tmp_path):
    client = _pull_client(source=_zip_bytes({"index.html": "<h1>new</h1>"}), dist=b"")
    _patch(monkeypatch, client)
    target = tmp_path / "my-app"
    target.mkdir()
    (target / "notes.md").write_text("mine")

    result = runner.invoke(
        app, ["apps", "pull", "my-app", str(target), "--pod", _POD_UUID]
    )

    assert result.exit_code != 0
    assert (target / "notes.md").read_text() == "mine"

    forced = runner.invoke(
        app,
        ["apps", "pull", "my-app", str(target), "--pod", _POD_UUID, "--force"],
    )

    assert forced.exit_code == 0, forced.stdout
    assert not (target / "notes.md").exists()
    assert (target / "index.html").read_text() == "<h1>new</h1>"
