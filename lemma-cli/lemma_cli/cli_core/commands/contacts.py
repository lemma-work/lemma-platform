"""`lemma contacts`: the people a pod's bots answer who are not members.

A contact wrote to one of the pod's own bots privately -- WhatsApp, Telegram
or an authenticated email -- while it was set to answer contacts. They never
sign in. Writing to one first is `lemma channels outreach`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from uuid import UUID

import typer

from ..confirm import confirm_destructive
from ..io import emit, list_items, to_plain, warn
from ..sdk import pod_client
from ..state import console, fail, run_with_client, state_from_ctx

app = typer.Typer(
    help="Contacts: people a pod's bots answer who are not members.",
    no_args_is_help=True,
)

_POD_HELP = "Pod id or name (defaults to the selected pod)."
_CONTACT_HELP = "Contact id, or their name, email or number."

#: An export walks pages until the server says it is done; bounded so one
#: command's cost cannot grow without limit. Past it the result carries
#: `next_cursor` to carry on from with `--cursor`.
MAX_EXPORT_PAGES = 200

#: Pages of search results read to resolve a name to one contact.
MAX_LOOKUP_PAGES = 10

_EXAMPLE = """\
  lemma contacts list --search dana
  lemma contacts get "Dana Reyes"
  lemma contacts rename +447700900123 "Dana Reyes"
  lemma contacts block dana@client.example
  lemma contacts export "Dana Reyes" --out dana.json
  lemma contacts delete "Dana Reyes" --yes"""


@app.callback(epilog=f"Examples:\n\n{_EXAMPLE}")
def contacts_root() -> None:
    """Contacts: people a pod's bots answer who are not members.

    Writing to one first is `lemma channels outreach`.
    """


def _write_private(path: Path, text: str) -> None:
    """Write ``text`` readable by its owner only: an export is one person's
    messages and records, and the default umask leaves a file world-readable.
    A file already there is narrowed too before it is overwritten."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)


def _is_uuid(value: str) -> bool:
    try:
        UUID(str(value))
    except ValueError:
        return False
    return True


def _names(item: dict[str, Any]) -> set[str]:
    values = {item.get("display_name"), item.get("label")}
    values.update(i.get("value") for i in item.get("identities") or [])
    return {str(v).casefold() for v in values if v}


def _contact_id(contacts, selector: str) -> str:  # type: ignore[no-untyped-def]
    """A contact id from an id, or a name, email or number naming exactly one."""
    if _is_uuid(selector):
        return selector
    # The search matches substrings, so an exact name can sit on any page:
    # every page is read before a name counts as naming one contact, and a
    # search too wide to read in full asks for the id rather than guess.
    needle = selector.casefold()
    matches: list[dict[str, Any]] = []
    cursor: str | None = None
    for _ in range(MAX_LOOKUP_PAGES):
        page = to_plain(contacts.list(q=selector, limit=200, cursor=cursor))
        matches += [item for item in list_items(page) if needle in _names(item)]
        cursor = page.get("next_cursor") if isinstance(page, dict) else None
        if not cursor:
            break
    else:
        fail(
            f"Too many contacts match '{selector}' to be sure it names one. "
            "Pass the id (`lemma contacts list --search …` shows it)."
        )
    if not matches:
        fail(
            f"No contact is named or reached at '{selector}'. "
            "`lemma contacts list --search …` shows who is there."
        )
    if len(matches) > 1:
        listed = ", ".join(
            f"{m.get('display_name') or m.get('label')} ({m.get('id')})"
            for m in matches
        )
        fail(f"'{selector}' names {len(matches)} contacts: {listed}. Pass the id.")
    return str(matches[0].get("id"))


