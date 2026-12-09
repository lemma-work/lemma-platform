"""`lemma pods members|roles|join-requests` and `lemma pods join`.

Who is in a pod, the roles they hold, and the people asking to join. Adding,
re-roling and removing people take ``pod.member.manage``, and nobody hands out
or takes away more than they hold themselves -- an editor manages people up to
editor. The server enforces both; a refusal comes back as its own message.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import UUID

import typer

from ..confirm import confirm_destructive
from ..context import pod_org_id, walk_lookup_pages
from ..io import emit, list_items, to_plain
from ..payload import read_json
from ..sdk import pod_client
from ..state import fail, run_with_client, state_from_ctx

_POD_HELP = "Pod id or name (defaults to the selected pod)."
_ROLE_HELP = (
    "Role to hold: POD_ADMIN, POD_EDITOR, POD_USER, POD_VIEWER, or a custom "
    "role's name (`lemma pods roles list`). Repeat for several."
)


def _is_uuid(value: str) -> bool:
    try:
        UUID(str(value))
    except ValueError:
        return False
    return True


def _roles(values: list[str] | None) -> list[str]:
    roles = [v.strip() for v in values or [] if v.strip()]
    return [r.upper() if r.upper().startswith("POD_") else r for r in roles]


def _ok(state, **fields: Any) -> None:  # type: ignore[no-untyped-def]
    emit(state, {"ok": True, **fields})


# -- members -----------------------------------------------------------------

members_app = typer.Typer(
    help="Pod members: who is in a pod, and the roles each holds.",
    invoke_without_command=True,
    no_args_is_help=False,
)

_MEMBERS_EXAMPLE = """\
  lemma pods members --pod Support
  lemma pods members add dana@example.com --role POD_EDITOR --pod Support
  lemma pods members update dana@example.com --role POD_VIEWER
  lemma pods members remove dana@example.com --yes"""


@members_app.callback(epilog=f"Examples:\n\n{_MEMBERS_EXAMPLE}")
def members_root(
    ctx: typer.Context,
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
    limit: int = typer.Option(100, "--limit"),
) -> None:
    """Pod members: who is in a pod, and the roles each holds.

    With no subcommand, lists them (as `lemma pods members list`).
    """
    if ctx.invoked_subcommand is not None:
        return
    list_members(ctx, pod=pod, limit=limit, page_token=None)


@members_app.command("list")
def list_members(
    ctx: typer.Context,
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
    limit: int = typer.Option(100, "--limit"),
    page_token: str | None = typer.Option(
        None, "--page-token", help="The previous page's next_page_token."
    ),
) -> None:
    """List a pod's members and their roles."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: pod_client(client, s, pod).members.list(
            limit=limit, page_token=page_token
        ),
    )
    if result is not None:
        emit(state, result)


def _member_id(members, selector: str) -> str:  # type: ignore[no-untyped-def]
    """A pod-member id from an id or the email the member signs in with."""
    if _is_uuid(selector):
        return selector
    if "@" not in selector:
        fail(
            f"'{selector}' is neither a pod-member id nor an email. "
            "`lemma pods members list` shows both."
        )
    found = to_plain(members.lookup_by_email(selector))
    return str(found.get("pod_member_id"))


