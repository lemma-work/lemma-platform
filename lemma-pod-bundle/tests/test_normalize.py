from __future__ import annotations

from pathlib import Path

import pytest

from lemma_pod_bundle.layout import FORMAT_VERSION
from lemma_pod_bundle.normalize import (
    _attach_permissions_payload,
    _declared_reserved_columns,
    _normalize_agent_payload,
    _normalize_app_payload,
    _normalize_function_payload,
    _normalize_pod_payload,
    _normalize_schedule_payload,
    _normalize_surface_payload,
    _normalize_table_payload,
    _normalize_workflow_payload,
    _sanitize_table_payload_for_import,
    _split_resource_permissions_payload,
    _surface_platform_from_payload,
    _validate_function_payload,
)

#: What every exported surface writes even at its defaults, so importing onto
#: an existing surface resets what the bundle's source left at the default.
DEFAULT_POLICIES = {
    "send_policy": {"allow_send": False},
    "groups": {"answers_outsiders": True},
    "contacts": {"answer": "off"},
}


def test_normalize_pod_payload():
    pod = {"id": "p1", "name": "demo", "description": "d", "icon_url": None, "extra": 1}
    assert _normalize_pod_payload(pod) == {
        "format_version": FORMAT_VERSION,
        "name": "demo",
        "description": "d",
        "icon_url": None,
    }


def test_normalize_pod_payload_carries_what_the_pod_owns():
    pod = {
        "name": "demo",
        "config": {
            "join_policy": "INVITE_ONLY",
            "outcome": {
                "sentence": "The launch ships by March 3.",
                "kind": "date",
                "target": 22.0,
                "unit": "steps",
                "due": "2027-03-03",
                "measure": "SELECT count(*) FROM steps WHERE done",
                "since": "2026-11-01",
                "row_security_checked": [],
            },
        },
    }
    assert _normalize_pod_payload(pod)["outcome"] == {
        "sentence": "The launch ships by March 3.",
        "kind": "date",
        "target": 22.0,
        "unit": "steps",
        "due": "2027-03-03",
        "measure": "SELECT count(*) FROM steps WHERE done",
    }


def test_normalize_pod_payload_writes_no_outcome_for_a_pod_that_owns_nothing():
    for config in (None, {}, {"outcome": None}):
        assert "outcome" not in _normalize_pod_payload({"name": "x", "config": config})


def test_normalize_table_payload_defaults_and_drops_none():
    table = {"name": "items", "columns": None, "config": None, "visibility": None}
    payload = _normalize_table_payload(table)
    assert payload == {
        "name": "items",
        "columns": [],
        "enable_rls": True,
        "primary_key_column": "id",
    }


def test_normalize_table_payload_keeps_contact_ownership():
    table = {
        "name": "visitors",
        "columns": [{"name": "contact_id", "type": "UUID"}],
        "enable_rls": False,
        "contact_owned": True,
        "contact_columns": ["title"],
    }
    payload = _normalize_table_payload(table)
    assert payload["contact_owned"] is True
    assert payload["contact_columns"] == ["title"]


def test_normalize_table_payload_writes_nothing_for_an_ordinary_table():
    payload = _normalize_table_payload(
        {"name": "items", "contact_owned": False, "contact_columns": []}
    )
    assert "contact_owned" not in payload
    assert "contact_columns" not in payload


def test_sanitize_table_payload_strips_system_columns():
    payload = {
        "name": "items",
        "columns": [
            {"name": "id", "type": "uuid"},
            {"name": "created_at", "type": "timestamp"},
            {"name": "flagged", "type": "text", "system": True},
        ],
    }
    sanitized = _sanitize_table_payload_for_import(payload)
    assert [c["name"] for c in sanitized["columns"]] == ["id"]
    # original payload untouched
    assert len(payload["columns"]) == 3


def test_declared_reserved_columns_respects_rls_and_system_flag():
    payload = {
        "enable_rls": False,
        "columns": [
            {"name": "created_at"},
            {"name": "user_id"},
            {"name": "updated_at", "system": True},
        ],
    }
    # user_id only reserved under RLS; system-emitted columns excluded.
    assert _declared_reserved_columns(payload) == ["created_at"]
    payload["enable_rls"] = True
    assert _declared_reserved_columns(payload) == ["created_at", "user_id"]


def test_normalize_function_payload_strips_server_fields():
    function = {
        "id": "f1",
        "pod_id": "p1",
        "name": "hello",
        "code": "print('hi')",
        "status": "READY",
        "input_schema": {},
        "allowed_actions": ["run"],
    }
    assert _normalize_function_payload(function) == {
        "name": "hello",
        "code": "print('hi')",
    }


