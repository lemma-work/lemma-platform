"""`lemma pods members|roles|join-requests`, `lemma orgs members|invitations`
and `lemma contacts`: what each command sends to the SDK.

The fake client goes in through the `use_client` fixture, so the command, its
selection of pod and org, and `run_with_client` all run for real.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from lemma_cli.cli_core.app import app

pytestmark = pytest.mark.unit

POD_ID = "11111111-1111-1111-1111-111111111111"
ORG_ID = "22222222-2222-2222-2222-222222222222"
MEMBER_ID = "33333333-3333-3333-3333-333333333333"
ORG_MEMBER_ID = "44444444-4444-4444-4444-444444444444"
REQUEST_ID = "55555555-5555-5555-5555-555555555555"
CONTACT_ID = "66666666-6666-6666-6666-666666666666"
INVITATION_ID = "77777777-7777-7777-7777-777777777777"


class Recorder:
    """Records every call; answers from ``returns`` (a value or a callable)."""

    def __init__(self, name: str, log: list, returns: dict[str, Any] | None = None):
        self._name = name
        self._log = log
        self._returns = returns or {}

    def __getattr__(self, verb: str):
        def call(*args: Any, **kwargs: Any) -> Any:
            self._log.append((f"{self._name}.{verb}", args, kwargs))
            answer = self._returns.get(verb, {"ok": verb})
            return answer(*args, **kwargs) if callable(answer) else answer

        return call


@pytest.fixture
def calls() -> list:
    return []


@pytest.fixture
def returns() -> dict[str, dict[str, Any]]:
    return {
        "members": {
            "lookup_by_email": {"pod_member_id": MEMBER_ID, "email": "dana@x.io"}
        },
        "roles": {
            "list": {
                "items": [
                    {
                        "name": "reviewer",
                        "description": "Reads",
                        "permission_ids": ["pod.read"],
                        "is_system": False,
                    }
                ]
            }
        },
        "join_requests": {
            "list": {"items": [{"id": REQUEST_ID, "user_email": "sam@x.io"}]}
        },
        "contacts": {
            "list": {
                "items": [
                    {
                        "id": CONTACT_ID,
                        "label": "+447700900123",
                        "display_name": "Dana Reyes",
                        "identities": [{"kind": "PHONE", "value": "+447700900123"}],
                    }
                ]
            }
        },
        "orgs": {
            "members": {
                "items": [{"id": ORG_MEMBER_ID, "user": {"email": "Dana@X.io"}}]
            },
            "invitations": {
                "items": [{"id": INVITATION_ID, "email": "sam@x.io"}],
            },
        },
    }


@pytest.fixture
def client(use_client, json_state, calls, returns) -> SimpleNamespace:
    pod = SimpleNamespace(
        **{
            name: Recorder(name, calls, returns.get(name))
            for name in ("members", "roles", "join_requests", "contacts")
        }
    )
    fake = SimpleNamespace(
        pod=lambda pod_id: (calls.append(("pod", (pod_id,), {})), pod)[1],
        pods=SimpleNamespace(
            get=lambda pod_id: {"id": pod_id, "organization_id": ORG_ID}
        ),
        orgs=Recorder("orgs", calls, returns["orgs"]),
    )
    json_state.config["_runtime"]["pod"] = POD_ID
    json_state.config["defaults"]["org_id"] = ORG_ID
    use_client(client=fake, state=json_state)
    return fake


def _sdk(calls: list) -> list:
    """The SDK calls made, without the `client.pod(...)` lookups."""
    return [c for c in calls if c[0] != "pod"]


def _ok(result) -> Any:  # type: ignore[no-untyped-def]
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout)


# -- pod members ---------------------------------------------------------------


def test_bare_members_still_lists(runner, client, calls) -> None:
    _ok(runner.invoke(app, ["--json", "pods", "members", "--limit", "5"]))
    assert _sdk(calls) == [("members.list", (), {"limit": 5, "page_token": None})]


def test_add_by_email_resolves_the_org_member(runner, client, calls) -> None:
    _ok(
        runner.invoke(
            app,
            ["--json", "pods", "members", "add", "dana@x.io", "--role", "pod_editor"],
        )
    )
    org_lookup, add = _sdk(calls)
    assert org_lookup[0] == "orgs.members" and org_lookup[1] == (ORG_ID,)
    assert add == ("members.add", (ORG_MEMBER_ID,), {"roles": ["POD_EDITOR"]})


def test_add_someone_outside_the_org_points_at_an_invitation(
    runner, client, calls
) -> None:
    result = runner.invoke(app, ["--json", "pods", "members", "add", "new@x.io"])
    assert result.exit_code == 1
    assert "lemma orgs invitations create new@x.io" in " ".join(result.output.split())
    assert not [c for c in calls if c[0] == "members.add"]


def test_update_replaces_roles_by_email(runner, client, calls) -> None:
    _ok(
        runner.invoke(
            app,
            [
                "--json",
                "pods",
                "members",
                "update",
                "dana@x.io",
                "--role",
                "POD_VIEWER",
                "--role",
                "reviewer",
            ],
        )
    )
    assert _sdk(calls) == [
        ("members.lookup_by_email", ("dana@x.io",), {}),
        ("members.update_roles", (MEMBER_ID,), {"roles": ["POD_VIEWER", "reviewer"]}),
    ]


def test_remove_needs_yes_when_not_interactive(runner, client, calls) -> None:
    result = runner.invoke(app, ["--json", "pods", "members", "remove", MEMBER_ID])
    assert result.exit_code == 1
    assert _sdk(calls) == []

    payload = _ok(
        runner.invoke(app, ["--json", "pods", "members", "remove", MEMBER_ID, "-y"])
    )
    assert payload == {"ok": True, "removed": MEMBER_ID}
    assert _sdk(calls) == [("members.remove", (MEMBER_ID,), {})]


def test_join_a_pod_yourself(runner, client, calls) -> None:
    _ok(runner.invoke(app, ["--json", "pods", "join", POD_ID]))
    assert _sdk(calls) == [("members.join", (), {})]


# -- pod roles -----------------------------------------------------------------


def test_role_update_keeps_what_was_not_passed(runner, client, calls) -> None:
    _ok(
        runner.invoke(
            app,
            [
                "--json",
                "pods",
                "roles",
                "update",
                "reviewer",
                "--permission",
                "folder.read",
            ],
        )
    )
    assert _sdk(calls)[-1] == (
        "roles.update",
        ("reviewer",),
        {"description": "Reads", "permission_ids": ["folder.read"]},
    )


def test_role_create_and_set_permissions(runner, client, calls) -> None:
    grants = [
        {
            "resource_type": "datastore_table",
            "resource_name": "tickets",
            "permission_ids": ["datastore.table.read"],
        }
    ]
    _ok(
        runner.invoke(
            app, ["--json", "pods", "roles", "create", "triage", "-p", "pod.read"]
        )
    )
    _ok(
        runner.invoke(
            app,
            [
                "--json",
                "pods",
                "roles",
                "set-permissions",
                "triage",
                "--data",
                json.dumps({"grants": grants}),
            ],
        )
    )
    assert _sdk(calls) == [
        (
            "roles.create",
            ("triage",),
            {"description": None, "permission_ids": ["pod.read"]},
        ),
        ("roles.replace_permissions", ("triage", grants), {}),
    ]


def test_role_delete_confirms(runner, client, calls) -> None:
    payload = _ok(
        runner.invoke(app, ["--json", "pods", "roles", "delete", "triage", "--yes"])
    )
    assert payload == {"ok": True, "deleted": "triage"}
    assert _sdk(calls) == [("roles.delete", ("triage",), {})]


# -- join requests -------------------------------------------------------------


def test_a_join_request_on_a_later_page_is_found_by_email(
    runner, client, calls, returns
) -> None:
    """The lookup read one page; an asker past the first 200 was "not found"."""
    later = "99999999-9999-9999-9999-999999999999"
    pages = {
        None: {
            "items": [{"id": REQUEST_ID, "user_email": "a@x.io"}],
            "next_page_token": "p2",
        },
        "p2": {"items": [{"id": later, "user_email": "late@x.io"}]},
    }
    returns["join_requests"]["list"] = lambda status, limit, page_token=None: pages[
        page_token
    ]

    _ok(runner.invoke(app, ["--json", "pods", "join-requests", "reject", "late@x.io"]))

    assert _sdk(calls)[-1] == ("join_requests.reject", (later,), {})


def test_join_requests_list_by_status(runner, client, calls) -> None:
    _ok(
        runner.invoke(
            app, ["--json", "pods", "join-requests", "list", "--status", "approved"]
        )
    )
    assert _sdk(calls) == [
        ("join_requests.list", (), {"status": "APPROVED", "limit": 100})
    ]


def test_approve_by_email_with_a_role(runner, client, calls) -> None:
    _ok(
        runner.invoke(
            app,
            [
                "--json",
                "pods",
                "join-requests",
                "approve",
                "sam@x.io",
                "--role",
                "pod_editor",
            ],
        )
    )
    assert _sdk(calls)[-1] == (
        "join_requests.approve",
        (REQUEST_ID,),
        {"pod_role": "POD_EDITOR", "org_role": None},
    )


def test_reject_by_id(runner, client, calls) -> None:
    _ok(runner.invoke(app, ["--json", "pods", "join-requests", "reject", REQUEST_ID]))
    assert _sdk(calls) == [("join_requests.reject", (REQUEST_ID,), {})]


def test_ask_to_join(runner, client, calls) -> None:
    _ok(runner.invoke(app, ["--json", "pods", "join-requests", "create"]))
    assert _sdk(calls) == [("join_requests.create", (), {})]


# -- organization members and invitations -------------------------------------


def test_org_members_update_role_by_email(runner, client, calls) -> None:
    _ok(
        runner.invoke(
            app,
            ["--json", "orgs", "members", "update", "dana@x.io", "--role", "editor"],
        )
    )
    assert _sdk(calls)[-1] == (
        "orgs.update_member_role",
        (ORG_ID, ORG_MEMBER_ID),
        {"role": "ORG_EDITOR"},
    )


def test_org_members_remove(runner, client, calls) -> None:
    _ok(
        runner.invoke(
            app, ["--json", "orgs", "members", "remove", ORG_MEMBER_ID, "--yes"]
        )
    )
    assert _sdk(calls) == [("orgs.remove_member", (ORG_ID, ORG_MEMBER_ID), {})]


def test_org_role_is_checked_before_any_call(runner, client, calls) -> None:
    result = runner.invoke(
        app, ["orgs", "members", "update", ORG_MEMBER_ID, "--role", "admin"]
    )
    assert result.exit_code == 2
    assert _sdk(calls) == []


def test_invite_into_the_org_and_a_pod(runner, client, calls) -> None:
    _ok(
        runner.invoke(
            app,
            [
                "--json",
                "orgs",
                "invitations",
                "create",
                "sam@x.io",
                "--pod",
                POD_ID,
                "--pod-role",
                "pod_user",
                "--note",
                "Support rota",
            ],
        )
    )
    assert _sdk(calls) == [
        (
            "orgs.invite",
            (ORG_ID,),
            {
                "email": "sam@x.io",
                "role": "ORG_MEMBER",
                "pod_id": POD_ID,
                "pod_role": "POD_USER",
                "note": "Support rota",
            },
        )
    ]


def test_revoke_a_pending_invitation_by_email(runner, client, calls) -> None:
    _ok(
        runner.invoke(
            app, ["--json", "orgs", "invitations", "revoke", "sam@x.io", "--yes"]
        )
    )
    lookup, revoke = _sdk(calls)
    assert lookup[0] == "orgs.invitations" and lookup[2]["status"] == "PENDING"
    assert revoke == ("orgs.revoke_invitation", (INVITATION_ID,), {})


def test_accept_and_list_mine(runner, client, calls) -> None:
    _ok(runner.invoke(app, ["--json", "orgs", "invitations", "mine"]))
    _ok(runner.invoke(app, ["--json", "orgs", "invitations", "accept", INVITATION_ID]))
    assert _sdk(calls) == [
        ("orgs.my_invitations", (), {"status": None, "limit": 100}),
        ("orgs.accept_invitation", (INVITATION_ID,), {}),
    ]


# -- contacts ------------------------------------------------------------------


def test_contacts_list_searches(runner, client, calls) -> None:
    _ok(runner.invoke(app, ["--json", "contacts", "list", "--search", "dana"]))
    assert _sdk(calls) == [
        ("contacts.list", (), {"limit": 50, "cursor": None, "q": "dana"})
    ]


def test_contact_rename_by_number(runner, client, calls) -> None:
    _ok(runner.invoke(app, ["--json", "contact", "rename", "+447700900123", "Dana R."]))
    assert _sdk(calls)[-1] == ("contacts.rename", (CONTACT_ID, "Dana R."), {})


def test_contact_block_by_name(runner, client, calls) -> None:
    _ok(runner.invoke(app, ["--json", "contacts", "block", "dana reyes"]))
    assert _sdk(calls)[-1] == ("contacts.set_blocked", (CONTACT_ID, True), {})


def test_unknown_contact_fails_without_a_write(runner, client, calls) -> None:
    result = runner.invoke(app, ["--json", "contacts", "delete", "nobody", "--yes"])
    assert result.exit_code == 1
    assert not [c for c in calls if c[0] == "contacts.delete"]


def test_contact_delete(runner, client, calls) -> None:
    payload = _ok(
        runner.invoke(app, ["--json", "contacts", "delete", CONTACT_ID, "--yes"])
    )
    assert payload == {"ok": True, "deleted": CONTACT_ID}
    assert _sdk(calls) == [("contacts.delete", (CONTACT_ID,), {})]


def test_a_name_matched_on_a_later_page_is_ambiguous(
    runner, client, calls, returns
) -> None:
    """The search matches substrings, so a second exact "Dana" can be on page
    two; resolving from page one alone deleted the first."""
    other = "88888888-8888-8888-8888-888888888888"
    pages = {
        None: {
            "items": [{"id": CONTACT_ID, "display_name": "Dana"}],
            "next_cursor": "p2",
        },
        "p2": {"items": [{"id": other, "display_name": "Dana"}]},
    }
    returns["contacts"]["list"] = lambda q, limit, cursor=None: pages[cursor]

    result = runner.invoke(app, ["--json", "contacts", "delete", "Dana", "--yes"])

    assert result.exit_code == 1
    assert "names 2 contacts" in result.stderr
    assert not [c for c in calls if c[0] == "contacts.delete"]


def test_a_search_too_wide_to_read_asks_for_the_id(
    runner, client, calls, returns
) -> None:
    returns["contacts"]["list"] = lambda q, limit, cursor=None: {
        "items": [{"id": CONTACT_ID, "display_name": "Dana"}],
        "next_cursor": "more",
    }

    result = runner.invoke(app, ["--json", "contacts", "delete", "Dana", "--yes"])

    assert result.exit_code == 1
    assert "Pass the id" in result.stderr
    assert not [c for c in calls if c[0] == "contacts.delete"]


def test_contact_export_gathers_every_page(
    runner, client, calls, returns, tmp_path
) -> None:
    pages = {
        None: {
            "contact": {"id": CONTACT_ID},
            "conversations": [{"id": "c1"}],
            "next_cursor": "p2",
        },
        "p2": {
            "contact": {"id": CONTACT_ID},
            "conversations": [],
            "rows": [{"table": "orders"}],
        },
    }
    returns["contacts"]["export"] = lambda _id, cursor=None: pages[cursor]
    out = tmp_path / "dana.json"

    _ok(
        runner.invoke(
            app, ["--json", "contacts", "export", CONTACT_ID, "--out", str(out)]
        )
    )

    assert [c[2] for c in _sdk(calls)] == [{"cursor": None}, {"cursor": "p2"}]
    # One person's messages and records: readable by the exporter only.
    assert out.stat().st_mode & 0o777 == 0o600
    assert json.loads(out.read_text()) == {
        "contact": {"id": CONTACT_ID},
        "conversations": [{"id": "c1"}],
        "rows": [{"table": "orders"}],
    }
