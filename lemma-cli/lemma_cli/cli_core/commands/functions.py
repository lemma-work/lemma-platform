from __future__ import annotations

from pathlib import Path
from typing import Any

import typer
from lemma_sdk.errors import FunctionRunFailed, LemmaTimeoutError
from lemma_sdk.openapi_client.models.create_function_request import (
    CreateFunctionRequest,
)
from lemma_sdk.openapi_client.models.update_function_request import (
    UpdateFunctionRequest,
)

from ..confirm import confirm_destructive
from ..io import emit, to_plain
from ..payload import build_request, read_json
from ..sdk import pod_client
from ..state import fail, run_with_client, state_from_ctx
from ._grants import (
    apply_inline_permissions,
    change_live_grants,
    emit_grants,
    grants_from_options,
    replace_grants,
    report_inline_permissions,
    split_inline_permissions,
)

app = typer.Typer(help="Function commands.")
permissions_app = typer.Typer(help="Function resource permission commands.")
app.add_typer(permissions_app, name="permissions")
runs_app = typer.Typer(help="Function run commands (inspect past runs).")
app.add_typer(runs_app, name="runs")
revisions_app = typer.Typer(
    help="Function revision commands: the code each deploy built, and rolling back to one."
)
app.add_typer(revisions_app, name="revisions")

# Function run statuses that mean "still going" while polling.
_NON_TERMINAL_STATUSES = {"PENDING", "RUNNING", "STARTED", "IN_PROGRESS"}
_FAILED_STATUSES = {"FAILED", "CANCELLED"}


@app.command("init")
def init_function(
    name: str = typer.Argument(..., help="Function name (snake_case)."),
    root: Path | None = typer.Option(
        None, "--root", help="Bundle root (default: enclosing pod.json or cwd)."
    ),
    force: bool = typer.Option(False, "--force", help="Overwrite existing files."),
) -> None:
    """Scaffold a function bundle (JSON + code.py with required headers). Edit, then import."""
    from ...cli_app.scaffold import ScaffoldError, init_resource, report

    try:
        result = init_resource("function", name, root=root, force=force)
    except ScaffoldError as exc:
        raise typer.BadParameter(str(exc)) from exc
    report(result, next_hint="implement code.py + grants, then `lemma pods import .`")


@app.command("list")
def list_functions(
    ctx: typer.Context,
    pod: str | None = typer.Option(None, "--pod"),
    limit: int = typer.Option(100, "--limit"),
) -> None:
    """List functions in the pod."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: pod_client(client, s, pod).functions.list(limit=limit),
    )
    if result is not None:
        emit(state, result)


@app.command("get")
def get_function(
    ctx: typer.Context,
    function: str = typer.Argument(...),
    pod: str | None = typer.Option(None, "--pod"),
) -> None:
    """Show a function."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: pod_client(client, s, pod).functions.get(function),
    )
    if result is not None:
        emit(state, result)


