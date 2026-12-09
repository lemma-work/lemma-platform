from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import typer
from rich.markup import escape
from lemma_sdk.openapi_client.models.account_create_schema import AccountCreateSchema
from lemma_sdk.openapi_client.models.auth_config_create_schema import (
    AuthConfigCreateSchema,
)

from ..confirm import confirm_destructive
from ..io import emit, list_items, to_plain
from ..payload import build_request, read_json
from ..state import console, run_with_client, state_from_ctx
from ..context import org_for
from ..deprecation import warn_deprecated

app = typer.Typer(help="Connector, account, and operation commands.")

auth_configs_app = typer.Typer(help="Organization connector auth config commands.")
accounts_app = typer.Typer(help="Connected connector account commands.")
connect_requests_app = typer.Typer(help="Connector connect request commands.")
operations_app = typer.Typer(
    help="Connector operation search, details, and execution commands."
)
triggers_app = typer.Typer(help="Connector trigger list and detail commands.")


# The installed auth configs, memoized on the client for the life of one
# command. Resolution consults them up to twice (once to classify a positional,
# once to resolve it), and that should still cost one request, not two.
#
# On the client, not in a module-level map. This was `dict[int, ...]` keyed on
# `id(client)`, which is an address, and addresses are reused: CPython hands a
# freshly allocated object the address a just-freed one had, reliably enough
# that a loop allocating the same type hits it on the first attempt. So a new
# client read a dead client's listing -- and a listing that had *errored*, which
# is cached as None, became "No connectors are installed in this organization"
# for a client that would have answered perfectly well. It surfaced as one CI
# failure that reproduced on Linux and not on macOS, because whether the address
# is reused depends on the allocator's state and nothing in this file.
#
# A weak-keyed map fixes the aliasing but not the shape of the problem: it
# declines, silently, to memoize anything that is not weak-referenceable, and
# `types.SimpleNamespace` -- what every fake client in this suite is -- is
# exactly that. The memo would have been live in production and absent under
# test, which is the arrangement where a test proves the least.
#
# An attribute is bound to the client's own lifetime, so there is no address to
# collide on, nothing retained after the client is gone, and no global to reset
# between tests.
_AUTH_CONFIG_MEMO = "_lemma_auth_config_memo"

# `None` is a meaningful memoized value here -- "we asked and could not find
# out" -- so absence needs its own marker.
_NOT_CACHED = object()


def _auth_config_items(client: Any) -> list[dict] | None:
    """Installed auth configs, or None when they can't be listed at all.

    The two must stay distinct. An EMPTY list means the org genuinely has no
    connectors, so a lone positional can't be an install and is read as the
    query. None means we couldn't ask (a client predating the auth-configs
    resource, or a listing that errored) — there, the caller's selector is taken
    at face value, which is what the CLI did before it could resolve connector
    ids. Collapsing them routed `search "send email"` into a request for an
    install literally named "send email".
    """
    memoized = getattr(client, _AUTH_CONFIG_MEMO, _NOT_CACHED)
    if memoized is not _NOT_CACHED:
        return memoized  # type: ignore[return-value]
    try:
        data = to_plain(client.connectors.auth_configs.list(limit=200))
    except Exception:  # noqa: BLE001 — resolution degrades, never blocks
        data = None
    if isinstance(data, list):
        items: list[dict] | None = [item for item in data if isinstance(item, dict)]
    elif isinstance(data, dict):
        items = [item for item in data.get("items", []) if isinstance(item, dict)]
    else:
        items = None
    try:
        setattr(client, _AUTH_CONFIG_MEMO, items)
    except AttributeError, TypeError:
        # A client that refuses attributes (`__slots__`) still gets the right
        # answer; only the memoization is lost.
        pass
    return items


def _describe_auth_configs(items: list[dict]) -> str:
    return ", ".join(
        f"{item.get('name') or item.get('id')} (connector {item.get('connector_id') or '?'}"
        f", kind {item.get('kind') or '?'})"
        for item in items
    )


def _resolve_auth_config(client: Any, selector: str | None) -> str:
    """Resolve an auth-config SELECTOR to the exact auth-config name every
    operations/triggers endpoint is keyed by.

    Accepts, in order of preference:

    * an auth-config name — used as-is;
    * a **connector id** (`gmail`, `slack`) — resolved to that connector's
      install, preferring the one flagged default. This is the important one:
      the connector id is what an agent already knows from the task ("read my
      Gmail"), while the auth-config name is an org-local string it could only
      learn by running `overview` first;
    * nothing — the sole install, if there is exactly one.

    A selector that matches nothing raises with the installs that *do* exist, so
    the next command is obvious instead of requiring a separate discovery call.
    """
    items = _auth_config_items(client)
    if items is None:
        # Couldn't ask. An explicit selector is the caller's best guess — pass it
        # through rather than refusing on our own ignorance.
        if selector is not None:
            return selector
        items = []
    if not items:
        raise typer.BadParameter(
            "No connectors are installed in this organization. Install one with "
            "`lemma connectors auth-configs create <connector>`, then connect an "
            "account.",
            param_hint="AUTH_CONFIG",
        )

    if selector is None:
        if len(items) == 1:
            name = str(items[0].get("name") or items[0].get("id") or "")
            typer.echo(f"Using auth config: {name}", err=True)
            return name
        raise typer.BadParameter(
            "Several connectors are installed — name one (or pass its connector "
            f"id): {_describe_auth_configs(items)}",
            param_hint="AUTH_CONFIG",
        )

    needle = selector.strip().casefold()
    for item in items:
        if str(item.get("name") or "").casefold() == needle:
            return str(item["name"])
    for item in items:
        if str(item.get("id") or "").casefold() == needle:
            return str(item.get("name") or item["id"])

    # Fall back to the connector id: pick the default install, else the only one.
    by_connector = [
        item
        for item in items
        if str(item.get("connector_id") or item.get("app_id") or "").casefold()
        == needle
    ]
    if by_connector:
        preferred = next(
            (item for item in by_connector if item.get("is_default")), by_connector[0]
        )
        name = str(preferred.get("name") or preferred.get("id") or "")
        if len(by_connector) > 1:
            typer.echo(
                f"Connector '{selector}' has {len(by_connector)} installs; using "
                f"'{name}'. Pass an auth-config name to choose another.",
                err=True,
            )
        return name

    raise typer.BadParameter(
        f"No connector install matches '{selector}'. Installed: "
        f"{_describe_auth_configs(items)}. Pass an auth-config name or a connector id.",
        param_hint="AUTH_CONFIG",
    )


def _looks_like_auth_config(client: Any, value: str) -> bool:
    """True when `value` names an installed auth config or connector — used to
    tell a leading auth-config positional apart from a query/operation that was
    passed where the positional used to sit."""
    items = _auth_config_items(client)
    if items is None:
        # Couldn't ask — keep the historical reading (leading positional is the
        # auth config) so nothing that worked before starts being misread.
        return True
    if not items:
        # Nothing installed: a lone positional can't be an install, so read it as
        # the query/operation. Treating it as the target built URLs like
        # `/connectors/send email/operations` and 404'd.
        return False
    needle = value.strip().casefold()
    for item in items:
        if needle in {
            str(item.get("name") or "").casefold(),
            str(item.get("id") or "").casefold(),
            str(item.get("connector_id") or item.get("app_id") or "").casefold(),
        }:
            return True
    return False


def _split_target_and_rest(
    client: Any, first: str | None, second: str | None, *, option: str | None
) -> tuple[str | None, str | None]:
    """Disambiguate the legacy `<auth-config> <text>` positional pair.

    `lemma connectors operations search "send email"` used to bind the query to
    the auth-config positional and 404 — the auto-discovery the help advertised
    could never fire, because the slot was full. Resolve it by meaning, not
    position: a first positional that names a real install is the target, and
    anything else is the query/operation.
    """
    if option is not None:
        # An explicit --auth-config wins; both positionals are then content.
        return option, first if second is None else second
    if first is None:
        return None, second
    if second is not None:
        return first, second
    return (first, None) if _looks_like_auth_config(client, first) else (None, first)


