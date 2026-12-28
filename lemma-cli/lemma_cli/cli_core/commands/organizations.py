from __future__ import annotations

from uuid import UUID

import typer

from ..confirm import confirm_destructive
from ..context import (
    remember_org,
    render_session_selection,
    resolve_org,
    resolve_pod,
    selected_org,
    selected_org_id,
    walk_lookup_pages,
)
from ..io import emit
from ..io import list_items
from ..select import select_from_items
from ..state import fail, run_with_client, state_from_ctx

app = typer.Typer(
    help="Organization commands.",
    invoke_without_command=True,
    no_args_is_help=False,
)


def _orgs(client):  # type: ignore[no-untyped-def]
    return getattr(client, "orgs", None) or client.organizations


@app.callback()
def orgs_root(
    ctx: typer.Context,
    limit: int = typer.Option(100, "--limit"),
) -> None:
    """Open the organization selector."""
    if ctx.invoked_subcommand is not None:
        return
    select_organization(ctx, limit=limit)


@app.command("list")
def list_organizations(
    ctx: typer.Context,
    limit: int = typer.Option(100, "--limit"),
) -> None:
    """List organizations available to the current user."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: _mark_current(
            _orgs(client).list(limit=limit), selected_org(s, required=False)
        ),
    )
    if result is not None:
        emit(state, result)


@app.command("select")
def select_organization(
    ctx: typer.Context,
    name: str | None = typer.Argument(
        None, help="Organization id, slug, or name. Omit for an interactive picker."
    ),
    limit: int = typer.Option(100, "--limit"),
    export: bool = typer.Option(
        False,
        "--export",
        "-x",
        help='Print only `export LEMMA_*` lines, for: eval "$(lemma orgs select X -x)".',
    ),
    save_default: bool = typer.Option(
        False,
        "--save-default",
        help="Also persist as this server's default org (survives new shells).",
    ),
) -> None:
    """Set the active organization for THIS shell session only.

    Prints `export LEMMA_ORG_ID=…`; apply with `eval "$(lemma orgs select <name> -x)"`.
    Change the persistent per-server default with `--save-default` or
    `lemma config set-default-org`.
    """
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        if name:
            return resolve_org(client, name)
        items = list_items(_orgs(client).list(limit=limit))
        return select_from_items(
            items, label="organization", current_id=selected_org(s, required=False)
        )

    selected = run_with_client(ctx, run)
    if not selected:
        return
    org_id = str(selected.get("id") or "")
    if save_default:
        remember_org(state, org_id, clear_pod=True)
    display = str(selected.get("name") or selected.get("slug") or org_id)
    render_session_selection(
        state,
        env={"LEMMA_ORG_ID": org_id},
        label="org",
        name=display,
        command_hint=f"lemma orgs select {display}",
        export_only=export,
        saved=save_default,
    )


@app.command("get")
def get_organization(
    ctx: typer.Context,
    org: str = typer.Argument(..., help="Organization id, slug, or name."),
) -> None:
    """Show one organization."""
    state = state_from_ctx(ctx)
    result = run_with_client(ctx, lambda client, _s: _orgs(client).get(org))
    if result is not None:
        emit(state, result)


@app.command("create")
def create_organization(
    ctx: typer.Context,
    name: str = typer.Argument(...),
) -> None:
    """Create an organization."""
    state = state_from_ctx(ctx)
    result = run_with_client(ctx, lambda client, _s: _orgs(client).create(name=name))
    if result is not None:
        emit(state, result)


def _mark_current(payload, selected_id: str | None):  # type: ignore[no-untyped-def]
    items = list_items(payload)
    if not items:
        return payload
    for item in items:
        item["active"] = bool(selected_id and str(item.get("id")) == selected_id)
    if isinstance(payload, dict):
        next_payload = dict(payload)
        next_payload["items"] = items
        return next_payload
    return items


@app.command("join")
def join_organization(
    ctx: typer.Context,
    org: str = typer.Argument(..., help="Organization id, slug, or name."),
) -> None:
    """Join an organization your email domain may join without an invitation.

    An invitation is accepted with `lemma orgs invitations accept` instead.
    """
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: _orgs(client).join(_org_id(client, s, org)),
    )
    if result is not None:
        emit(state, result)


# -- members -------------------------------------------------------------------
#
# Managing members and invitations takes an organization owner or editor, and
# nobody grants or takes away a role above their own. The server enforces it;
# a refusal comes back as its own message.

_ORG_HELP = "Organization id, slug, or name (defaults to the selected one)."
_ORG_ROLES = ("ORG_OWNER", "ORG_EDITOR", "ORG_MEMBER")

members_app = typer.Typer(
    help="Organization members and their roles.",
    invoke_without_command=True,
    no_args_is_help=False,
)
app.add_typer(members_app, name="members")

_MEMBERS_EXAMPLE = """\
  lemma orgs members
  lemma orgs members update dana@example.com --role ORG_EDITOR
  lemma orgs members remove dana@example.com --yes"""


def _org_role(value: str) -> str:
    role = value.strip().upper()
    if not role.startswith("ORG_"):
        role = f"ORG_{role}"
    if role not in _ORG_ROLES:
        raise typer.BadParameter(f"--role is one of {', '.join(_ORG_ROLES)}.")
    return role


def _is_uuid(value: str) -> bool:
    try:
        UUID(str(value))
    except ValueError:
        return False
    return True


@members_app.callback(epilog=f"Examples:\n\n{_MEMBERS_EXAMPLE}")
def members_root(
    ctx: typer.Context,
    org: str | None = typer.Option(None, "--org", help=_ORG_HELP),
    limit: int = typer.Option(100, "--limit"),
) -> None:
    """Organization members and their roles.

    With no subcommand, lists them (as `lemma orgs members list`).
    """
    if ctx.invoked_subcommand is not None:
        return
    list_members(ctx, org=org, limit=limit, page_token=None)


@members_app.command("list")
def list_members(
    ctx: typer.Context,
    org: str | None = typer.Option(None, "--org", help=_ORG_HELP),
    limit: int = typer.Option(100, "--limit"),
    page_token: str | None = typer.Option(
        None, "--page-token", help="The previous page's next_page_token."
    ),
) -> None:
    """List the organization's members and their roles."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: _orgs(client).members(
            _org_id(client, s, org), limit=limit, page_token=page_token
        ),
    )
    if result is not None:
        emit(state, result)