@app.command("create")
def create_function(
    ctx: typer.Context,
    json_payload: str | None = typer.Option(
        None, "--data", "-d", help="Raw JSON payload."
    ),
    file: Path | None = typer.Option(
        None, "--file", "-f", exists=True, dir_okay=False, readable=True
    ),
    pod: str | None = typer.Option(None, "--pod"),
) -> None:
    """Create a function from a JSON payload.

    Required: name (+ code with #function_name/#input_type_name/#output_type_name
    headers). Optional: type (API|JOB), visibility, permissions.grants. Prefer
    `lemma function init <name>`; run `lemma function schema` for the full shape.

    A function starts with ZERO access. `permissions.grants` is applied right
    after the create (the function create endpoint takes no inline permissions,
    unlike agents) so the same payload shape works for both resource types and
    for `lemma pods import`.
    """
    payload = read_json(json_payload, file, required=True)
    state = state_from_ctx(ctx)
    body, permissions = split_inline_permissions(payload)

    def run(client, s):  # type: ignore[no-untyped-def]
        pod_sdk = pod_client(client, s, pod)
        created = pod_sdk.functions.create(
            build_request(CreateFunctionRequest, body, context="function")
        )
        name = str(to_plain(created).get("name") or body.get("name") or "")
        applied = apply_inline_permissions(pod_sdk, "function", name, permissions)
        report_inline_permissions("function", name, applied, state=state)
        return created

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@app.command("update")
def update_function(
    ctx: typer.Context,
    function: str = typer.Argument(...),
    json_payload: str | None = typer.Option(
        None, "--data", "-d", help="Raw JSON payload."
    ),
    file: Path | None = typer.Option(
        None, "--file", "-f", exists=True, dir_okay=False, readable=True
    ),
    pod: str | None = typer.Option(None, "--pod"),
) -> None:
    """Update a function from a JSON payload.

    A `permissions.grants` block REPLACES the function's grants; omitting the
    key leaves them alone.
    """
    payload = read_json(json_payload, file, required=True)
    state = state_from_ctx(ctx)
    body, permissions = split_inline_permissions(payload)

    def run(client, s):  # type: ignore[no-untyped-def]
        pod_sdk = pod_client(client, s, pod)
        updated = pod_sdk.functions.update(
            function,
            build_request(UpdateFunctionRequest, body, context=f"function {function}"),
        )
        applied = apply_inline_permissions(pod_sdk, "function", function, permissions)
        report_inline_permissions("function", function, applied, state=state)
        return updated

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@permissions_app.command("get")
def get_function_permissions(
    ctx: typer.Context,
    function: str = typer.Argument(...),
    pod: str | None = typer.Option(None, "--pod"),
) -> None:
    """Show a function's resource grants, with their permission ids."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: pod_client(client, s, pod).functions.permissions(function),
    )
    if result is not None:
        emit_grants(state, "function", function, result)


@permissions_app.command("replace")
def replace_function_permissions(
    ctx: typer.Context,
    function: str = typer.Argument(...),
    json_payload: str | None = typer.Option(
        None, "--data", "-d", help="Raw JSON payload (`-` reads stdin)."
    ),
    file: Path | None = typer.Option(
        None, "--file", "-f", exists=True, dir_okay=False, readable=True
    ),
    from_bundle: Path | None = typer.Option(
        None,
        "--from-bundle",
        exists=True,
        file_okay=False,
        readable=True,
        help="Bundle root or resource dir to lift permissions.grants from.",
    ),
    pod: str | None = typer.Option(None, "--pod"),
) -> None:
    """Replace resource permissions for a function (the whole list, not a merge).

    Use `permissions add`/`remove` to change one grant. `--from-bundle <dir>`
    pushes the grants a bundle already declares for this function, so you never
    have to copy them out of the JSON by hand.
    """
    grants = grants_from_options("function", function, json_payload, file, from_bundle)
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: replace_grants(
            pod_client(client, s, pod), "function", function, grants
        ),
    )
    if result is not None:
        emit(state, result)


@permissions_app.command("add")
def add_function_permissions(
    ctx: typer.Context,
    function: str = typer.Argument(...),
    specs: list[str] = typer.Argument(
        ...,
        metavar="GRANT...",
        help="name:perms or type:name:perms, e.g. tickets:read,write /knowledge:read connector:gmail:use",
    ),
    pod: str | None = typer.Option(None, "--pod"),
    show: bool = typer.Option(
        False, "--print", help="Print the merged grant list instead of applying it."
    ),
) -> None:
    """Add grants to a LIVE function, merging with the ones it already holds.

    The API only replaces the whole list, so this reads, merges, and writes back
    — no hand-editing JSON. Same spec grammar as `lemma functions grant`, which
    edits a bundle file instead.
    """
    change_live_grants(
        ctx,
        kind="function",
        name=function,
        specs=specs,
        pod=pod,
        show=show,
        remove=False,
    )


@permissions_app.command("remove")
def remove_function_permissions(
    ctx: typer.Context,
    function: str = typer.Argument(...),
    specs: list[str] = typer.Argument(
        ..., metavar="GRANT...", help="Grants to drop, same syntax as `add`."
    ),
    pod: str | None = typer.Option(None, "--pod"),
    show: bool = typer.Option(
        False, "--print", help="Print the resulting grant list instead of applying it."
    ),
) -> None:
    """Remove grants from a LIVE function (a grant with no permissions left is dropped)."""
    change_live_grants(
        ctx,
        kind="function",
        name=function,
        specs=specs,
        pod=pod,
        show=show,
        remove=True,
    )


@app.command("grant")
def grant_function(
    name: str = typer.Argument(..., help="Function name (matches the bundle folder)."),
    specs: list[str] = typer.Argument(
        ...,
        metavar="GRANT...",
        help="name:perms or type:name:perms, e.g. tickets:read,write /knowledge:read connector:gmail:use",
    ),
    root: Path | None = typer.Option(
        None, "--root", help="Bundle root (default: enclosing pod.json or cwd)."
    ),
    show: bool = typer.Option(
        False, "--print", help="Print grant JSON instead of editing the bundle file."
    ),
) -> None:
    """Add resource grants to a function's bundle JSON (functions have zero access by default)."""
    from ._authoring import grant_resource

    grant_resource("function", name, specs, root=root, show=show)