def _strip_body_fields(obj: Any) -> Any:
    """Recursively remove keys whose values are large HTML blobs (>500 chars containing HTML tags)."""
    if isinstance(obj, dict):
        return {
            k: _strip_body_fields(v)
            for k, v in obj.items()
            if not (
                isinstance(v, str)
                and len(v) > 500
                and any(
                    tag in v.lower() for tag in ("<html", "<div", "<table", "<body")
                )
            )
        }
    if isinstance(obj, list):
        return [_strip_body_fields(item) for item in obj]
    return obj


def _connectors(client):  # type: ignore[no-untyped-def]
    return client.connectors


def _list_connectors(client, *, limit: int):  # type: ignore[no-untyped-def]
    api = _connectors(client)
    if hasattr(api, "apps"):
        return api.apps.list(limit=limit)
    return api.list_connectors(limit=limit)


def _list_accounts(client, state, *, connector: str | None, limit: int):  # type: ignore[no-untyped-def]
    api = _connectors(client)
    if hasattr(api, "accounts"):
        return api.accounts.list(app=connector, limit=limit)
    return api.list_accounts(
        organization_id=org_for(client, state),
        connector_id=connector,
        limit=limit,
    )


def _list_triggers(  # type: ignore[no-untyped-def]
    client,
    state,
    *,
    auth_config: str | None,
    search: str | None,
    limit: int,
):
    api = _connectors(client)
    resolved = _resolve_auth_config(client, auth_config)
    if hasattr(api, "triggers"):
        return api.triggers.list(resolved, search=search, limit=limit)
    return api.list_connector_triggers(
        organization_id=org_for(client, state),
        auth_config_name=resolved,
        search=search,
        limit=limit,
    )


def _get_trigger(client, state, *, auth_config: str | None, trigger: str):  # type: ignore[no-untyped-def]
    api = _connectors(client)
    resolved = _resolve_auth_config(client, auth_config)
    if hasattr(api, "triggers"):
        return api.triggers.get(resolved, trigger)
    return api.get_connector_trigger(
        organization_id=org_for(client, state),
        auth_config_name=resolved,
        trigger_name=trigger,
    )


@app.command("list")
def list_connectors(
    ctx: typer.Context,
    limit: int = typer.Option(100, "--limit"),
) -> None:
    """List available connectors."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, _s: _list_connectors(client, limit=limit),
    )
    if result is not None:
        emit(state, result)


@app.command("get")
def get_connector(
    ctx: typer.Context,
    connector: str = typer.Argument(...),
) -> None:
    """Show a connector."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, _s: (
            client.connectors.apps.get(connector)
            if hasattr(client.connectors, "apps")
            else client.connectors.get_connector(connector)
        ),
    )
    if result is not None:
        emit(state, result)


@accounts_app.command("list")
def list_accounts(
    ctx: typer.Context,
    connector: str | None = typer.Option(
        None,
        "--connector",
        "--app",
        help="Filter by connector id/name.",
    ),
    limit: int = typer.Option(100, "--limit"),
) -> None:
    """List connected accounts."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: _list_accounts(
            client,
            s,
            connector=connector,
            limit=limit,
        ),
    )
    if result is not None:
        emit(state, result)


@accounts_app.command("get")
def get_account(
    ctx: typer.Context,
    account: str = typer.Argument(...),
) -> None:
    """Show a connected account."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, _s: client.connectors.accounts.get(account),
    )
    if result is not None:
        emit(state, result)


@accounts_app.command("delete")
def delete_account(
    ctx: typer.Context,
    account: str = typer.Argument(...),
    yes: bool = typer.Option(False, "--yes", "-y"),
) -> None:
    """Delete a connected account."""
    state = state_from_ctx(ctx)
    confirm_destructive(f"Delete account {account}?", yes)
    result = run_with_client(
        ctx,
        lambda client, _s: client.connectors.accounts.delete(account),
    )
    emit(state, result if result is not None else {"ok": True})


@accounts_app.command("create")
def create_account(
    ctx: typer.Context,
    credentials_json: str | None = typer.Option(
        None, "--data", "-d", "--credentials-json", help="Credentials JSON payload."
    ),
    credentials_file: Path | None = typer.Option(
        None,
        "--credentials-file",
        "--file",
        exists=True,
        dir_okay=False,
        readable=True,
    ),
    auth_config: str | None = typer.Option(
        None,
        "--auth-config",
        "--auth-config-name",
        help="Auth config name to connect.",
    ),
    auth_config_id: str | None = typer.Option(None, "--auth-config-id"),
    provider_account_id: str | None = typer.Option(None, "--provider-account-id"),
    email: str | None = typer.Option(None, "--email"),
    preferences_json: str | None = typer.Option(None, "--preferences-json"),
    preferences_file: Path | None = typer.Option(
        None,
        "--preferences-file",
        exists=True,
        dir_okay=False,
        readable=True,
    ),
    allowed_scope: list[str] | None = typer.Option(
        None,
        "--allowed-scope",
        help="Allowed scope. Repeat for multiple scopes.",
    ),
) -> None:
    """Connect an account with credentials."""
    if bool(auth_config) == bool(auth_config_id):
        raise typer.BadParameter(
            "Use exactly one: --auth-config or --auth-config-id",
        )
    credentials = read_json(credentials_json, credentials_file, required=True)
    preferences = read_json(preferences_json, preferences_file, required=False) or None
    request_data = {
        "credentials": credentials,
        "provider_account_id": provider_account_id,
        "email": email,
        "preferences": preferences,
        "allowed_scopes": allowed_scope or None,
    }
    if auth_config:
        request_data["auth_config_name"] = auth_config
    if auth_config_id:
        request_data["auth_config_id"] = auth_config_id
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: (
            client.connectors.accounts.create(
                auth_config or auth_config_id or "",
                build_request(AccountCreateSchema, request_data, context="account"),
            )
            if hasattr(client.connectors, "accounts")
            else client.connectors.create_account(
                organization_id=org_for(client, s),
                auth_config_name=auth_config,
                auth_config_id=auth_config_id,
                credentials=credentials,
                provider_account_id=provider_account_id,
                email=email,
                preferences=preferences,
                allowed_scopes=allowed_scope or None,
            )
        ),
    )
    if result is not None:
        emit(state, result)


@auth_configs_app.command("list")
def list_auth_configs(
    ctx: typer.Context,
    limit: int = typer.Option(100, "--limit"),
) -> None:
    """List auth configs."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, _s: client.connectors.auth_configs.list(limit=limit),
    )
    if result is not None:
        emit(state, result)


@auth_configs_app.command("get")
def get_auth_config(
    ctx: typer.Context,
    auth_config: str = typer.Argument(...),
) -> None:
    """Show an auth config."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, _s: client.connectors.auth_configs.get(auth_config),
    )
    if result is not None:
        emit(state, result)


@auth_configs_app.command("create")
def create_auth_config(
    ctx: typer.Context,
    connector: str = typer.Argument(...),
    name: str | None = typer.Option(None, "--name"),
    kind: str | None = typer.Option(
        None,
        "--kind",
        help="Which of the connector's kinds to install. Optional when it offers one.",
    ),
    config_source: str = typer.Option("SYSTEM_DEFAULT", "--config-source"),
    credential_json: str | None = typer.Option(
        None, "--data", "-d", "--config-json", help="Install config JSON payload."
    ),
    credential_file: Path | None = typer.Option(
        None,
        "--connector-config-file",
        "--file",
        exists=True,
        dir_okay=False,
        readable=True,
    ),
) -> None:
    """Create an auth config for a connector."""
    credential_config = (
        read_json(credential_json, credential_file, required=False) or None
    )
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: (
            client.connectors.auth_configs.create(
                AuthConfigCreateSchema.from_dict(
                    {
                        "connector_id": connector,
                        "name": name,
                        "kind": kind,
                        "config_source": config_source,
                        "config": credential_config,
                    }
                )
            )
            if hasattr(client.connectors, "auth_configs")
            else client.connectors.create_auth_config(
                organization_id=org_for(client, s),
                connector_id=connector,
                name=name,
                kind=kind,
                config_source=config_source,
                config=credential_config,
            )
        ),
    )
    if result is not None:
        emit(state, result)