def _org_id(client, state, org: str | None) -> str:  # type: ignore[no-untyped-def]
    """The selected organization's id. ``selected_org_id`` already fails when
    none is selected; this says so to the type checker."""
    org_id = selected_org_id(client, state, org)
    if org_id is None:
        fail("No organization selected. Pass --org or run `lemma orgs select`.")
    return org_id


def _member_id(client, org_id: str, selector: str) -> str:  # type: ignore[no-untyped-def]
    """A membership id from an id or the email the member signs in with."""
    if _is_uuid(selector):
        return selector
    members, truncated = walk_lookup_pages(
        lambda token: _orgs(client).members(org_id, limit=200, page_token=token)
    )
    needle = selector.casefold()
    for item in members:
        if str((item.get("user") or {}).get("email") or "").casefold() == needle:
            return str(item.get("id"))
    searched = (
        f" Only the first {len(members)} were searched — pass the member id."
        if truncated
        else ""
    )
    fail(f"No member of this organization signs in as {selector}.{searched}")
    raise AssertionError("unreachable")  # fail() is NoReturn; for ruff RET503


@members_app.command("update")
def update_member(
    ctx: typer.Context,
    member: str = typer.Argument(..., help="Member id or email."),
    role: str = typer.Option(
        ..., "--role", "-r", help="ORG_OWNER, ORG_EDITOR or ORG_MEMBER."
    ),
    org: str | None = typer.Option(None, "--org", help=_ORG_HELP),
) -> None:
    """Change a member's organization role."""
    state = state_from_ctx(ctx)
    wanted = _org_role(role)

    def run(client, s):  # type: ignore[no-untyped-def]
        org_id = _org_id(client, s, org)
        return _orgs(client).update_member_role(
            org_id, _member_id(client, org_id, member), role=wanted
        )

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@members_app.command("remove")
def remove_member(
    ctx: typer.Context,
    member: str = typer.Argument(..., help="Member id or email."),
    org: str | None = typer.Option(None, "--org", help=_ORG_HELP),
    yes: bool = typer.Option(False, "--yes", "-y"),
) -> None:
    """Remove a member from the organization, and so from all its pods."""
    state = state_from_ctx(ctx)
    confirm_destructive(f"Remove {member} from the organization?", yes)

    def run(client, s):  # type: ignore[no-untyped-def]
        org_id = _org_id(client, s, org)
        member_id = _member_id(client, org_id, member)
        _orgs(client).remove_member(org_id, member_id)
        return member_id

    removed = run_with_client(ctx, run)
    if removed is not None:
        emit(state, {"ok": True, "removed": removed})