def test_a_function_kept_from_the_assistant_says_so_and_no_other_does():
    kept = {"name": "claim", "code": "...", "assistant_invoke": False}
    offered = {"name": "lookup", "code": "...", "assistant_invoke": True}

    assert _normalize_function_payload(kept)["assistant_invoke"] is False
    assert "assistant_invoke" not in _normalize_function_payload(offered)


def test_normalize_agent_payload_makes_schemas_explicit():
    agent = {
        "id": "a1",
        "name": "helper",
        "instruction": "hi",
        "output_schema": {"x": 1},
    }
    payload = _normalize_agent_payload(agent)
    assert payload["output_schema"] == {"x": 1}
    assert payload["input_schema"] is None
    assert "id" not in payload


def test_normalize_workflow_payload_defaults_graph():
    workflow = {"id": "w1", "name": "flow", "is_active": True}
    payload = _normalize_workflow_payload(workflow)
    assert payload == {"name": "flow", "nodes": [], "edges": []}


def test_normalize_schedule_payload_strips_runtime_fields():
    schedule = {
        "id": "s1",
        "name": "daily",
        "schedule_type": "CRON",
        "config": {"cron": "0 9 * * *"},
        "last_run_at": "2026-01-01",
        "next_run_at": "2026-01-02",
        "agent_id": "a1",
        "agent_name": "helper",
    }
    payload = _normalize_schedule_payload(schedule)
    assert payload == {
        "name": "daily",
        "schedule_type": "CRON",
        "config": {"cron": "0 9 * * *"},
        "agent_name": "helper",
    }


def test_normalize_surface_payload_channels_identity_telegram_and_status():
    surface = {
        "platform": "slack",
        "status": "INACTIVE",
        "agent_name": "helper",
        "account_id": "acct-1",
        "config": {
            "channels": [
                {"channel_id": "C1", "channel_name": "general", "enabled": True},
                {"channel_id": "C2", "enabled": False},
                "junk",
            ],
            "identity": {"allowed_domains": ["example.com"], "other": 1},
            "telegram": {"app_name": "support-desk", "other": 1},
        },
    }
    payload = _normalize_surface_payload(surface)
    assert payload["name"] == "slack"
    assert payload["platform"] == "SLACK"
    assert payload["default_agent_name"] == "helper"
    assert payload["is_enabled"] is False
    assert payload["config"] == DEFAULT_POLICIES | {
        "channels": [{"channel_id": "C1", "channel_name": "general"}],
        "identity": {"allowed_domains": ["example.com"]},
        "telegram": {"app_name": "support-desk"},
    }


def test_normalize_surface_payload_carries_the_whatsapp_reengage_template():
    payload = _normalize_surface_payload(
        {
            "platform": "whatsapp",
            "config": {
                "whatsapp": {
                    "reengage_template": "lemma_reengage",
                    "language": "pt_BR",
                    "other": 1,
                }
            },
        }
    )
    assert payload["config"] == DEFAULT_POLICIES | {
        "whatsapp": {"reengage_template": "lemma_reengage", "language": "pt_BR"}
    }


def test_normalize_surface_payload_leaves_out_an_unset_whatsapp_template():
    """A surface with no template exports no whatsapp block, not the default
    language on its own."""
    payload = _normalize_surface_payload(
        {
            "platform": "whatsapp",
            "config": {"whatsapp": {"reengage_template": None, "language": "en_US"}},
        }
    )
    assert payload["config"] == DEFAULT_POLICIES


def test_a_surface_carries_its_pod_connector_and_never_an_account():
    payload = _normalize_surface_payload(
        {
            "platform": "slack",
            "pod_connector": "slack-shared",
            "account_id": "acct-1",
        }
    )
    assert payload["pod_connector"] == "slack-shared"
    assert "account_id" not in payload


def test_a_system_surface_names_no_connector():
    payload = _normalize_surface_payload({"platform": "telegram"})
    assert "pod_connector" not in payload


def test_surface_platform_from_payload_falls_back_to_resource_name():
    assert _surface_platform_from_payload({"platform": "slack"}, "x") == "SLACK"
    assert _surface_platform_from_payload({}, "teams") == "TEAMS"


def test_normalize_app_payload_strips_server_fields():
    app = {
        "id": "a1",
        "name": "dash",
        "public_slug": "dash",
        "status": "LIVE",
        "current_release_id": "r1",
        "source_archive_path": "/x",
    }
    assert _normalize_app_payload(app) == {"name": "dash", "public_slug": "dash"}