@auth_configs_app.command("update")
def update_auth_config(
    ctx: typer.Context,
    auth_config: str = typer.Argument(...),
    name: str | None = typer.Option(None, "--name", help="Rename this install."),
    status: str | None = typer.Option(None, "--status", help="ACTIVE or DISABLED."),
    is_default: bool | None = typer.Option(
        None,
        "--default/--no-default",
        help="Make this the install a bare connector id resolves to.",
    ),
    config_json: str | None = typer.Option(
        None, "--data", "-d", "--config-json", help="Replacement config JSON payload."
    ),
    config_file: Path | None = typer.Option(
        None,
        "--connector-config-file",
        "--file",
        exists=True,
        dir_okay=False,
        readable=True,
    ),
) -> None:
    """Update an auth config in place.

    Use this to rotate an MCP server URL or an OAuth app: deleting and
    recreating the install cascades away every account connected to it, while
    this keeps them. Accounts whose credentials the change invalidates are
    marked for reconnect, and the response says how many.
    """
    from lemma_sdk.openapi_client.models.auth_config_update_schema import (
        AuthConfigUpdateSchema,
    )

    config = read_json(config_json, config_file, required=False) or None
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, _s: client.connectors.auth_configs.update(
            auth_config,
            AuthConfigUpdateSchema.from_dict(
                {
                    "name": name,
                    "status": status,
                    "is_default": is_default,
                    "config": config,
                }
            ),
        ),
    )
    if result is not None:
        emit(state, result)


@auth_configs_app.command("delete")
def delete_auth_config(
    ctx: typer.Context,
    auth_config: str = typer.Argument(...),
    yes: bool = typer.Option(False, "--yes", "-y"),
) -> None:
    """Delete an auth config."""
    state = state_from_ctx(ctx)
    confirm_destructive(f"Delete auth config {auth_config}?", yes)
    result = run_with_client(
        ctx,
        lambda client, _s: client.connectors.auth_configs.delete(auth_config),
    )
    emit(state, result if result is not None else {"ok": True})


@auth_configs_app.command("refresh-operations")
def refresh_auth_config_operations(
    ctx: typer.Context,
    auth_config: str = typer.Argument(...),
) -> None:
    """Re-discover the operations of an MCP or OpenAPI auth config.

    Run this after the remote server's tools change, or to recover an install
    whose first discovery failed -- deleting and recreating would disconnect
    every account attached to it.
    """
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, _s: client.connectors.auth_configs.refresh_operations(
            auth_config
        ),
    )
    emit(state, result if result is not None else {"ok": True})