@app.command("schema")
def schema_function(ctx: typer.Context) -> None:
    """Print the JSONC example/shape for a function bundle file."""
    from ._authoring import print_resource_schema

    print_resource_schema(ctx, "function")


@app.command("run")
def run_function(
    ctx: typer.Context,
    function: str = typer.Argument(...),
    json_payload: str | None = typer.Option(
        None, "--data", "-d", help="Raw JSON payload."
    ),
    file: Path | None = typer.Option(
        None, "--file", "-f", exists=True, dir_okay=False, readable=True
    ),
    pod: str | None = typer.Option(None, "--pod"),
    wait: bool = typer.Option(
        True,
        "--wait/--no-wait",
        help=(
            "Wait for the run to finish and return the final run (default). "
            "With --no-wait, return as soon as the run is queued."
        ),
    ),
    wait_timeout: float = typer.Option(180.0, "--wait-timeout", min=1.0),
    poll_interval: float = typer.Option(0.5, "--poll-interval", min=0.5),
) -> None:
    """Run a function with an optional JSON input payload.

    Exits non-zero when the run fails, after printing the run -- its error and
    the logs the function wrote before it failed.
    """
    payload = read_json(json_payload, file)
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: _run_and_optionally_wait(
            pod_client(client, s, pod).functions,
            function=function,
            inputs=payload,
            wait=wait,
            wait_timeout=wait_timeout,
            poll_interval=poll_interval,
        ),
    )
    if isinstance(result, _FailedRun):
        emit(state, result.run)
        fail(_failure_message(result.run))
    if result is not None:
        emit(state, result)


class _FailedRun:
    """A run that finished FAILED or CANCELLED, handed back to be reported."""

    def __init__(self, run: dict[str, Any]) -> None:
        self.run = run


def _failure_message(run: dict[str, Any]) -> str:
    status = str(run.get("status") or "FAILED").upper()
    error = run.get("error") or "no error was recorded"
    message = f"Function run {run.get('id') or ''} {status}: {error}"
    logs = run.get("logs")
    if isinstance(logs, str) and logs.strip():
        message += f"\n--- logs ---\n{logs.rstrip()}"
    return message


def _run_and_optionally_wait(
    functions: Any,
    *,
    function: str,
    inputs: Any,
    wait: bool,
    wait_timeout: float,
    poll_interval: float,
) -> dict[str, Any] | _FailedRun | Any:
    # Queued and read back rather than run inside one request, which a proxy
    # in front of the API cuts while the run goes on.
    started = functions.runs.start(function, inputs)
    run_payload = to_plain(started)
    if not isinstance(run_payload, dict):
        return run_payload
    status = str(run_payload.get("status") or "").upper()
    if status in _FAILED_STATUSES:
        return _FailedRun(run_payload)
    run_id = str(run_payload.get("id") or "")
    if not wait or not run_id or status not in _NON_TERMINAL_STATUSES:
        return run_payload

    try:
        return to_plain(
            functions.runs.wait(
                function,
                run_id,
                timeout=wait_timeout,
                max_poll_interval=poll_interval,
            )
        )
    except FunctionRunFailed as failed:
        # The SDK raises on a failed run; the CLI's caller -- often an agent
        # debugging its function -- needs the run's error and logs, not one
        # line about it.
        return _FailedRun(to_plain(failed.run))
    except LemmaTimeoutError:
        return {
            **to_plain(functions.run_get(function, run_id)),
            "wait_timed_out": True,
            "message": f"Function run did not finish within {wait_timeout:.0f}s.",
        }


