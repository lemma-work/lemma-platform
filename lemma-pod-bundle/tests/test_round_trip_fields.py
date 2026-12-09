"""What an export writes is what an import reads.

Each case here feeds a normalizer the shape the API returns today -- runtime
fields, deprecated nulls and all -- and checks the bundle it writes is one the
importers take: nothing they would refuse by name, nothing they would mistake
for something else, and nothing a definition says left behind.
"""

from __future__ import annotations

import json
from pathlib import Path

from lemma_pod_bundle.apply_fields import (
    SCHEDULE_APPLY_FIELDS,
    SCHEDULE_BUNDLE_FIELDS,
    names_an_account,
)
from lemma_pod_bundle.normalize import (
    _normalize_function_payload,
    _normalize_schedule_payload,
    _normalize_surface_payload,
    _sanitize_function_payload_for_import,
    _sanitize_schedule_payload_for_import,
    functions_open_to_contacts,
)

#: A schedule as `GET /pods/{pod}/schedules/{id}` returns it.
SCHEDULE_RESPONSE = {
    "id": "s1",
    "pod_id": "p1",
    "user_id": "u1",
    "name": "new_rows",
    "schedule_type": "DATASTORE",
    "agent_id": "a1",
    "agent_name": "triage",
    "workflow_id": None,
    "workflow_name": None,
    "config": {"table_name": "leads", "operations": ["INSERT"]},
    "instruction": "Triage it.",
    "pod_connector": None,
    "account_id": None,
    "connector_trigger_id": None,
    "filter_instruction": None,
    "filter_output_schema": None,
    "include_outside_rows": True,
    "visibility": "POD",
    "is_active": False,
    "is_internal": False,
    "consecutive_failures": 0,
    "paused_by_failures": False,
    "paused_reason": None,
    "last_error": None,
    "last_fire_status": None,
    "last_fired_at": None,
    "last_run_id": None,
    "next_fire_at": "2026-12-09T09:00:00Z",
    "next_fire_at_local": "2026-12-09T09:00:00+00:00",
    "listening": None,
    "allowed_actions": ["schedule.update"],
    "created_at": "2026-12-01T00:00:00Z",
    "updated_at": "2026-12-01T00:00:00Z",
}


def test_an_exported_schedule_carries_its_definition_and_nothing_else():
    exported = _normalize_schedule_payload(SCHEDULE_RESPONSE)

    assert set(exported) <= SCHEDULE_BUNDLE_FIELDS
    assert exported["include_outside_rows"] is True
    assert exported["is_active"] is False
    assert exported["config"] == {"table_name": "leads", "operations": ["INSERT"]}


def test_a_null_account_is_not_exported_and_does_not_name_one():
    """The API returns the deprecated `account_id` as null on every schedule.
    Copied through, both importers read it as a schedule exported before pod
    connectors and left every one of them out."""
    assert "account_id" not in _normalize_schedule_payload(SCHEDULE_RESPONSE)
    assert not names_an_account({"account_id": None})
    # A variable resolved to nothing still names one the importer left out.
    assert names_an_account({"account_id": ""})
    assert not names_an_account({})
    assert names_an_account({"account_id": "${gmail_account}"})


def test_a_bundle_from_an_older_exporter_still_imports_its_schedules():
    sanitized = _sanitize_schedule_payload_for_import(
        {key: value for key, value in SCHEDULE_RESPONSE.items() if key != "id"}
    )

    assert set(sanitized) <= SCHEDULE_BUNDLE_FIELDS
    assert "account_id" not in sanitized


def test_an_account_a_bundle_names_is_kept_for_the_importer_to_translate():
    sanitized = _sanitize_schedule_payload_for_import(
        {"name": "inbox", "schedule_type": "WEBHOOK", "account_id": "${inbox}"}
    )
    assert sanitized["account_id"] == "${inbox}"


def test_both_importers_send_outside_rows():
    assert "include_outside_rows" in SCHEDULE_APPLY_FIELDS


def test_a_function_closed_to_contacts_exports_nothing_about_it():
    exported = _normalize_function_payload(
        {"name": "f", "code": "x", "contacts_invoke": False}
    )
    assert "contacts_invoke" not in exported