def _key_value_pairs(pairs: list[str], *, option: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or not key.strip():
            raise typer.BadParameter(
                f"expected KEY=VALUE, got {pair!r}", param_hint=option
            )
        values[key.strip()] = value
    return values


@connect_requests_app.command("create")
def create_connect_request(
    ctx: typer.Context,
    connector: str = typer.Argument(...),
    auth_config_id: str | None = typer.Option(None, "--auth-config-id"),
    field: list[str] = typer.Option(
        [],
        "--field",
        help=(
            "A per-connection value as KEY=VALUE, repeatable -- e.g. "
            "--field subdomain=acme for a Shopify store."
        ),
    ),
) -> None:
    """Start an account connect request."""
    state = state_from_ctx(ctx)
    connection_fields = _key_value_pairs(field, option="--field")
    result = run_with_client(
        ctx,
        lambda client, s: (
            client.connectors.connect_request(
                connector,
                auth_config_id=auth_config_id,
                **(
                    {"connection_fields": connection_fields}
                    if connection_fields
                    else {}
                ),
            )
            if hasattr(client.connectors, "connect_request")
            else client.connectors.create_connect_request(
                connector,
                organization_id=org_for(client, s),
                auth_config_id=auth_config_id,
            )
        ),
    )
    if result is not None:
        emit(state, result)


def _search_operations(
    client: Any, state: Any, auth_config: str, query: str | None, limit: int
) -> Any:
    if hasattr(client.connectors, "operations"):
        return client.connectors.operations.search(
            auth_config, query=query, limit=limit
        )
    return client.connectors.search_operations(
        auth_config,
        organization_id=org_for(client, state),
        query=query,
        limit=limit,
    )


def _operation_batch(
    client: Any, state: Any, auth_config: str, names: list[str]
) -> Any:
    if hasattr(client.connectors, "operations"):
        return client.connectors.operations.batch(auth_config, names)
    return client.connectors.get_operation_details_batch(
        auth_config,
        organization_id=org_for(client, state),
        operation_names=names,
    )


def _with_input_schemas(client: Any, state: Any, auth_config: str, result: Any) -> Any:
    """Fold each search hit's input schema into the search result.

    Without this, every execution costs three round trips — search to learn the
    id, `get` to learn the payload shape, then execute. The schemas come from one
    extra batch call, so a short result list carries everything needed to run the
    operation.
    """
    payload = to_plain(result)
    items = payload.get("items") if isinstance(payload, dict) else None
    if not items:
        return result
    names = [str(item.get("name")) for item in items if item.get("name")]
    if not names:
        return result
    try:
        details = to_plain(_operation_batch(client, state, auth_config, names))
    except Exception:  # noqa: BLE001 — schemas are a bonus, never the point
        return result
    by_name = {
        str(detail.get("name")): detail
        for detail in (details.get("items") or [])
        if isinstance(detail, dict)
    }
    enriched = [
        {
            **item,
            **(
                {"input_schema": by_name[str(item.get("name"))].get("input_schema")}
                if str(item.get("name")) in by_name
                else {}
            ),
        }
        for item in items
    ]
    return {**payload, "items": enriched}


def _search_every_install(
    client: Any, state: Any, query: str | None, limit: int
) -> Any:
    """Search operations across EVERY installed connector, best matches first.

    Naming a connector is a round trip the caller often can't make: "which
    operation sends an email?" is answerable without knowing the install is
    called `workspace-gmail`. Each hit carries the `auth_config` to pass to
    `execute`/`run`, so the answer is directly actionable.

    ONE request. This used to fan out client-side — one call per install, ten on
    a real org — which just moved the cost from the caller's step count into the
    network. The server does the fan-out now, bounded and concurrent.
    """
    return client.connectors.operations.search_all(query, limit=limit)


@operations_app.command("search")
def search_operations(
    ctx: typer.Context,
    first: Optional[str] = typer.Argument(
        None,
        metavar="[AUTH_CONFIG] [QUERY]",
        help="Auth config/connector, or the search text when only one is given.",
    ),
    search_text: str | None = typer.Argument(None, hidden=True),
    auth_config_opt: str | None = typer.Option(
        None,
        "--auth-config",
        "-c",
        help="Auth config name or connector id. Omit to search every installed connector.",
    ),
    query: str | None = typer.Option(None, "--query", "-q"),
    limit: int = typer.Option(10, "--limit"),
    with_schema: bool | None = typer.Option(
        None,
        "--with-schema/--no-schema",
        help="Include each hit's input schema (default: on for <= 5 results).",
    ),
) -> None:
    """Search operation names and descriptions by intent.

    `lemma connectors operations search "send email"` searches EVERY installed
    connector and labels each hit with the `auth_config` to pass on — you don't
    have to know which connector provides what before you can look. Name a
    connector to scope it (and to make it a single request). Results carry their
    input schema by default when the list is short, so the next step is
    `execute`, not another lookup.
    """

    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        target, text = _split_target_and_rest(
            client, first, search_text, option=auth_config_opt
        )
        text = query or text
        include = with_schema if with_schema is not None else limit <= 5
        if target is None:
            # No connector named: one org-wide request. Schemas are skipped —
            # they are per-install and the hits span installs; `operations get`
            # or `connectors run` fetches the one you settle on.
            return _search_every_install(client, s, text, limit)
        resolved = _resolve_auth_config(client, target)
        result = _search_operations(client, s, resolved, text, limit)
        return _with_input_schemas(client, s, resolved, result) if include else result

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@operations_app.command("list")
def list_operations(
    ctx: typer.Context,
    auth_config: Optional[str] = typer.Argument(
        None,
        help="Auth config name or connector id. Auto-discovered when only one is installed.",
    ),
    auth_config_opt: str | None = typer.Option(
        None, "--auth-config", "-c", help="Same as the positional."
    ),
    query: str | None = typer.Option(None, "--query", "-q"),
    limit: int = typer.Option(100, "--limit"),
) -> None:
    """List operation names and descriptions for an installed connector."""

    search_operations(
        ctx,
        first=auth_config,
        search_text=None,
        auth_config_opt=auth_config_opt,
        query=query,
        limit=limit,
        with_schema=False,
    )


@operations_app.command("details")
def operation_details(
    ctx: typer.Context,
    auth_config: Optional[str] = typer.Argument(
        None,
        help="Auth config name or connector id. Auto-discovered when only one is installed.",
    ),
    operations: list[str] | None = typer.Argument(
        None,
        help="Operation names. Omit to fetch details for every operation.",
    ),
    auth_config_opt: str | None = typer.Option(
        None, "--auth-config", "-c", help="Same as the positional."
    ),
) -> None:
    """Show operation details (input/output schemas) for one or more operations."""
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        # A lone positional that isn't an install is an operation name, not the
        # auth config — same rule as `search`.
        names = list(operations or [])
        target = auth_config_opt or auth_config
        if (
            auth_config_opt is None
            and auth_config is not None
            and not _looks_like_auth_config(client, auth_config)
        ):
            names.insert(0, auth_config)
            target = None
        return _operation_batch(client, s, _resolve_auth_config(client, target), names)

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@operations_app.command("get")
def get_operation(
    ctx: typer.Context,
    first: str = typer.Argument(
        ...,
        metavar="[AUTH_CONFIG] OPERATION",
        help="Auth config/connector, or the operation name when only one is given.",
    ),
    operation: Optional[str] = typer.Argument(None, hidden=True),
    auth_config_opt: str | None = typer.Option(
        None, "--auth-config", "-c", help="Auth config name or connector id."
    ),
) -> None:
    """Show one connector operation, including its input schema.

    The auth config is auto-discovered when only one connector is installed, the
    same as its sibling commands — it used to be the one operations command that
    demanded it explicitly.
    """
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        target, name = _split_target_and_rest(
            client, first, operation, option=auth_config_opt
        )
        if not name:
            raise typer.BadParameter("Give an operation name.", param_hint="OPERATION")
        resolved = _resolve_auth_config(client, target)
        if hasattr(client.connectors, "operations"):
            return client.connectors.operations.get(resolved, name)
        return client.connectors.get_operation_details(
            resolved, name, organization_id=org_for(client, s)
        )

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


_ATTACH_HELP = (
    "Attach a file to an argument, as FIELD=PATH (repeatable; repeat a FIELD "
    "for a list). A pod path such as /me/q3.pdf is read server-side; "
    "@./local.pdf is uploaded to /me/connector-uploads/ first. FIELD may be "
    "dotted, e.g. body.file."
)


def _attach_files(client: Any, state: Any, body: dict, attach: list[str]) -> dict:
    """Put each ``--attach FIELD=PATH`` into ``body`` as a file reference.

    A connector file argument takes a reference the server reads with the
    caller's own access -- ``{"pod_path": ...}`` -- so a local file goes into
    the pod first. ``@`` marks a local path the way curl does, because an
    absolute local path and a pod path otherwise look the same.
    """
    if not attach:
        return body
    body = dict(body)
    seen: dict[str, list[dict]] = {}
    for spec in attach:
        field, sep, target = spec.partition("=")
        if not sep or not field.strip() or not target.strip():
            raise typer.BadParameter(
                f"expected FIELD=PATH, got {spec!r}", param_hint="--attach"
            )
        seen.setdefault(field.strip(), []).append(
            _file_reference(client, state, target.strip())
        )
    for field, refs in seen.items():
        *parents, leaf = field.split(".")
        target_dict = body
        for key in parents:
            nested = target_dict.get(key)
            target_dict[key] = dict(nested) if isinstance(nested, dict) else {}
            target_dict = target_dict[key]
        target_dict[leaf] = refs[0] if len(refs) == 1 else refs
    return body


def _file_reference(client: Any, state: Any, target: str) -> dict:
    if not target.startswith("@"):
        return {"pod_path": target}
    local = Path(target[1:]).expanduser()
    if not local.is_file():
        raise typer.BadParameter(f"no such local file: {local}", param_hint="--attach")
    from datetime import datetime, timezone

    from ..sdk import pod_client

    day = datetime.now(timezone.utc).date().isoformat()

    uploaded = to_plain(
        pod_client(client, state).files.upload(
            local,
            directory_path=f"/me/connector-uploads/{day}",
            search_enabled=False,
        )
    )
    return {"pod_path": str(uploaded.get("path") or f"/me/{local.name}")}


def _pod_connectors(client: Any, state: Any, pod: str | None = None) -> Any:
    """The selected pod's connectors: what operations run through.

    A pod connector names one of the organization's installations under a
    pod-local slug and decides which account a call runs as -- the caller's own
    (per-member) or the one its owner shared (shared). So a call names the slug
    and nothing else.
    """
    from ..sdk import pod_client

    return pod_client(client, state, pod).connectors


_POD_OPTION = typer.Option(None, "--pod", help="The pod; defaults to the selected one.")


def _use_pod(state: Any, pod: str | None) -> None:
    """Make ``--pod`` on this command the pod everything below it reaches,
    exactly as the global ``lemma --pod`` does."""
    if pod:
        state.config.setdefault("_runtime", {})["pod"] = pod


def _resolve_account(client: Any, state: Any, account: str | None) -> str | None:
    """Accept an account id OR the email it was connected with (deprecated path).

    Only a value that looks like an email triggers the lookup -- anything else
    is passed through as an id, so this never intercepts an identifier scheme it
    doesn't recognize.
    """
    if not account or "@" not in account:
        return account
    needle = account.strip().casefold()
    for item in list_items(_list_accounts(client, state, connector=None, limit=200)):
        if str(item.get("email") or "").casefold() == needle:
            return str(item.get("id"))
    raise typer.BadParameter(
        f"No connected account matches '{account}'. See `lemma connectors overview`.",
        param_hint="--account",
    )


def _names_pod_files(value: Any) -> bool:
    if isinstance(value, dict):
        if "pod_path" in value or "file_id" in value:
            return True
        return any(_names_pod_files(item) for item in value.values())
    if isinstance(value, list):
        return any(_names_pod_files(item) for item in value)
    return False


def _pod_for_files(client: Any, state: Any, body: dict) -> str | None:
    """The selected pod, when a deprecated org-level call reads or writes files.

    Sent only when a file is involved, exactly as before pod connectors, so
    every other deprecated call is the call it always was.
    """
    if not (_names_pod_files(body) or body.get("output_path")):
        return None
    from ..context import selected_pod
    from ..sdk import _ensure_pod_uuid

    pod = selected_pod(state, required=False)
    return _ensure_pod_uuid(client, state, pod) if pod else None


#: What every deprecated connector flag says to use instead.
_USE_POD_CONNECTOR = (
    "name the pod connector by slug instead (`lemma connectors pod-list`); "
    "it decides the account"
)


def _execute_operation(
    client: Any,
    state: Any,
    *,
    connector: str,
    operation: str,
    payload: dict,
    attach: list[str] | None = None,
    account: str | None = None,
    auth_config: str | None = None,
) -> Any:
    """Run an operation: through the pod connector, or the deprecated way.

    ``account`` (``--account``, or ``account_id`` in the data) and
    ``auth_config`` (``--auth-config``) are the shapes from before pod
    connectors. Either one sends the call to the deprecated org-level route,
    which the server still serves, with ``connector`` read as an installation.
    """
    data_account = payload.get("account_id")
    if data_account is not None and not account:
        account = str(data_account)
    body = _attach_files(client, state, payload.get("payload", payload), attach or [])
    if account is None and auth_config is None:
        return _pod_connectors(client, state).execute(connector, operation, body)
    return client.connectors.operations.execute(
        auth_config or _resolve_auth_config(client, connector),
        operation,
        body,
        account_id=_resolve_account(client, state, account),
        # An installation run with no account names the selected pod, so the
        # server declares it there as the caller's own connector on this first
        # use; with no pod it runs on their own account outside any.
        pod_id=(
            _selected_pod_id(client, state)
            if account is None
            else _pod_for_files(client, state, body)
        ),
    )


def _selected_pod_id(client: Any, state: Any) -> str | None:
    from ..context import selected_pod
    from ..sdk import _ensure_pod_uuid

    pod = selected_pod(state, required=False)
    return _ensure_pod_uuid(client, state, pod) if pod else None


def _warn_legacy_flags(
    payload: dict, *, account: str | None, auth_config: str | None
) -> None:
    uses = [
        use
        for use, given in (
            ("--auth-config", auth_config),
            ("--account", account),
            ("account_id in --data", "account_id" in payload),
        )
        if given
    ]
    if uses:
        warn_deprecated(" and ".join(uses), _USE_POD_CONNECTOR)


def _pod_selected(state: Any) -> bool:
    from ..context import selected_pod

    return selected_pod(state, required=False) is not None


def _installation_named(client: Any, connector: str, *, confirmed: bool) -> str | None:
    """The installation CONNECTOR names, for a call no pod connector can take.

    Before pod connectors, CONNECTOR was an installation and the call ran on the
    caller's own account. That still works, through the deprecated org-level
    route: with no pod selected, or when the selected pod declares no connector
    by that slug. ``confirmed`` asks for a real match in the installs list --
    used when a pod's own "no such connector" error is the alternative, which
    is more useful than a guess the server would 404 on.
    """
    if confirmed and _auth_config_items(client) is None:
        return None
    if not _looks_like_auth_config(client, connector):
        return None
    name = _resolve_auth_config(client, connector)
    warn_deprecated(
        f"running installation '{name}' rather than a pod connector",
        _USE_POD_CONNECTOR,
    )
    return name


@operations_app.command("execute")
def execute_operation(
    ctx: typer.Context,
    connector: str = typer.Argument(
        ...,
        metavar="CONNECTOR",
        help="The pod connector's slug (gmail, support-inbox).",
    ),
    operation: Optional[str] = typer.Argument(
        None, metavar="OPERATION", help="Operation name."
    ),
    json_payload: str | None = typer.Option(
        None, "--data", "-d", help="Raw JSON payload (`-` reads stdin)."
    ),
    file: Path | None = typer.Option(
        None,
        "--file",
        "-f",
        exists=True,
        dir_okay=False,
        readable=True,
    ),
    metadata_only: bool = typer.Option(
        False,
        "--metadata-only",
        help="Strip large HTML body fields from the response.",
    ),
    attach: list[str] = typer.Option([], "--attach", help=_ATTACH_HELP),
    # Deprecated: the installation and account, as named before pod connectors.
    # Hidden, still served, and warned about.
    auth_config_opt: str | None = typer.Option(
        None, "--auth-config", "-c", hidden=True
    ),
    account: str | None = typer.Option(None, "--account", "--account-id", hidden=True),
    pod: str | None = _POD_OPTION,
) -> None:
    """Execute an operation through one of the selected pod's connectors.

    The payload goes under a top-level `payload` key, but a bare object is
    accepted too. Operations that take no input need no `--data` at all. The
    account it runs as is the connector's decision: yours for a per-member
    connector, the shared one for a shared connector.
    """
    # Not required: plenty of operations take no input, and demanding `-d '{}'`
    # for those was pure ceremony.
    payload = read_json(json_payload, file, required=False)
    state = state_from_ctx(ctx)
    auth_config: str | None = None
    if auth_config_opt is not None:
        # `-c INSTALL OPERATION` took one positional; `-c INSTALL X OPERATION`
        # let the second win, as it always did.
        auth_config = auth_config_opt
        operation = operation or connector
    if not operation:
        raise typer.BadParameter("Give an operation name.", param_hint="OPERATION")
    _warn_legacy_flags(payload, account=account, auth_config=auth_config)

    def run(client, s):  # type: ignore[no-untyped-def]
        from lemma_sdk.errors import LemmaAPIError

        _use_pod(s, pod)
        resolved = _resolve_auth_config(client, auth_config) if auth_config else None
        pod_route = resolved is None and account is None and "account_id" not in payload
        if pod_route and not _pod_selected(s):
            resolved = _installation_named(client, connector, confirmed=False)
            pod_route = resolved is None

        def execute(install: str | None) -> Any:
            return _execute_operation(
                client,
                s,
                connector=connector,
                operation=operation,
                payload=payload,
                attach=attach,
                account=account,
                auth_config=install,
            )

        try:
            return execute(resolved)
        except LemmaAPIError as exc:
            if not pod_route or exc.code != "POD_CONNECTOR_NOT_FOUND":
                raise
            # Rejected before anything ran: the pod has no such slug.
            fallback = _installation_named(client, connector, confirmed=True)
            if fallback is None:
                raise
            return execute(fallback)

    result = run_with_client(ctx, run)
    if result is not None:
        if metadata_only:
            result = _strip_body_fields(to_plain(result))
        # Pretty output now renders structured results compact-complete (long body
        # fields fold; pass --full to expand, or --output json to pipe/save).
        emit(state, result)


@triggers_app.command("list")
def list_triggers(
    ctx: typer.Context,
    auth_config: Optional[str] = typer.Argument(
        None,
        help="Auth config name. Auto-discovered when only one exists.",
    ),
    search: str | None = typer.Option(
        None,
        "--query",
        "-q",
        "--search",
        help="Search trigger descriptions.",
    ),
    limit: int = typer.Option(100, "--limit"),
) -> None:
    """List connector triggers for an org auth config.

    Only triggers for the auth config's kind are returned (a composio auth
    config returns only COMPOSIO triggers, a LEMMA auth config only LEMMA).
    """

    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: _list_triggers(
            client,
            s,
            auth_config=auth_config,
            search=search,
            limit=limit,
        ),
    )
    if result is not None:
        emit(state, result)