# -- invitations ---------------------------------------------------------------

invitations_app = typer.Typer(
    help="Invitations into an organization: send, list, revoke, accept.",
    no_args_is_help=True,
)
app.add_typer(invitations_app, name="invitations")

_INVITATIONS_EXAMPLE = """\
  lemma orgs invitations create sam@example.com
  lemma orgs invitations create sam@example.com --pod Support --pod-role POD_EDITOR \\
    --note "Joining the support rota"
  lemma orgs invitations list --status PENDING
  lemma orgs invitations revoke sam@example.com --yes
  lemma orgs invitations mine
  lemma orgs invitations accept 3c9e…-invitation-id"""

_INVITATION_STATUSES = ("PENDING", "ACCEPTED", "EXPIRED", "REVOKED")


def _invitation_status(value: str | None) -> str | None:
    if value is None:
        return None
    status = value.strip().upper()
    if status not in _INVITATION_STATUSES:
        raise typer.BadParameter(
            f"--status is one of {', '.join(_INVITATION_STATUSES)}."
        )
    return status


@invitations_app.callback(epilog=f"Examples:\n\n{_INVITATIONS_EXAMPLE}")
def invitations_root() -> None:
    """Invitations into an organization: send, list, revoke, accept."""


@invitations_app.command("create")
def create_invitation(
    ctx: typer.Context,
    email: str = typer.Argument(..., help="Who to invite."),
    role: str = typer.Option(
        "ORG_MEMBER",
        "--role",
        "-r",
        help="ORG_MEMBER (default), ORG_EDITOR or ORG_OWNER.",
    ),
    pod: str | None = typer.Option(
        None, "--pod", help="Also put them in this pod (id or name) on accepting."
    ),
    pod_role: str | None = typer.Option(
        None, "--pod-role", help="Their role in --pod, such as POD_USER."
    ),
    note: str | None = typer.Option(
        None, "--note", help="A few words quoted in the invitation email."
    ),
    org: str | None = typer.Option(None, "--org", help=_ORG_HELP),
) -> None:
    """Invite someone into the organization by email.

    When this server does not send email, the result says `emailed: false`:
    hand the invitee its `accept_url` yourself.
    """
    state = state_from_ctx(ctx)
    wanted = _org_role(role)
    if pod_role and not pod:
        raise typer.BadParameter("--pod-role needs --pod.")

    def run(client, s):  # type: ignore[no-untyped-def]
        org_id = _org_id(client, s, org)
        pod_id = None
        if pod:
            pod_id = (
                pod if _is_uuid(pod) else str(resolve_pod(client, s, pod, org_id)["id"])
            )
        return _orgs(client).invite(
            org_id,
            email=email,
            role=wanted,
            pod_id=pod_id,
            pod_role=pod_role.upper() if pod_role else None,
            note=note,
        )

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@invitations_app.command("list")
def list_invitations(
    ctx: typer.Context,
    status: str | None = typer.Option(
        None, "--status", help="PENDING, ACCEPTED, EXPIRED or REVOKED."
    ),
    org: str | None = typer.Option(None, "--org", help=_ORG_HELP),
    limit: int = typer.Option(100, "--limit"),
    page_token: str | None = typer.Option(
        None, "--page-token", help="The previous page's next_page_token."
    ),
) -> None:
    """List the organization's invitations."""
    state = state_from_ctx(ctx)
    wanted = _invitation_status(status)
    result = run_with_client(
        ctx,
        lambda client, s: _orgs(client).invitations(
            _org_id(client, s, org),
            status=wanted,
            limit=limit,
            page_token=page_token,
        ),
    )
    if result is not None:
        emit(state, result)


