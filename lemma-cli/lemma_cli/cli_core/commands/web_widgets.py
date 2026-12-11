"""Web widgets: the pod's chat on other people's web pages, and a form's door.

A widget's public key goes in the page and names the widget, nothing more.
Its signing secret stays on the customer's server and is printed twice only:
by `create` and by `reissue`.
"""

from __future__ import annotations

import uuid
from typing import Any

import typer

from ..confirm import confirm_destructive
from ..io import emit, to_plain
from ..sdk import pod_client
from ..state import fail, run_with_client, state_from_ctx

app = typer.Typer(
    help="Web widgets: the pod's chat on other sites, and the page a form adds rows through."
)

_ANSWERS = ("off", "known", "anyone")
_ANSWER_HELP = (
    "Whom it answers: off, known (signed-in contacts only) or anyone. "
    "A new widget answers nobody until this is set."
)
_WIDGET_HELP = "The widget's id or name."


def _check_answer(answer: str | None) -> None:
    if answer is not None and answer not in _ANSWERS:
        raise typer.BadParameter(f"--answer must be one of: {', '.join(_ANSWERS)}.")


def _widget_id(widgets: Any, ref: str) -> str:
    """``ref`` as a widget id: an id as given, a name looked up in the pod."""
    try:
        return str(uuid.UUID(ref))
    except ValueError:
        pass
    listed = to_plain(widgets.list())
    items = listed.get("items") if isinstance(listed, dict) else None
    matches = [
        item
        for item in items or []
        if isinstance(item, dict) and item.get("name") == ref
    ]
    if len(matches) != 1:
        fail(
            f"No web widget named '{ref}'."
            if not matches
            else f"{len(matches)} web widgets are named '{ref}'; use its id."
        )
    return str(matches[0]["id"])


@app.command("list")
def list_widgets(
    ctx: typer.Context,
    pod: str | None = typer.Option(None, "--pod"),
) -> None:
    """List the pod's web widgets, each with its page_url and embed script."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx, lambda client, s: pod_client(client, s, pod).web_widgets.list()
    )
    if result is not None:
        emit(state, result)


@app.command(
    "create",
    epilog=(
        "Examples:\n\n"
        "  lemma web-widgets create Website\n"
        "  lemma web-widgets create Support --agent support --answer anyone \\\n"
        "      --origin https://example.com"
    ),
)
def create_widget(
    ctx: typer.Context,
    name: str = typer.Argument(..., help="A name for it, such as Website."),
    agent: str | None = typer.Option(
        None, "--agent", help="The agent that answers. The pod's assistant if left out."
    ),
    answer: str | None = typer.Option(None, "--answer", help=_ANSWER_HELP),
    origin: list[str] = typer.Option(
        [],
        "--origin",
        help="A site it may run on, https://host[:port] (repeat). Any, if none.",
    ),
    host_issuer: str | None = typer.Option(
        None,
        "--host-issuer",
        help="The product whose users its host tokens name. Fixed once made.",
    ),
    looked_after_by: str | None = typer.Option(
        None, "--looked-after-by", help="The member (user id) who looks after it."
    ),
    pod: str | None = typer.Option(None, "--pod"),
) -> None:
    """Create a web widget. Prints its signing secret, this once."""
    _check_answer(answer)
    body: dict[str, Any] = {"name": name, "allowed_origins": list(origin)}
    if agent is not None:
        body["agent_name"] = agent
    if answer is not None:
        body["answer"] = answer
    if host_issuer is not None:
        body["host_issuer"] = host_issuer
    if looked_after_by is not None:
        body["looked_after_by"] = looked_after_by
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx, lambda client, s: pod_client(client, s, pod).web_widgets.create(body)
    )
    if result is not None:
        emit(state, result)


@app.command(
    "update",
    epilog=(
        "Examples:\n\n"
        "  lemma web-widgets update Website --answer anyone\n"
        "  lemma web-widgets update Website --origin https://example.com "
        "--origin http://localhost:5173"
    ),
)
def update_widget(
    ctx: typer.Context,
    widget: str = typer.Argument(..., help=_WIDGET_HELP),
    answer: str | None = typer.Option(None, "--answer", help=_ANSWER_HELP),
    origin: list[str] = typer.Option(
        [],
        "--origin",
        help="The sites it may run on, replacing the list (repeat).",
    ),
    any_origin: bool = typer.Option(
        False, "--any-origin", help="Clear the list: it may run on any site."
    ),
    looked_after_by: str | None = typer.Option(
        None, "--looked-after-by", help="The member (user id) who looks after it."
    ),
    pod: str | None = typer.Option(None, "--pod"),
) -> None:
    """Change whom a widget answers, where it may run, or who looks after it."""
    _check_answer(answer)
    if origin and any_origin:
        raise typer.BadParameter("Use --origin or --any-origin, not both.")
    body: dict[str, Any] = {}
    if answer is not None:
        body["answer"] = answer
    if origin or any_origin:
        body["allowed_origins"] = list(origin)
    if looked_after_by is not None:
        body["looked_after_by"] = looked_after_by
    if not body:
        raise typer.BadParameter(
            "Nothing to change: give --answer, --origin, --any-origin or "
            "--looked-after-by."
        )
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        widgets = pod_client(client, s, pod).web_widgets
        return widgets.update(_widget_id(widgets, widget), body)

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@app.command("reissue")
def reissue_widget_secret(
    ctx: typer.Context,
    widget: str = typer.Argument(..., help=_WIDGET_HELP),
    pod: str | None = typer.Option(None, "--pod"),
    yes: bool = typer.Option(False, "--yes", "-y"),
) -> None:
    """Issue a new signing secret. Tokens signed with the old one stop working."""
    confirm_destructive(
        f"Reissue the signing secret of web widget {widget}? The old one stops working.",
        yes,
    )
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        widgets = pod_client(client, s, pod).web_widgets
        return widgets.reissue(_widget_id(widgets, widget))

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@app.command("delete")
def delete_widget(
    ctx: typer.Context,
    widget: str = typer.Argument(..., help=_WIDGET_HELP),
    pod: str | None = typer.Option(None, "--pod"),
    yes: bool = typer.Option(False, "--yes", "-y"),
) -> None:
    """Delete a web widget: pages that embed it stop working."""
    confirm_destructive(f"Delete web widget {widget}?", yes)
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        widgets = pod_client(client, s, pod).web_widgets
        widget_id = _widget_id(widgets, widget)
        widgets.delete(widget_id)
        return {"ok": True, "deleted": widget_id}

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)