@triggers_app.command("get")
def get_trigger(
    ctx: typer.Context,
    auth_config: str = typer.Argument(..., help="Auth config name."),
    trigger: str = typer.Argument(..., help="Connector trigger id or event type."),
) -> None:
    """Show one connector trigger for an org auth config."""

    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: _get_trigger(
            client, s, auth_config=auth_config, trigger=trigger
        ),
    )
    if result is not None:
        emit(state, result)


def _account_label(account: dict) -> str:
    who = (
        account.get("email")
        or account.get("provider_account_id")
        or account.get("id")
        or "?"
    )
    status = account.get("status")
    return f"{who} ({status})" if status else str(who)


def _build_overview_rows(configs: list, accounts: list) -> list[dict]:
    """One row per auth config: the app, the name to pass, kind, and accounts."""
    rows: list[dict] = []
    for cfg in configs:
        cfg_id = cfg.get("id")
        app_id = cfg.get("connector_id") or cfg.get("app_id") or ""
        matched = [
            a
            for a in accounts
            if a.get("auth_config_id") == cfg_id
            or (not a.get("auth_config_id") and a.get("connector_id") == app_id)
        ]
        rows.append(
            {
                "app": app_id,
                "auth_config": cfg.get("name") or str(cfg_id or ""),
                "kind": cfg.get("kind") or "",
                "status": cfg.get("status") or "",
                "accounts": ", ".join(_account_label(a) for a in matched) or "(none)",
            }
        )
    return rows


def _render_overview(rows: list[dict]) -> None:
    from rich import box
    from rich.table import Table

    if not rows:
        console.print(
            "[dim]No connectors configured. Install one with "
            "`lemma connectors auth-configs create <app>`.[/dim]"
        )
        return
    view = Table(title="Connectors", box=box.SIMPLE_HEAVY)
    view.add_column("App")
    view.add_column("Auth Config")
    view.add_column("Kind")
    view.add_column("Status")
    view.add_column("Accounts", overflow="fold")
    for row in sorted(rows, key=lambda r: (r["app"], r["kind"])):
        view.add_row(
            *(
                escape(str(row[key]))
                for key in ("app", "auth_config", "kind", "status", "accounts")
            )
        )
    console.print(view)
    console.print(
        "[dim]Pass the Auth Config name to operations/triggers, e.g. "
        '`lemma connectors operations search <auth-config> "<query>"`.[/dim]'
    )