@invitations_app.command("mine")
def my_invitations(
    ctx: typer.Context,
    status: str | None = typer.Option(
        None, "--status", help="PENDING, ACCEPTED, EXPIRED or REVOKED."
    ),
    limit: int = typer.Option(100, "--limit"),
) -> None:
    """List invitations addressed to you, from any organization."""
    state = state_from_ctx(ctx)
    wanted = _invitation_status(status)
    result = run_with_client(
        ctx,
        lambda client, _s: _orgs(client).my_invitations(status=wanted, limit=limit),
    )
    if result is not None:
        emit(state, result)


@invitations_app.command("get")
def get_invitation(
    ctx: typer.Context,
    invitation: str = typer.Argument(..., help="Invitation id."),
) -> None:
    """Show one invitation."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx, lambda client, _s: _orgs(client).get_invitation(invitation)
    )
    if result is not None:
        emit(state, result)


def _invitation_id(client, org_id: str, selector: str) -> str:  # type: ignore[no-untyped-def]
    """An invitation id from an id or the invitee's email (pending ones)."""
    if _is_uuid(selector):
        return selector
    pending, _truncated = walk_lookup_pages(
        lambda token: _orgs(client).invitations(
            org_id, status="PENDING", limit=200, page_token=token
        )
    )
    needle = selector.casefold()
    for item in pending:
        if str(item.get("email") or "").casefold() == needle:
            return str(item.get("id"))
    fail(
        f"No pending invitation for {selector}. `lemma orgs invitations list` "
        "shows them."
    )
    raise AssertionError("unreachable")  # fail() is NoReturn; for ruff RET503


@invitations_app.command("revoke")
def revoke_invitation(
    ctx: typer.Context,
    invitation: str = typer.Argument(
        ..., help="Invitation id, or the invitee's email (a pending invitation)."
    ),
    org: str | None = typer.Option(
        None, "--org", help="Where to look an email up. " + _ORG_HELP
    ),
    yes: bool = typer.Option(False, "--yes", "-y"),
) -> None:
    """Revoke an invitation so its link no longer lets anyone in."""
    state = state_from_ctx(ctx)
    confirm_destructive(f"Revoke the invitation for {invitation}?", yes)

    def run(client, s):  # type: ignore[no-untyped-def]
        invitation_id = (
            invitation
            if _is_uuid(invitation)
            else _invitation_id(client, _org_id(client, s, org), invitation)
        )
        _orgs(client).revoke_invitation(invitation_id)
        return invitation_id

    revoked = run_with_client(ctx, run)
    if revoked is not None:
        emit(state, {"ok": True, "revoked": revoked})


@invitations_app.command("accept")
def accept_invitation(
    ctx: typer.Context,
    invitation: str = typer.Argument(
        ..., help="Invitation id (`lemma orgs invitations mine`)."
    ),
) -> None:
    """Accept an invitation addressed to you."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx, lambda client, _s: _orgs(client).accept_invitation(invitation)
    )
    if result is not None:
        emit(state, result)
