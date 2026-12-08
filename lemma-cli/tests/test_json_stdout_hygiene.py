"""With `--output json`, stdout is the result and nothing else.

Every `| jq`, and every agent driving the CLI, parses stdout. A hint, a warning
or a "Next:" line printed there beside the JSON made the whole stream
unparseable -- exactly on the commands that had something worth saying.
Diagnostics go to stderr (`io.hint`, `io.warn`); these run representative
commands in JSON mode and parse what they print.
"""

from __future__ import annotations

import io
import json
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile

from typer.testing import CliRunner

from lemma_cli.cli_core.app import app
from lemma_cli.cli_core.commands import apps, pods, workflows

runner = CliRunner()

_POD = "01a02962-89c2-72be-a2d8-9c6966f24104"


def _json(result) -> object:
    assert result.exit_code == 0, result.stderr
    return json.loads(result.stdout)


def _state() -> SimpleNamespace:
    return SimpleNamespace(
        config={"_runtime": {"pod": _POD}, "defaults": {"org_id": _POD}},
        output="json",
        full=False,
    )


def test_pods_create_prints_only_the_pod(patch_run):
    created = {"id": "pod_x", "name": "demo"}
    client = SimpleNamespace(
        pods=SimpleNamespace(create=lambda request: created),
        org_id=_POD,
        organizations=SimpleNamespace(),
    )
    patch_run(pods, client=client, state=_state())

    result = runner.invoke(app, ["--output", "json", "pods", "create", "demo"])

    assert _json(result)["id"] == "pod_x"
    # The "not active yet" advice is still given -- on stderr.
    assert "LEMMA_POD_ID=pod_x" in result.stderr


def _zip(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def test_apps_pull_keeps_its_warning_and_next_step_off_stdout(patch_run, tmp_path):
    fake_apps = SimpleNamespace(
        download_source_archive=lambda name: b"",
        download_dist_archive=lambda name: _zip({"index.html": "<h1>hi</h1>"}),
    )
    client = SimpleNamespace(pod=lambda pod_id: SimpleNamespace(apps=fake_apps))
    patch_run(apps, client=client, state=_state())

    result = runner.invoke(
        app,
        [
            "--output",
            "json",
            "apps",
            "pull",
            "my-app",
            str(tmp_path / "my-app"),
            "--pod",
            _POD,
        ],
    )

    assert _json(result)["archive"] == "dist"
    assert "no stored source" in result.stderr
    assert "Next:" in result.stderr


def test_workflow_waits_print_only_the_rows(patch_run):
    waits = {
        "items": [
            {
                "wait": {"node_id": "approve", "created_at": "2026-12-01"},
                "run": {"id": "run-1", "status": "WAITING"},
            }
        ]
    }
    client = SimpleNamespace(
        pod=lambda pod_id: SimpleNamespace(
            workflows=SimpleNamespace(list_my_waits=lambda limit: waits)
        )
    )
    patch_run(workflows, client=client, state=_state())

    result = runner.invoke(
        app, ["--output", "json", "workflows", "runs", "waiting", "--pod", _POD]
    )

    assert isinstance(_json(result), dict)


def test_an_ignored_request_field_is_warned_about_on_stderr(capsys):
    from lemma_sdk.openapi_client.models.pod_create_request import PodCreateRequest

    from lemma_cli.cli_core.payload import build_request

    build_request(
        PodCreateRequest, {"organization_id": _POD, "name": "demo", "bogus": 1}
    )

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "bogus" in captured.err