# Verbs that make an operation change something on the other side. Ranked search
# is lexical, so "list recent emails" happily matches ADD_LABEL_TO_EMAIL — and
# picking that silently is the difference between reading a mailbox and editing
# it. Used to bias resolution and to gate execution of an inferred write.
_MUTATING_OP_TOKENS = frozenset(
    {
        "add",
        "append",
        "archive",
        "assign",
        "cancel",
        "create",
        "delete",
        "disable",
        "draft",
        "enable",
        "forward",
        "insert",
        "invite",
        "label",
        "modify",
        "move",
        "patch",
        "post",
        "publish",
        "put",
        "remove",
        "rename",
        "reply",
        "send",
        "set",
        "share",
        "star",
        "trash",
        "unarchive",
        "update",
        "upload",
        "upsert",
        "write",
    }
)
_READ_INTENT_TOKENS = frozenset(
    {
        "browse",
        "check",
        "download",
        "fetch",
        "find",
        "get",
        "inspect",
        "list",
        "load",
        "look",
        "read",
        "recent",
        "retrieve",
        "review",
        "search",
        "see",
        "show",
        "summarize",
        "summarise",
        "view",
    }
)


def _op_tokens(name: str) -> set[str]:
    return {part for part in name.lower().replace("-", "_").split("_") if part}


def _is_mutating_operation(name: str) -> bool:
    return bool(_op_tokens(name) & _MUTATING_OP_TOKENS)


def _is_read_intent(text: str) -> bool:
    words = {word.strip(".,!?\"'").lower() for word in text.split()}
    return bool(words & _READ_INTENT_TOKENS) and not (words & _MUTATING_OP_TOKENS)


def _required_input_fields(input_schema: Any) -> list[str]:
    if not isinstance(input_schema, dict):
        return []
    required = input_schema.get("required")
    return [str(field) for field in required] if isinstance(required, list) else []


def _pod_connector_slugs(pod_connectors: Any) -> list[str]:
    try:
        listed = list_items(to_plain(pod_connectors.pod_connectors()))
    except Exception:  # noqa: BLE001 -- only decorates an error already raised
        return []
    return [str(item.get("slug")) for item in listed if item.get("slug")]


class _InstallationOperations:
    """An installation's operations, shaped like a pod connector's.

    What `run --account` (deprecated) resolves against: the org-level
    installation named the way it was before pod connectors, so the resolver
    below serves both without knowing which it has.
    """

    def __init__(self, client: Any, state: Any) -> None:
        self._client = client
        self._state = state

    def pod_connectors(self) -> Any:
        return {"items": [{"slug": name} for name in _install_names(self._client)]}

    def pod_operation(self, auth_config: str, name: str) -> Any:
        from lemma_sdk.errors import LemmaNotFoundError

        try:
            detail = to_plain(
                _operation_batch(self._client, self._state, auth_config, [name])
            )
        except Exception:  # noqa: BLE001 -- an unknown id just means "search instead"
            detail = {}
        items = detail.get("items") or []
        if not items:
            raise LemmaNotFoundError(404, f"No operation '{name}' on {auth_config}.")
        return items[0]

    def pod_operations(self, auth_config: str, query: str, *, limit: int) -> Any:
        return _search_operations(self._client, self._state, auth_config, query, limit)


def _install_names(client: Any) -> list[str]:
    return [
        str(item.get("name"))
        for item in _auth_config_items(client) or []
        if item.get("name")
    ]


class _PodConnectorNotFound(typer.BadParameter):
    """The selected pod declares no connector by the slug given."""


def _resolve_operation(
    pod_connectors: Any, connector: str, selector: str
) -> tuple[dict[str, Any], bool]:
    """Turn an operation id OR a plain-English intent into one concrete operation.

    Tries an exact operation id on the pod connector first, then falls back to
    ranked search. Returns ``(detail, inferred)`` — the operation's detail dict,
    so the caller already holds the input schema, plus whether the name was
    *guessed* from natural language rather than given.

    Ranked search is lexical, so a read intent can match a write operation:
    "list recent emails" ranked ADD_LABEL_TO_EMAIL above FETCH_EMAILS. A read
    intent therefore prefers the best NON-mutating hit, and anything inferred
    stays flagged so the caller can refuse to run a write nobody asked for.
    """
    from lemma_sdk.errors import LemmaAPIError

    try:
        return dict(to_plain(pod_connectors.pod_operation(connector, selector))), False
    except LemmaAPIError as exc:
        if exc.code == "POD_CONNECTOR_NOT_FOUND":
            declared = ", ".join(_pod_connector_slugs(pod_connectors)) or "none"
            raise _PodConnectorNotFound(
                f"This pod has no connector '{connector}'. It declares: {declared}.",
                param_hint="CONNECTOR",
            ) from None
        if exc.status_code != 404:
            raise

    hits = (
        list_items(
            to_plain(pod_connectors.pod_operations(connector, selector, limit=5))
        )
        or []
    )
    if not hits:
        raise typer.BadParameter(
            f"No operation on '{connector}' matches '{selector}'. Browse them "
            f"with `lemma connectors pod-operations {connector}`.",
            param_hint="OPERATION",
        )
    chosen = hits[0]
    if _is_read_intent(selector):
        chosen = next(
            (
                hit
                for hit in hits
                if not _is_mutating_operation(str(hit.get("name") or ""))
            ),
            hits[0],
        )
    best = str(chosen.get("name"))
    others = ", ".join(
        str(hit.get("name")) for hit in hits if str(hit.get("name")) != best
    )
    typer.echo(
        f"Resolved operation: {selector!r} -> {best}"
        + (f" (also matched: {others})" if others else ""),
        err=True,
    )
    return dict(to_plain(pod_connectors.pod_operation(connector, best))), True