def test_split_and_attach_permissions_payload():
    payload = {
        "name": "helper",
        "permissions": {
            "grants": [{"resource_type": "function", "resource_name": "f1"}]
        },
    }
    resource, permissions = _split_resource_permissions_payload(payload)
    assert "permissions" not in resource
    assert permissions == {
        "grants": [{"resource_type": "function", "resource_name": "f1"}]
    }

    reattached = _attach_permissions_payload(resource, permissions)
    assert reattached["permissions"] == permissions

    with pytest.raises(ValueError):
        _split_resource_permissions_payload({"permissions": "nope"})
    with pytest.raises(ValueError):
        _split_resource_permissions_payload(
            {"permissions": {"grants": [{"resource_type": "x"}]}}
        )


def test_validate_function_payload_happy_path(tmp_path: Path):
    code = (
        "#input_type_name: In\n"
        "#output_type_name: Out\n"
        "#function_name: hello\n"
        "def run():\n    return 1\n"
    )
    issues = _validate_function_payload(tmp_path, "hello", {"code": code})
    assert issues == []


def test_validate_function_payload_reports_problems(tmp_path: Path):
    # missing code
    issues = _validate_function_payload(tmp_path, "hello", {"code": "  "})
    assert [i.message for i in issues] == ["Function code is required."]

    # syntax error short-circuits
    issues = _validate_function_payload(tmp_path, "hello", {"code": "def broken(:"})
    assert len(issues) == 1
    assert "Python syntax error" in issues[0].message

    # missing headers + name mismatch
    code = "#function_name: other\ndef run():\n    return 1\n"
    issues = _validate_function_payload(tmp_path, "hello", {"code": code})
    messages = [i.message for i in issues]
    assert "Missing required header #input_type_name." in messages
    assert "Missing required header #output_type_name." in messages
    assert "Invalid #function_name header: expected 'hello'." in messages

    # config_schema requires config_type_name
    code = (
        "#input_type_name: In\n#output_type_name: Out\n#function_name: hello\n"
        "def run():\n    return 1\n"
    )
    issues = _validate_function_payload(
        tmp_path, "hello", {"code": code, "config_schema": {"type": "object"}}
    )
    assert [i.message for i in issues] == ["Missing required header #config_type_name."]


def test_normalize_schedule_payload_drops_the_source_orgs_provider_trigger():
    """A `provider_trigger_id` names a subscription the exporting organization
    owns. Webhook matching applies no tenant filter, so a bundle that carried it
    into another org produced a schedule answering to the first org's events."""
    schedule = {
        "name": "on_ticket",
        "schedule_type": "WEBHOOK",
        "connector_trigger_id": "jira_new_issue",
        "config": {"source": "composio", "provider_trigger_id": "ti_abc123"},
    }

    payload = _normalize_schedule_payload(schedule)

    assert payload["config"] == {"source": "composio"}
    # The rest of the config is untouched.
    assert payload["connector_trigger_id"] == "jira_new_issue"


def test_normalize_schedule_payload_drops_the_source_orgs_installation():
    """For a GitHub App, `installation_id` *is* the tenant filter.

    Webhook matching is containment against `{source, installation_id, event}`,
    so a bundle that carried it gave the importer schedules wired to the
    publisher's installation -- answering to the publisher's repositories, in
    the importer's pod. Observed on a real round trip, where the bundle asked
    for the account as a variable and baked the installation in beside it.

    It needs no carrying: the importing pod's account provisions the trigger and
    the installation is re-derived from that account.
    """
    schedule = {
        "name": "on_pull_request",
        "schedule_type": "WEBHOOK",
        "connector_trigger_id": "github:http:pull_request",
        "account_id": "${on_pull_request_account}",
        "config": {
            "source": "github",
            "installation_id": "158040062",
            "event": "pull_request",
            "actions": ["opened"],
        },
    }

    payload = _normalize_schedule_payload(schedule)

    assert payload["config"] == {
        "source": "github",
        "event": "pull_request",
        "actions": ["opened"],
    }
    # What the author chose survives; only the tenant does not.
    assert payload["connector_trigger_id"] == "github:http:pull_request"
    assert payload["account_id"] == "${on_pull_request_account}"


def test_normalize_schedule_payload_drops_both_tenant_keys_at_once():
    """A schedule can carry both, and one surviving is as bad as both."""
    schedule = {
        "name": "on_issue",
        "schedule_type": "WEBHOOK",
        "config": {
            "source": "github",
            "installation_id": "158040062",
            "provider_trigger_id": "ti_abc123",
            "event": "issues",
        },
    }

    payload = _normalize_schedule_payload(schedule)

    assert payload["config"] == {"source": "github", "event": "issues"}