@app.command("list")
def list_contacts(
    ctx: typer.Context,
    search: str | None = typer.Option(
        None,
        "--search",
        "-q",
        help="Only contacts whose name, email or number holds this.",
    ),
    limit: int = typer.Option(50, "--limit"),
    cursor: str | None = typer.Option(
        None, "--cursor", help="The previous page's next_cursor."
    ),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """List the pod's contacts, newest first."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: pod_client(client, s, pod).contacts.list(
            limit=limit, cursor=cursor, q=search
        ),
    )
    if result is not None:
        emit(state, result)


@app.command("get")
def get_contact(
    ctx: typer.Context,
    contact: str = typer.Argument(..., help=_CONTACT_HELP),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """Show one contact, with the handles they are known by."""
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        contacts = pod_client(client, s, pod).contacts
        return contacts.get(_contact_id(contacts, contact))

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@app.command("rename")
def rename_contact(
    ctx: typer.Context,
    contact: str = typer.Argument(..., help=_CONTACT_HELP),
    name: str | None = typer.Argument(
        None, help="The name to address them by. Omit with --clear."
    ),
    clear: bool = typer.Option(
        False, "--clear", help="Drop the name; they are shown by their handle."
    ),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """Change the name a contact is addressed by."""
    state = state_from_ctx(ctx)
    if (name is None) == (not clear):
        raise typer.BadParameter("Pass a new name, or --clear (not both).")

    def run(client, s):  # type: ignore[no-untyped-def]
        contacts = pod_client(client, s, pod).contacts
        return contacts.rename(_contact_id(contacts, contact), name)

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


def _set_blocked(
    ctx: typer.Context, contact: str, pod: str | None, blocked: bool
) -> None:
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        contacts = pod_client(client, s, pod).contacts
        return contacts.set_blocked(_contact_id(contacts, contact), blocked)

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@app.command("block")
def block_contact(
    ctx: typer.Context,
    contact: str = typer.Argument(..., help=_CONTACT_HELP),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """Stop the pod's agents answering or writing to a contact.

    What they write still reaches the pod's chats, and members can still answer.
    """
    _set_blocked(ctx, contact, pod, True)


@app.command("unblock")
def unblock_contact(
    ctx: typer.Context,
    contact: str = typer.Argument(..., help=_CONTACT_HELP),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """Let the pod's agents answer a blocked contact again."""
    _set_blocked(ctx, contact, pod, False)


@app.command("export")
def export_contact(
    ctx: typer.Context,
    contact: str = typer.Argument(..., help=_CONTACT_HELP),
    out: Path | None = typer.Option(
        None, "--out", "-o", dir_okay=False, help="Write the export to this JSON file."
    ),
    cursor: str | None = typer.Option(
        None, "--cursor", help="Carry on from an earlier export's next_cursor."
    ),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
) -> None:
    """Everything the pod holds about a contact. Takes a pod admin.

    Their conversations, then their rows in contact-owned tables, every page
    gathered into one document.
    """
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        contacts = pod_client(client, s, pod).contacts
        contact_id = _contact_id(contacts, contact)
        merged: dict[str, Any] = {"conversations": [], "rows": []}
        token = cursor
        for _page in range(MAX_EXPORT_PAGES):
            page = to_plain(contacts.export(contact_id, cursor=token))
            merged["contact"] = page.get("contact")
            merged["conversations"].extend(page.get("conversations") or [])
            merged["rows"].extend(page.get("rows") or [])
            token = page.get("next_cursor") or None
            if not token:
                break
        if token:
            merged["next_cursor"] = token
        return merged

    result = run_with_client(ctx, run)
    if result is None:
        return
    if result.get("next_cursor"):
        warn(
            f"Stopped after {MAX_EXPORT_PAGES} pages; carry on with "
            f"`--cursor {result['next_cursor']}`."
        )
    if out is None:
        emit(state, result)
        return
    _write_private(out, json.dumps(result, indent=2, default=str) + "\n")
    if state.output == "json":
        emit(state, {"ok": True, "path": str(out)})
    else:
        console.print(
            f"Wrote {len(result['conversations'])} conversations and "
            f"{len(result['rows'])} rows to {out}"
        )


@app.command("delete")
def delete_contact(
    ctx: typer.Context,
    contact: str = typer.Argument(..., help=_CONTACT_HELP),
    pod: str | None = typer.Option(None, "--pod", help=_POD_HELP),
    yes: bool = typer.Option(False, "--yes", "-y"),
) -> None:
    """Forget a contact: their rows, handles, conversations and chat sessions.

    Cannot be undone; `lemma contacts export` first to keep a copy. Takes a pod
    admin.
    """
    state = state_from_ctx(ctx)
    confirm_destructive(
        f"Delete contact {contact} and everything the pod holds about them?", yes
    )

    def run(client, s):  # type: ignore[no-untyped-def]
        contacts = pod_client(client, s, pod).contacts
        contact_id = _contact_id(contacts, contact)
        contacts.delete(contact_id)
        return contact_id

    deleted = run_with_client(ctx, run)
    if deleted is not None:
        emit(state, {"ok": True, "deleted": deleted})