@app.command("run")
def run_connector_operation(
    ctx: typer.Context,
    connector: str = typer.Argument(
        ...,
        help=(
            "A pod connector's slug (gmail, support-inbox), one of your "
            "installations, or a catalog id."
        ),
    ),
    operation: str = typer.Argument(
        ..., help="Operation id, or plain-English intent ('list recent emails')."
    ),
    json_payload: str | None = typer.Option(
        None, "--data", "-d", help="Operation input as JSON (`-` reads stdin)."
    ),
    file: Path | None = typer.Option(
        None, "--file", "-f", exists=True, dir_okay=False, readable=True
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Resolve and print the operation + input schema without executing.",
    ),
    yes: bool = typer.Option(
        False,
        "--yes",
        "-y",
        help="Run even when the operation was INFERRED from text and mutates data.",
    ),
    metadata_only: bool = typer.Option(
        False,
        "--metadata-only",
        help="Strip large HTML body fields from the response.",
    ),
    attach: list[str] = typer.Option([], "--attach", help=_ATTACH_HELP),
    # Deprecated: the account, as picked before pod connectors. Hidden, still
    # served, and warned about; CONNECTOR is then read as an installation.
    account: str | None = typer.Option(None, "--account", "--account-id", hidden=True),
    pod: str | None = _POD_OPTION,
) -> None:
    """Run a connector operation in ONE call: resolve, check, execute.

    CONNECTOR is one of the pod's connectors by slug, one of your own
    installations by name, or a catalog id (gmail). Nothing has to be declared
    first: the first run adds your installation to the pod as your own
    account, and something you have not connected answers CONNECTION_REQUIRED
    with a `connect_url` to open. The connector decides the account the call
    runs as: yours for a per-member connector, the one its owner shared for a
    shared connector. This never guesses silently: the resolved operation is
    printed, so the next run can name it exactly.

    Omit `--data` on an operation that needs input and it prints the input schema
    instead of failing — the same thing `--dry-run` does on purpose.

        lemma connectors run gmail "list recent emails" --dry-run
        lemma connectors run gmail gmail_list_messages -d '{"max_results": 5}'
        lemma connectors run gmail send_message \
            -d '{"to": "anukul@lemma.work", "subject": "Q3"}' --attach attachments=/me/q3.pdf
    """
    payload = read_json(json_payload, file, required=False)
    state = state_from_ctx(ctx)
    gave_payload = json_payload is not None or file is not None or bool(attach)
    legacy = account is not None or "account_id" in payload
    _warn_legacy_flags(payload, account=account, auth_config=None)

    def run(client, s):  # type: ignore[no-untyped-def]
        _use_pod(s, pod)
        auth_config = _resolve_auth_config(client, connector) if legacy else None
        if auth_config is None and not _pod_selected(s):
            # No pod: CONNECTOR is an installation, run as the caller's own
            # account, as it was before pod connectors (deprecated).
            auth_config = _installation_named(client, connector, confirmed=False)
        try:
            detail, inferred = _resolve_operation(
                (
                    _InstallationOperations(client, s)
                    if auth_config
                    else _pod_connectors(client, s)
                ),
                auth_config or connector,
                operation,
            )
        except _PodConnectorNotFound:
            # Not one of the pod's slugs. An installation by that name still
            # runs, the deprecated way; a slug always wins when both match.
            auth_config = _installation_named(client, connector, confirmed=True)
            if auth_config is None:
                raise
            detail, inferred = _resolve_operation(
                _InstallationOperations(client, s), auth_config, operation
            )
        name = str(detail.get("name") or operation)
        input_schema = detail.get("input_schema") or {}
        required = _required_input_fields(input_schema)

        # Never run a data-changing operation nobody actually named. Ranked
        # search matched a write op for a read intent in real use, and the only
        # thing that stopped it was a required field it happened to have.
        if inferred and not dry_run and _is_mutating_operation(name) and not yes:
            raise typer.BadParameter(
                f"'{operation}' resolved to {name}, which CHANGES data. Refusing "
                "to run an operation inferred from text. Name it explicitly "
                f"(`lemma connectors run {connector} {name} ...`), inspect it "
                "first with --dry-run, or pass --yes.",
                param_hint="OPERATION",
            )

        if dry_run or (required and not gave_payload):
            if inferred and _is_mutating_operation(name):
                typer.echo(
                    f"WARNING: {name} changes data — it was inferred from "
                    f"{operation!r}, not named.",
                    err=True,
                )
            if required and not gave_payload and not dry_run:
                typer.echo(f"{name} needs input: {', '.join(required)}", err=True)
            typer.echo(
                f"next: lemma connectors run {connector} {name} -d '{{...}}'",
                err=True,
            )
            return {
                "connector": connector,
                "operation": name,
                "input_schema": input_schema,
                "required": required,
                "executed": False,
            }

        result = _execute_operation(
            client,
            s,
            connector=connector,
            operation=name,
            payload=payload,
            attach=attach,
            account=account,
            auth_config=auth_config,
        )
        # stderr already, but scripts reading --output json often merge the
        # two streams (`2>&1 | jq`), so the note is a human-mode courtesy only.
        if s.output != "json":
            typer.echo(
                f"Ran {auth_config or connector} / {name}"
                + (f" (account {account})" if account else ""),
                err=True,
            )
        return result

    result = run_with_client(ctx, run)
    if result is None:
        return
    if metadata_only:
        result = _strip_body_fields(to_plain(result))
    emit(state, result)


@app.command("pod-list")
def list_pod_connectors(ctx: typer.Context, pod: str | None = _POD_OPTION) -> None:
    """List the selected pod's connectors: slug, mode and status.

    The slug is what `run` and `operations execute` take.
    """
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx, lambda client, s: _pod_connectors(client, s, pod).pod_connectors()
    )
    if result is None:
        return
    if state.output == "json":
        emit(state, result)
        return
    # Its own columns: the generic table picks from names it knows and had
    # none of slug, mode or installation -- the three this list is for.
    emit(
        state,
        [
            {
                "slug": item.get("slug"),
                "mode": item.get("mode"),
                "status": item.get("status"),
                "installation": item.get("installation_name"),
                "can_use": item.get("can_use"),
            }
            for item in list_items(result)
        ],
    )


def _auth_config_id(client: Any, selector: str) -> str:
    name = _resolve_auth_config(client, selector)
    for item in _auth_config_items(client) or []:
        if name in (item.get("name"), item.get("id")):
            return str(item.get("id") or name)
    return name


@app.command("pod-add")
def add_pod_connector(
    ctx: typer.Context,
    pod: str | None = _POD_OPTION,
    slug: str = typer.Argument(
        ..., help="Pod-local name agents, apps and bundles address it by."
    ),
    install: str = typer.Argument(
        ...,
        help=(
            "The org installation (auth-config name or id), or a connector id: "
            "its org default, or Lemma's own app installed now when the org has "
            "none and you may install connectors."
        ),
    ),
    mode: str = typer.Option(
        "PER_MEMBER",
        "--mode",
        help="PER_MEMBER (each caller's own account) or SHARED (one shared account).",
    ),
    shared_account: str | None = typer.Option(
        None,
        "--shared-account",
        help="SHARED: the pod account it runs as (one its owner already shared).",
    ),
    required: bool = typer.Option(
        False, "--required", help="PER_MEMBER: ask every member to connect."
    ),
    purpose: str | None = typer.Option(
        None, "--purpose", help="Shown to members asked to connect."
    ),
) -> None:
    """Declare one of the org's installations, or a catalog connector, in the
    selected pod."""
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        from ..context import org_client

        _use_pod(s, pod)
        # Installations belong to an organization, and the one that matters
        # is the pod's: listing them in the stored default org answered
        # INSTALLATION_NOT_FOUND for a name that exists where the pod lives.
        scoped = org_client(client, s)
        try:
            target = {"auth_config_id": _auth_config_id(scoped, install)}
        except typer.BadParameter:
            # Nothing installed by that name: a catalog connector id, which the
            # server installs (or says who may) rather than this refusing.
            target = {"connector_id": install}
        return _pod_connectors(client, s, pod).declare_pod_connector(
            slug,
            mode=mode.upper(),
            **target,
            shared_pod_account_id=shared_account,
            required=required,
            purpose=purpose,
        )

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@app.command("pod-update")
def update_pod_connector(
    ctx: typer.Context,
    pod: str | None = _POD_OPTION,
    slug: str = typer.Argument(..., help="The pod connector to change."),
    installation: str | None = typer.Option(
        None,
        "--installation",
        help=(
            "Move it to another installation of the same connector (name or "
            "id, in the pod's organization). Grants on it stay; a shared "
            "account from the old installation is let go."
        ),
    ),
    mode: str | None = typer.Option(
        None, "--mode", help="PER_MEMBER, SHARED or APP (GitHub only)."
    ),
    shared_account: str | None = typer.Option(
        None, "--shared-account", help="SHARED: the pod account it runs as."
    ),
    required: bool | None = typer.Option(
        None, "--required/--not-required", help="PER_MEMBER: ask every member."
    ),
    purpose: str | None = typer.Option(
        None, "--purpose", help="Shown to members asked to connect."
    ),
) -> None:
    """Change a pod connector in place: its installation, mode, shared account,
    whether it is required, or its purpose. Its slug never changes."""
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        from ..context import org_client

        _use_pod(s, pod)
        changes: dict[str, object] = {
            key: value
            for key, value in (
                ("mode", mode.upper() if mode else None),
                ("shared_pod_account_id", shared_account),
                ("required", required),
                ("purpose", purpose),
            )
            if value is not None
        }
        if installation is not None:
            # Looked up in the pod's organization, which is the only one the
            # server accepts it from.
            changes["auth_config_id"] = _auth_config_id(
                org_client(client, s, pod), installation
            )
        if not changes:
            raise typer.BadParameter("Nothing to change.", param_hint="options")
        return _pod_connectors(client, s, pod).update_pod_connector(slug, changes)

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@app.command("pod-remove")
def remove_pod_connector(
    ctx: typer.Context,
    pod: str | None = _POD_OPTION,
    slug: str = typer.Argument(..., help="The pod connector to remove."),
    yes: bool = typer.Option(
        False, "--yes", "-y", help="Skip the confirmation prompt."
    ),
) -> None:
    """Stop the selected pod using a connector; the org installation stays.

    Agents, functions and schedules that call SLUG stop working until it is
    declared again with `lemma connector pod-add`.
    """
    state = state_from_ctx(ctx)
    confirm_destructive(f"Remove connector {slug} from the pod?", yes)
    result = run_with_client(
        ctx,
        lambda client, s: _pod_connectors(client, s, pod).remove_pod_connector(slug),
    )
    emit(state, result if result is not None else {"removed": slug})