def test_normalize_schedule_payload_leaves_a_clean_config_alone():
    schedule = {
        "name": "nightly",
        "schedule_type": "TIME",
        "config": {"cron": "0 9 * * *"},
    }

    assert _normalize_schedule_payload(schedule)["config"] == {"cron": "0 9 * * *"}


def test_a_time_schedule_is_exported_without_the_filter_it_never_asked():
    from lemma_pod_bundle.normalize import _normalize_schedule_payload

    exported = _normalize_schedule_payload(
        {
            "name": "nightly",
            "schedule_type": "TIME",
            "config": {"cron": "0 2 * * *"},
            "filter_instruction": "only weekdays",
            "filter_output_schema": {"type": "object"},
        }
    )

    assert "filter_instruction" not in exported
    assert "filter_output_schema" not in exported


def test_a_webhook_schedule_keeps_its_filter():
    from lemma_pod_bundle.normalize import _normalize_schedule_payload

    exported = _normalize_schedule_payload(
        {"name": "inbox", "schedule_type": "WEBHOOK", "filter_instruction": "VIPs"}
    )

    assert exported["filter_instruction"] == "VIPs"


def test_import_drops_a_time_schedule_filter_and_says_so():
    from lemma_pod_bundle.apply_fields import without_time_schedule_filter

    payload, dropped = without_time_schedule_filter(
        {"schedule_type": "time", "filter_instruction": "x", "config": {}}
    )
    assert dropped is True
    assert "filter_instruction" not in payload

    unchanged, dropped = without_time_schedule_filter(
        {"schedule_type": "TIME", "filter_instruction": "", "config": {}}
    )
    assert dropped is False, "an empty filter is nothing to warn about"
    assert "filter_instruction" not in unchanged


def test_a_one_time_schedule_is_past_only_when_its_moment_has_gone() -> None:
    from datetime import datetime, timezone

    from lemma_pod_bundle.apply_fields import is_past_one_time_schedule

    now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)

    def once(at: str, **extra: str) -> dict:
        return {"schedule_type": "TIME", "config": {"scheduled_at": at, **extra}}

    assert is_past_one_time_schedule(once("2026-06-01T11:00:00Z"), now=now)
    assert not is_past_one_time_schedule(once("2026-06-01T13:00:00Z"), now=now)
    # A bare time is read in the schedule's zone: 13:00 in Kolkata is 07:30 UTC.
    assert is_past_one_time_schedule(
        once("2026-06-01T13:00:00", timezone="Asia/Kolkata"), now=now
    )
    cron = {"schedule_type": "TIME", "config": {"cron": "0 * * * *"}}
    assert not is_past_one_time_schedule(cron, now=now)
    trigger = {"schedule_type": "DATASTORE", "config": {"scheduled_at": "2020-01-01"}}
    assert not is_past_one_time_schedule(trigger, now=now)


def test_normalize_agent_payload_makes_a_source_pod_machine_portable():
    from lemma_pod_bundle.normalize import portable_machine_ref

    agent = {"name": "builder-bot", "machine": "pod:p-1/builder"}
    assert _normalize_agent_payload(agent, pod_id="p-1")["machine"] == "pod:builder"
    assert portable_machine_ref("pod:p-1:builder", "p-1") == "pod:builder"
    # Another pod's machine, or a person's own, is left as written.
    assert portable_machine_ref("pod:p-2/builder", "p-1") == "pod:p-2/builder"
    assert portable_machine_ref("mine:mac", "p-1") == "mine:mac"
    # No machine is explicit, so a re-import clears one the target had.
    assert _normalize_agent_payload({"name": "a"})["machine"] is None


def test_normalize_machine_payload_keeps_the_definition_only():
    from lemma_pod_bundle.normalize import _normalize_machine_payload

    assert _normalize_machine_payload(
        {
            "id": "m-1",
            "name": "builder",
            "display_name": "builder",
            "template": "workspace",
            "size": "2x4",
            "visibility": "pod",
            "run_slots": 1,
            "status": "running",
            "home": "/home/user",
        }
    ) == {
        "name": "builder",
        "template": "workspace",
        "size": "2x4",
        "run_slots": 1,
    }


def test_validate_machine_payload(tmp_path: Path):
    from lemma_pod_bundle.normalize import _validate_machine_payload

    good = {"name": "builder", "template": "workspace"}
    assert _validate_machine_payload(tmp_path, "builder", good) == []

    messages = [
        issue.message
        for issue in _validate_machine_payload(
            tmp_path,
            "builder",
            {"name": "builder", "size": "big", "run_slots": 0, "status": "x"},
        )
    ]
    assert len(messages) == 4
    assert any("status" in message for message in messages)
    assert any("template" in message for message in messages)
    assert any("2x4" in message for message in messages)
    assert any("run_slots" in message for message in messages)