@members_app.command("get")
def get_member(
    ctx: typer.Context,
    member: str = typer.Argument(..., help="Pod-member id or email."),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """Show one member."""
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        members = pod_client(client, s, pod).members
        if _is_uuid(member):
            return members.get(member)
        return members.lookup_by_email(member)

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


def _org_member_id(client, state, pod: str | None, person: str) -> str:  # type: ignore[no-untyped-def]
    """The organization-member id for ``person``: an id as given, or the
    member of the pod's organization who signs in with that email."""
    if _is_uuid(person):
        return person
    org_id = pod_org_id(client, state, pod)
    if not org_id:
        fail("Cannot tell which organization the pod is in; pass the member id.")
    members, truncated = walk_lookup_pages(
        lambda token: client.orgs.members(org_id, limit=200, page_token=token)
    )
    needle = person.casefold()
    for item in members:
        email = str((item.get("user") or {}).get("email") or "")
        if email.casefold() == needle:
            return str(item.get("id"))
    searched = (
        f" Only the first {len(members)} were searched — pass the member id."
        if truncated
        else ""
    )
    fail(
        f"{person} is not a member of the pod's organization.{searched} Invite "
        f"them with `lemma orgs invitations create {person} --pod <pod> "
        "--pod-role <role>`; they join the pod when they accept."
    )
    raise AssertionError("unreachable")  # fail() is NoReturn; for ruff RET503


@members_app.command(
    "add",
    epilog=(
        "Examples:\n\n  lemma pods members add dana@example.com --role POD_EDITOR\n"
        "  lemma pods members add 6f1c…-org-member-id --role reviewer --pod Support"
    ),
)
def add_member(
    ctx: typer.Context,
    person: str = typer.Argument(
        ...,
        help="Email of someone in the pod's organization, or their "
        "organization-member id (`lemma orgs members list`).",
    ),
    role: list[str] = typer.Option(["POD_USER"], "--role", "-r", help=_ROLE_HELP),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """Add someone from the organization to the pod.

    Someone not yet in the organization is invited instead:
    `lemma orgs invitations create EMAIL --pod POD --pod-role ROLE`.
    """
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        org_member = _org_member_id(client, s, pod, person)
        return pod_client(client, s, pod).members.add(org_member, roles=_roles(role))

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@members_app.command(
    "update",
    epilog="Examples:\n\n  lemma pods members update dana@example.com --role POD_ADMIN",
)
def update_member(
    ctx: typer.Context,
    member: str = typer.Argument(..., help="Pod-member id or email."),
    role: list[str] = typer.Option(..., "--role", "-r", help=_ROLE_HELP),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """Replace a member's roles with the ones given."""
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        members = pod_client(client, s, pod).members
        return members.update_roles(_member_id(members, member), roles=_roles(role))

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@members_app.command("remove")
def remove_member(
    ctx: typer.Context,
    member: str = typer.Argument(..., help="Pod-member id or email."),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
    yes: bool = typer.Option(False, "--yes", "-y"),
) -> None:
    """Remove a member from the pod. They stay in the organization."""
    state = state_from_ctx(ctx)
    confirm_destructive(f"Remove {member} from the pod?", yes)

    def run(client, s):  # type: ignore[no-untyped-def]
        members = pod_client(client, s, pod).members
        member_id = _member_id(members, member)
        members.remove(member_id)
        return member_id

    removed = run_with_client(ctx, run)
    if removed is not None:
        _ok(state, removed=removed)


def join_pod(
    ctx: typer.Context,
    pod: str | None = typer.Argument(None, help=_POD_HELP),
) -> None:
    """Join a pod yourself, where it lets organization members in.

    A pod that wants to be asked answers with a refusal; ask with
    `lemma pods join-requests create --pod POD` instead.
    """
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx, lambda client, s: pod_client(client, s, pod).members.join()
    )
    if result is not None:
        emit(state, result)


# -- roles -------------------------------------------------------------------

roles_app = typer.Typer(
    help="Pod roles: the four system roles and any custom ones.",
    no_args_is_help=True,
)

_ROLES_EXAMPLE = """\
  lemma pods roles list --pod Support
  lemma pods roles create reviewer --description "Reads and comments" \\
    --permission pod.read
  lemma pods roles set-permissions reviewer --data \\
    '{"grants": [{"resource_type": "datastore_table", "resource_name": "tickets", \\
"permission_ids": ["datastore.table.read"]}]}'"""


@roles_app.callback(epilog=f"Examples:\n\n{_ROLES_EXAMPLE}")
def roles_root() -> None:
    """Pod roles: the four system roles and any custom ones."""


@roles_app.command("list")
def list_roles(
    ctx: typer.Context,
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """List the pod's roles, system and custom."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx, lambda client, s: pod_client(client, s, pod).roles.list()
    )
    if result is not None:
        emit(state, result)


@roles_app.command("create")
def create_role(
    ctx: typer.Context,
    name: str = typer.Argument(...),
    description: str | None = typer.Option(None, "--description"),
    permission: list[str] | None = typer.Option(
        None, "--permission", "-p", help="Permission id to hold. Repeat for several."
    ),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """Create a custom role. Takes a pod admin."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: pod_client(client, s, pod).roles.create(
            name, description=description, permission_ids=permission or []
        ),
    )
    if result is not None:
        emit(state, result)


@roles_app.command("update")
def update_role(
    ctx: typer.Context,
    name: str = typer.Argument(...),
    description: str | None = typer.Option(None, "--description"),
    permission: list[str] | None = typer.Option(
        None,
        "--permission",
        "-p",
        help="Permission id to hold; the ones given replace the role's. "
        "Repeat for several.",
    ),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """Change a custom role's description or permission ids.

    What is not passed is kept: the role is read first, because the API
    replaces both together.
    """
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        roles = pod_client(client, s, pod).roles
        current = next(
            (r for r in list_items(roles.list()) if r.get("name") == name), None
        )
        if current is None:
            fail(f"No role named '{name}' in this pod. `lemma pods roles list`.")
        return roles.update(
            name,
            description=(
                description if description is not None else current.get("description")
            ),
            permission_ids=(
                list(permission)
                if permission is not None
                else list(current.get("permission_ids") or [])
            ),
        )

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@roles_app.command("delete")
def delete_role(
    ctx: typer.Context,
    name: str = typer.Argument(...),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
    yes: bool = typer.Option(False, "--yes", "-y"),
) -> None:
    """Delete a custom role. System roles cannot be deleted."""
    state = state_from_ctx(ctx)
    confirm_destructive(f"Delete role {name}?", yes)

    def run(client, s):  # type: ignore[no-untyped-def]
        pod_client(client, s, pod).roles.delete(name)
        return name

    if run_with_client(ctx, run) is not None:
        _ok(state, deleted=name)


@roles_app.command("permissions")
def role_permissions(
    ctx: typer.Context,
    name: str = typer.Argument(...),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """Show what a role may do to each of the pod's resources."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx, lambda client, s: pod_client(client, s, pod).roles.permissions(name)
    )
    if result is not None:
        emit(state, result)


@roles_app.command("set-permissions")
def set_role_permissions(
    ctx: typer.Context,
    name: str = typer.Argument(...),
    json_payload: str | None = typer.Option(
        None,
        "--data",
        "-d",
        help='{"grants": [{"resource_type", "resource_name", "permission_ids"}]} '
        "(`-` reads stdin).",
    ),
    file: Path | None = typer.Option(
        None, "--file", "-f", exists=True, dir_okay=False, readable=True
    ),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """Replace a role's per-resource permissions; grants left out are removed."""
    state = state_from_ctx(ctx)
    payload = read_json(json_payload, file, required=True)
    grants = payload.get("grants")
    if not isinstance(grants, list):
        raise typer.BadParameter('The payload is {"grants": [...]}.')
    result = run_with_client(
        ctx,
        lambda client, s: pod_client(client, s, pod).roles.replace_permissions(
            name, grants
        ),
    )
    if result is not None:
        emit(state, result)


# -- join requests -----------------------------------------------------------

join_requests_app = typer.Typer(
    help="Requests to join a pod: ask, or answer those who asked.",
    no_args_is_help=True,
)

_JOIN_EXAMPLE = """\
  lemma pods join-requests list --pod Support
  lemma pods join-requests approve sam@example.com --role POD_EDITOR
  lemma pods join-requests reject 2b0f…-request-id
  lemma pods join-requests create --pod Support"""

_STATUSES = ("PENDING", "APPROVED", "REJECTED", "WITHDRAWN")


@join_requests_app.callback(epilog=f"Examples:\n\n{_JOIN_EXAMPLE}")
def join_requests_root() -> None:
    """Requests to join a pod: ask, or answer those who asked."""


@join_requests_app.command("list")
def list_join_requests(
    ctx: typer.Context,
    status: str = typer.Option(
        "PENDING", "--status", help="PENDING, APPROVED, REJECTED or WITHDRAWN."
    ),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
    limit: int = typer.Option(100, "--limit"),
) -> None:
    """List requests to join the pod (pending ones by default)."""
    state = state_from_ctx(ctx)
    wanted = status.strip().upper()
    if wanted not in _STATUSES:
        raise typer.BadParameter(f"--status is one of {', '.join(_STATUSES)}.")
    result = run_with_client(
        ctx,
        lambda client, s: pod_client(client, s, pod).join_requests.list(
            status=wanted, limit=limit
        ),
    )
    if result is not None:
        emit(state, result)


def _request_id(requests, selector: str) -> str:  # type: ignore[no-untyped-def]
    """A join-request id from an id or the asker's email (pending ones)."""
    if _is_uuid(selector):
        return selector
    needle = selector.casefold()
    pending, truncated = walk_lookup_pages(
        lambda token: requests.list(status="PENDING", limit=200, page_token=token)
    )
    for item in pending:
        if str(item.get("user_email") or "").casefold() == needle:
            return str(item.get("id"))
    searched = (
        f" Only the first {len(pending)} were searched — pass the request id."
        if truncated
        else ""
    )
    fail(
        f"No pending request from '{selector}'. `lemma pods join-requests list` "
        f"shows who is asking.{searched}"
    )
    raise AssertionError("unreachable")  # fail() is NoReturn; for ruff RET503


@join_requests_app.command("approve")
def approve_join_request(
    ctx: typer.Context,
    request: str = typer.Argument(..., help="Join-request id, or the asker's email."),
    role: str | None = typer.Option(
        None,
        "--role",
        help="POD_ADMIN, POD_EDITOR, POD_USER (the default) or POD_VIEWER.",
    ),
    org_role: str | None = typer.Option(
        None,
        "--org-role",
        help="For an asker not yet in the organization: ORG_MEMBER (the "
        "default), ORG_EDITOR or ORG_OWNER.",
    ),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """Let someone who asked into the pod."""
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        requests = pod_client(client, s, pod).join_requests
        return requests.approve(
            _request_id(requests, request),
            pod_role=role.upper() if role else None,
            org_role=org_role.upper() if org_role else None,
        )

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@join_requests_app.command("reject")
def reject_join_request(
    ctx: typer.Context,
    request: str = typer.Argument(..., help="Join-request id, or the asker's email."),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """Turn down a request to join the pod."""
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        requests = pod_client(client, s, pod).join_requests
        return requests.reject(_request_id(requests, request))

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@join_requests_app.command("create")
def create_join_request(
    ctx: typer.Context,
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """Ask to join a pod. Its admins see the request."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx, lambda client, s: pod_client(client, s, pod).join_requests.create()
    )
    if result is not None:
        emit(state, result)


@join_requests_app.command("mine")
def my_join_request(
    ctx: typer.Context,
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """Show your own request to join a pod, if you made one."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx, lambda client, s: pod_client(client, s, pod).join_requests.mine()
    )
    emit(state, result if result is not None else {"request": None})


@join_requests_app.command("withdraw")
def withdraw_join_request(
    ctx: typer.Context,
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """Withdraw your own pending request to join a pod."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx, lambda client, s: pod_client(client, s, pod).join_requests.withdraw()
    )
    if result is not None:
        emit(state, result)