@app.command("pod-share")
def share_account_in_pod(
    ctx: typer.Context,
    pod: str | None = _POD_OPTION,
    account: str = typer.Argument(..., help="Your connected account's id."),
    visibility: str = typer.Option(
        "POD",
        "--visibility",
        help="POD shares it with the pod; PERSONAL keeps it to your own calls.",
    ),
) -> None:
    """Bring one of your own accounts into the selected pod, shared by default.

    Only an account's owner can share it. A pod editor can then point a SHARED
    connector at it (`pod-add --mode SHARED --shared-account <pod account id>`).
    """
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: _pod_connectors(client, s, pod).add_pod_account(
            account, visibility=visibility.upper()
        ),
    )
    if result is not None:
        emit(state, result)


@app.command("pod-share-as")
def share_account_as_pod_connector(
    ctx: typer.Context,
    pod: str | None = _POD_OPTION,
    pod_account: str = typer.Argument(..., help="Your pod account's id."),
    slug: str = typer.Argument(
        ..., help="The SHARED pod connector to run as it: pointed at it, or declared."
    ),
    purpose: str | None = typer.Option(
        None, "--purpose", help="A new connector's purpose, shown to members."
    ),
) -> None:
    """Share one of your own pod accounts as the SHARED connector SLUG.

    One step on the server: the account is shared with the pod and the
    connector pointed at it, or neither happens -- a slug that is taken by a
    per-member connector, or one you may not change, leaves your account as it
    was.
    """
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: _pod_connectors(client, s, pod).share_pod_account_as(
            pod_account, slug, purpose=purpose
        ),
    )
    if result is not None:
        emit(state, result)


@app.command("pod-coverage")
def pod_connector_coverage(
    ctx: typer.Context,
    pod: str | None = _POD_OPTION,
    slug: str = typer.Argument(..., help="A required PER_MEMBER pod connector."),
) -> None:
    """Who of the members allowed to use SLUG has connected an account, and who
    it is still waiting on. Needs pod.connector.manage."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx, lambda client, s: _pod_connectors(client, s, pod).connector_coverage(slug)
    )
    if result is not None:
        emit(state, result)


@app.command("pod-ask")
def ask_members_to_connect(
    ctx: typer.Context,
    pod: str | None = _POD_OPTION,
    slug: str = typer.Argument(..., help="A PER_MEMBER pod connector."),
    user: list[str] = typer.Option(
        [], "--user", help="Only this member (user id); repeatable."
    ),
) -> None:
    """Ask the members SLUG is waiting on to connect their own account.

    One line each in their own channel with the pod. A member is asked about
    one connector at most once a day; those asked already come back as
    asked_recently. Needs pod.connector.manage.
    """
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: _pod_connectors(client, s, pod).ask_members_to_connect(
            slug, user_ids=list(user) or None
        ),
    )
    if result is not None:
        emit(state, result)


@app.command("pod-operations")
def search_pod_connector_operations(
    ctx: typer.Context,
    pod: str | None = _POD_OPTION,
    connector: str = typer.Argument(..., help="The pod connector's slug."),
    query: str | None = typer.Argument(None, help="What you want to do."),
    limit: int = typer.Option(20, "--limit"),
) -> None:
    """Search the operations one of the pod's connectors offers."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: _pod_connectors(client, s, pod).pod_operations(
            connector, query, limit=limit
        ),
    )
    if result is not None:
        emit(state, result)


@app.command("overview")
def connectors_overview(ctx: typer.Context) -> None:
    """Show every configured app: auth-config name, kind, and connected accounts.

    Operations and triggers are addressed by AUTH-CONFIG NAME (and differ per
    kind), so this is the one place to find the exact name to pass to
    `operations` and `triggers`.
    """
    state = state_from_ctx(ctx)

    def fetch(client, s):  # type: ignore[no-untyped-def]
        configs = client.connectors.auth_configs.list(limit=200)
        accounts = _list_accounts(client, s, connector=None, limit=200)
        return {"configs": to_plain(configs), "accounts": to_plain(accounts)}

    result = run_with_client(ctx, fetch)
    if result is None:
        return
    rows = _build_overview_rows(
        list_items(result["configs"]), list_items(result["accounts"])
    )
    if state.output == "json":
        emit(state, {"items": rows})
        return
    _render_overview(rows)


@app.command("status")
def connector_status(
    ctx: typer.Context,
) -> None:
    """Show installed apps and connected accounts in one view."""

    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, _s: client.connectors.status(),
    )
    if result is None:
        return

    data = to_plain(result) if not isinstance(result, dict) else result

    if state.output == "pretty":
        installed = data.get("installed", []) if isinstance(data, dict) else []
        accounts = data.get("accounts", []) if isinstance(data, dict) else []

        if installed:
            typer.echo("Installed apps:")
            for item in installed:
                name = item.get("name") or item.get("connector_id") or "?"
                title = item.get("title") or ""
                status = item.get("status") or ""
                kind = item.get("kind") or ""
                typer.echo(f"  {name:<20} {title:<20} {status:<10} {kind}")
        else:
            typer.echo("Installed apps: (none)")

        typer.echo("")

        if accounts:
            typer.echo("Your connected accounts:")
            for item in accounts:
                app_id = item.get("connector_id") or "?"
                title = item.get("title") or ""
                email = item.get("email") or ""
                status = item.get("status") or ""
                typer.echo(f"  {app_id:<20} {title:<20} {email:<30} {status}")
        else:
            typer.echo("Your connected accounts: (none)")
    else:
        emit(state, result)


def _resolve_kind_for_app(client: Any, connector: str) -> str | None:
    """Look up the installed auth config for this app and return its kind (lowercase)."""
    try:
        raw = client.connectors.auth_configs.list(limit=50)
        data = to_plain(raw)
        items: list[Any] = []
        if isinstance(data, list):
            items = data
        elif isinstance(data, dict):
            items = data.get("items", [])
        for item in items:
            app_id = item.get("connector_id") or item.get("app_id") or ""
            if app_id == connector:
                kind = item.get("kind") or ""
                return kind.lower() if kind else None
    except Exception:
        pass
    return None


@app.command("describe")
def describe_connector(
    ctx: typer.Context,
    connector: str = typer.Argument(..., help="Connector ID (e.g. gmail, slack)."),
    kind: Optional[str] = typer.Option(
        None,
        "--kind",
        help="Override kind, e.g. http or composio. Auto-detected from the installed auth config when omitted.",
    ),
) -> None:
    """Show the skill guide for a connector app.

    Automatically selects the kind-specific skill when the app ships as both a
    native connector and a Composio toolkit and an auth config is installed.
    """

    state = state_from_ctx(ctx)

    def _fetch(client: Any, _s: Any) -> Any:
        effective_kind = kind or _resolve_kind_for_app(client, connector)
        return client.connectors.apps.skill(connector, kind=effective_kind)

    result = run_with_client(ctx, _fetch)
    if result is None:
        return

    data = to_plain(result) if not isinstance(result, dict) else result

    if state.output == "pretty":
        markdown = data.get("markdown", "") if isinstance(data, dict) else str(data)
        try:
            from rich.console import Console
            from rich.markdown import Markdown

            Console().print(Markdown(markdown))
        except ImportError:
            typer.echo(markdown)
    else:
        emit(state, result)


app.add_typer(auth_configs_app, name="auth-configs")
app.add_typer(accounts_app, name="accounts")
app.add_typer(connect_requests_app, name="connect-requests")
app.add_typer(operations_app, name="operations")
app.add_typer(triggers_app, name="triggers")