@app.command("delete")
def delete_function(
    ctx: typer.Context,
    function: str = typer.Argument(...),
    pod: str | None = typer.Option(None, "--pod"),
    yes: bool = typer.Option(False, "--yes", "-y"),
) -> None:
    """Delete a function."""
    state = state_from_ctx(ctx)
    confirm_destructive(f"Delete function {function}?", yes)
    result = run_with_client(
        ctx,
        lambda client, s: pod_client(client, s, pod).functions.delete(function),
    )
    emit(state, result if result is not None else {"ok": True})


@runs_app.command("list")
def list_function_runs(
    ctx: typer.Context,
    function: str = typer.Argument(...),
    pod: str | None = typer.Option(None, "--pod"),
    limit: int = typer.Option(100, "--limit"),
) -> None:
    """List past runs of a function (latest first) for debugging."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: pod_client(client, s, pod).functions.runs(
            function, limit=limit
        ),
    )
    if result is not None:
        emit(state, result)


@runs_app.command("get")
def get_function_run(
    ctx: typer.Context,
    function: str = typer.Argument(...),
    run: str = typer.Argument(...),
    pod: str | None = typer.Option(None, "--pod"),
) -> None:
    """Show a single function run (status, input, output, logs, error)."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: pod_client(client, s, pod).functions.run_get(function, run),
    )
    if result is not None:
        emit(state, result)


@revisions_app.command(
    "list",
    epilog=(
        "Examples:\n\n"
        "  lemma functions revisions list summarize_ticket\n"
        "  lemma functions revisions list summarize_ticket --all --json"
    ),
)
def list_function_revisions(
    ctx: typer.Context,
    function: str = typer.Argument(...),
    pod: str | None = typer.Option(None, "--pod"),
    limit: int = typer.Option(50, "--limit", min=1),
    page_token: str | None = typer.Option(
        None, "--page-token", help="next_page_token from the previous page."
    ),
    all_pages: bool = typer.Option(
        False, "--all", help="Every revision, paged to the end."
    ),
) -> None:
    """List a function's revisions, newest first (the live one is marked)."""
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        functions = pod_client(client, s, pod).functions
        if all_pages:
            return {"items": functions.all_revisions(function, page_size=limit)}
        return functions.revisions(function, limit=limit, page_token=page_token)

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@revisions_app.command("get")
def get_function_revision(
    ctx: typer.Context,
    function: str = typer.Argument(...),
    revision: str = typer.Argument(
        ..., help="Revision number (12 or r12) or a prefix of its hash."
    ),
    pod: str | None = typer.Option(None, "--pod"),
) -> None:
    """Show one revision: its code and the schemas it implements."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: pod_client(client, s, pod).functions.revision(
            function, revision
        ),
    )
    if result is not None:
        emit(state, result)


@revisions_app.command(
    "promote",
    epilog=(
        "Examples:\n\n"
        "  lemma functions revisions promote summarize_ticket r6   # roll back"
    ),
)
def promote_function_revision(
    ctx: typer.Context,
    function: str = typer.Argument(...),
    revision: str = typer.Argument(
        ..., help="Revision number (12 or r12) or a prefix of its hash."
    ),
    pod: str | None = typer.Option(None, "--pod"),
) -> None:
    """Make an existing revision live again -- a rollback, with no rebuild.

    Its input/output/config schemas come back with it; the response says
    whether they differ from the ones that were live. Promote the newer
    revision to undo it.
    """
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: pod_client(client, s, pod).functions.promote_revision(
            function, revision
        ),
    )
    if result is not None:
        emit(state, result)