def test_a_function_open_to_contacts_says_so_and_is_not_opened_on_import(
    tmp_path: Path,
):
    exported = _normalize_function_payload(
        {"name": "lookup", "code": "x", "contacts_invoke": True}
    )
    assert exported["contacts_invoke"] is True
    # Neither function request takes it: sent, it was refused by name.
    assert "contacts_invoke" not in _sanitize_function_payload_for_import(exported)

    resource = tmp_path / "functions" / "lookup"
    resource.mkdir(parents=True)
    (resource / "lookup.json").write_text(json.dumps(exported))
    closed = tmp_path / "functions" / "other"
    closed.mkdir()
    (closed / "other.json").write_text(json.dumps({"name": "other", "code": "x"}))

    notes = functions_open_to_contacts(tmp_path)

    assert len(notes) == 1
    assert "'lookup'" in notes[0] and "not open here" in notes[0]
    assert functions_open_to_contacts(tmp_path / "missing") == []


def test_a_surface_carries_whom_it_answers_and_what_it_may_send():
    exported = _normalize_surface_payload(
        {
            "name": "desk",
            "platform": "SLACK",
            "status": "ACTIVE",
            "config": {
                "send_policy": {"allow_send": True},
                "slack": {"app_name": "help-desk"},
                "groups": {"answers_outsiders": False},
                "contacts": {"answer": "known", "looked_after_by": "member-1"},
            },
        }
    )

    assert exported["config"] == {
        "send_policy": {"allow_send": True},
        "slack": {"app_name": "help-desk"},
        "groups": {"answers_outsiders": False},
        # Who looks after them is a member of the source pod: the importer.
        "contacts": {"answer": "known"},
    }


def test_a_surface_writes_its_policies_even_at_their_defaults():
    """Importing onto an existing surface updates it, and an update keeps what
    it is not given: a default left out never reset a target that, say,
    answered contacts its source refused."""
    exported = _normalize_surface_payload(
        {
            "platform": "TELEGRAM",
            "config": {
                "send_policy": {"allow_send": False},
                "slack": {"app_name": None},
                "groups": {"answers_outsiders": True},
                "contacts": {"answer": "off", "looked_after_by": None},
            },
        }
    )
    assert exported["config"] == {
        "send_policy": {"allow_send": False},
        "groups": {"answers_outsiders": True},
        "contacts": {"answer": "off"},
    }


def test_no_surface_writes_a_mode():
    """`mode` and `event_mode` are gone from the API, which refuses them."""
    exported = _normalize_surface_payload(
        {"platform": "GMAIL", "mode": "EMAIL", "event_mode": "COMPOSIO_TRIGGER"}
    )
    assert "mode" not in exported and "event_mode" not in exported


def test_an_import_never_opens_a_surface_but_may_close_one():
    """Answering contacts and writing first are the importing pod's decision,
    as letting contacts start a function is; settings that close a surface
    still apply, so an upsert onto an existing one narrows it."""
    from lemma_pod_bundle import surface_without_outsider_access

    opened, notes = surface_without_outsider_access(
        {
            "name": "desk",
            "config": {
                "contacts": {"answer": "anyone"},
                "send_policy": {"allow_send": True},
                "groups": {"answers_outsiders": True},
                "identity": {"allowed_domains": ["x.io"]},
            },
        },
        "desk",
    )
    assert opened["config"] == {"identity": {"allowed_domains": ["x.io"]}}
    assert len(notes) == 2

    closed, notes = surface_without_outsider_access(
        {
            "config": {
                "contacts": {"answer": "off"},
                "send_policy": {"allow_send": False},
                "groups": {"answers_outsiders": False},
            }
        },
        "desk",
    )
    assert closed["config"] == {
        "contacts": {"answer": "off"},
        "send_policy": {"allow_send": False},
        "groups": {"answers_outsiders": False},
    }
    assert notes == []


def test_a_surface_featuring_an_app_not_yet_deployed_leaves_it_out():
    """The server refuses a surface whose Slack or Telegram app is not a
    deployed app of the pod; the import's own app may still be building."""
    from lemma_pod_bundle import surface_app_names, surface_without_unready_apps

    payload = {
        "config": {
            "slack": {"app_name": "dash"},
            "identity": {"allowed_domains": ["x.io"]},
        }
    }
    assert surface_app_names(payload) == {"dash"}

    kept, warnings = surface_without_unready_apps(payload, "desk", {"dash"})
    assert kept == payload and warnings == []

    left_out, warnings = surface_without_unready_apps(payload, "desk", set())
    assert left_out["config"] == {"identity": {"allowed_domains": ["x.io"]}}
    assert len(warnings) == 1 and "'dash'" in warnings[0]
