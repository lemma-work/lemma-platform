"""Function revisions, app releases, column changes, public rows and web widgets.

Each command is run for real against a recording client; the assertion is the
SDK call it made, since that call is the whole of what it does.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from lemma_cli.cli_core.app import app

POD_ID = "11111111-1111-1111-1111-111111111111"
WIDGET_ID = "33333333-3333-3333-3333-333333333333"


class Recorder:
    """A pod resource that records every call and answers with ``answers``."""

    def __init__(self, **answers: Any) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self._answers = answers

    def __getattr__(self, verb: str):
        def call(*args: Any, **kwargs: Any) -> Any:
            self.calls.append((verb, args, kwargs))
            return self._answers.get(verb, {"verb": verb})

        return call


@pytest.fixture
def pod(use_client, json_state):
    """Select POD_ID and serve ``resources`` as that pod's."""
    json_state.config["_runtime"]["pod"] = POD_ID
    opened: list[str] = []

    def _use(**resources: Recorder) -> None:
        def open_pod(pod_id: str) -> SimpleNamespace:
            opened.append(pod_id)
            return SimpleNamespace(**resources)

        use_client(client=SimpleNamespace(pod=open_pod), state=json_state)

    yield _use
    assert set(opened) <= {POD_ID}


def test_function_revisions_list_get_promote(runner, pod) -> None:
    functions = Recorder()
    pod(functions=functions)

    for argv in (
        ["functions", "revisions", "list", "triage", "--limit", "5"],
        ["functions", "revisions", "list", "triage", "--all"],
        ["functions", "revisions", "get", "triage", "r3"],
        ["functions", "revisions", "promote", "triage", "r2"],
    ):
        result = runner.invoke(app, argv)
        assert result.exit_code == 0, result.stderr

    assert functions.calls == [
        ("revisions", ("triage",), {"limit": 5, "page_token": None}),
        ("all_revisions", ("triage",), {"page_size": 50}),
        ("revision", ("triage", "r3"), {}),
        ("promote_revision", ("triage", "r2"), {}),
    ]


def test_app_releases_list_and_promote(runner, pod) -> None:
    apps = Recorder()
    pod(apps=apps)

    listed = runner.invoke(app, ["apps", "releases", "list", "dash", "--limit", "2"])
    promoted = runner.invoke(app, ["apps", "releases", "promote", "dash", "v6"])

    assert listed.exit_code == 0, listed.stderr
    assert promoted.exit_code == 0, promoted.stderr
    assert apps.calls == [
        ("list_releases", ("dash",), {"limit": 2, "page_token": None}),
        ("promote_release", ("dash", "v6"), {}),
    ]


def test_update_column_sends_every_option_plus_the_new_ones(runner, pod) -> None:
    tables = Recorder(
        get={
            "name": "tickets",
            "columns": [
                {"name": "priority", "type": "ENUM", "options": ["low", "high"]}
            ],
        }
    )
    pod(tables=tables)

    result = runner.invoke(
        app,
        [
            "tables",
            "update-column",
            "tickets",
            "priority",
            "--add-option",
            "urgent",
            "--add-option",
            "low",
            "--drop-foreign-key",
        ],
    )

    assert result.exit_code == 0, result.stderr
    verb, args, _ = tables.calls[-1]
    assert (verb, args[:2]) == ("update_column", ("tickets", "priority"))
    assert args[2].to_dict() == {
        "options": ["low", "high", "urgent"],
        "drop_foreign_key": True,
    }


def test_update_column_names_a_missing_column(runner, pod) -> None:
    tables = Recorder(get={"name": "tickets", "columns": []})
    pod(tables=tables)

    result = runner.invoke(
        app, ["tables", "update-column", "tickets", "nope", "--add-option", "x"]
    )

    assert result.exit_code == 1
    assert "no column 'nope'" in result.stderr
    assert [verb for verb, _, _ in tables.calls] == ["get"]


def test_update_column_needs_a_change(runner, pod) -> None:
    pod(tables=Recorder())
    assert runner.invoke(app, ["tables", "update-column", "t", "c"]).exit_code == 2


def test_public_rows_open_show_list_close(runner, pod) -> None:
    tables = Recorder()
    pod(tables=tables)

    for argv in (
        [
            "tables",
            "public-rows",
            "open",
            "signups",
            "--column",
            "name",
            "-c",
            "email",
            "--audience",
            "contacts",
            "--answers-per-day",
            "100",
        ],
        ["tables", "public-rows", "show", "signups"],
        ["tables", "public-rows", "list"],
        ["tables", "public-rows", "close", "signups", "--yes"],
    ):
        result = runner.invoke(app, argv)
        assert result.exit_code == 0, result.stderr

    assert tables.calls == [
        (
            "open_public_rows",
            ("signups",),
            {
                "columns": ["name", "email"],
                "audience": "contacts",
                "answers_per_day": 100,
            },
        ),
        ("public_rows", ("signups",), {}),
        ("list_public_rows", (), {}),
        ("close_public_rows", ("signups",), {}),
    ]


def test_public_rows_refuses_an_unknown_audience(runner, pod) -> None:
    tables = Recorder()
    pod(tables=tables)

    result = runner.invoke(
        app,
        ["tables", "public-rows", "open", "t", "-c", "a", "--audience", "everyone"],
    )

    assert result.exit_code == 2
    assert tables.calls == []


def test_web_widget_create_sends_only_what_was_given(runner, pod) -> None:
    widgets = Recorder()
    pod(web_widgets=widgets)

    result = runner.invoke(
        app,
        [
            "web-widgets",
            "create",
            "Website",
            "--answer",
            "anyone",
            "--origin",
            "https://example.com",
        ],
    )

    assert result.exit_code == 0, result.stderr
    assert widgets.calls == [
        (
            "create",
            (
                {
                    "name": "Website",
                    "allowed_origins": ["https://example.com"],
                    "answer": "anyone",
                },
            ),
            {},
        )
    ]


def test_web_widget_named_by_name_is_resolved_to_its_id(runner, pod) -> None:
    widgets = Recorder(list={"items": [{"id": WIDGET_ID, "name": "Website"}]})
    pod(web_widgets=widgets)

    updated = runner.invoke(app, ["web-widgets", "update", "Website", "--any-origin"])
    reissued = runner.invoke(app, ["web-widgets", "reissue", WIDGET_ID, "-y"])
    deleted = runner.invoke(app, ["--json", "web-widgets", "delete", "Website", "-y"])

    assert updated.exit_code == 0, updated.stderr
    assert reissued.exit_code == 0, reissued.stderr
    assert deleted.exit_code == 0, deleted.stderr
    assert [call for call in widgets.calls if call[0] != "list"] == [
        ("update", (WIDGET_ID, {"allowed_origins": []}), {}),
        ("reissue", (WIDGET_ID,), {}),
        ("delete", (WIDGET_ID,), {}),
    ]
    assert json.loads(deleted.stdout) == {"ok": True, "deleted": WIDGET_ID}


def test_web_widget_unknown_name_fails_before_any_change(runner, pod) -> None:
    widgets = Recorder(list={"items": []})
    pod(web_widgets=widgets)

    result = runner.invoke(app, ["web-widgets", "delete", "Nope", "-y"])

    assert result.exit_code == 1
    assert "No web widget named 'Nope'" in result.stderr
    assert [verb for verb, _, _ in widgets.calls] == ["list"]
