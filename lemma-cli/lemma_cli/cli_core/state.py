from __future__ import annotations

import os
from contextlib import AbstractContextManager, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Iterator, NoReturn

import typer
from rich.console import Console
from rich.markup import escape

from lemma_sdk.auth import refresh_cli_session
from lemma_sdk.errors import LemmaAPIError

from .errors import next_step_for, set_dialed_base_url

if TYPE_CHECKING:
    # The Lemma client pulls in the full resource/model tree; import it only when
    # a command actually opens a session (see client_session), not at CLI startup.
    from lemma_sdk import Lemma
from lemma_sdk.config import (
    DEFAULT_CONFIG_PATH,
    DEFAULT_SERVER_NAME,
    clear_auth_session,
    config_lock,
    build_env_server_config,
    ENV_SERVER_NAME,
    get_access_token_from_config,
    get_server_config,
    get_refresh_token_from_config,
    load_config,
    normalize_server_config,
    put_server_config,
    resolve_auth_url,
    resolve_base_url,
    resolve_token,
    resolve_verify_ssl,
    save_config,
    should_use_env_server,
    upsert_auth_session,
)

console = Console()
# Diagnostics — progress lines, warnings, advisories, resolution notes — go to
# STDERR. stdout carries the command's result and nothing else, so
# `--output json` is pipeable: any advisory used to land in the same stream ahead
# of the JSON and break every `| jq` and `json.load` on it.
err_console = Console(stderr=True)


@dataclass
class CliState:
    config_path: Path
    config: dict[str, Any]
    base_url: str | None
    auth_url: str | None
    token: str | None
    timeout: float
    no_verify_ssl: bool
    output: str
    full: bool = False
    root_config: dict[str, Any] | None = None
    server: str = DEFAULT_SERVER_NAME
    server_source: str = "config"
    server_read_only: bool = False
    # Summary of a loaded project .lemma.env (path/local_path/applied keys), or
    # None when no project file was found. Surfaced by `config show`.
    project_env: dict[str, Any] | None = None


def build_state(
    *,
    config_file: Path = DEFAULT_CONFIG_PATH,
    server: str | None = None,
    base_url: str | None,
    auth_url: str | None,
    token: str | None,
    timeout: float,
    no_verify_ssl: bool,
    output: str,
    full: bool = False,
) -> CliState:
    requested_server = server or os.getenv("LEMMA_SERVER")
    root_config, selected_server = normalize_server_config(
        load_config(config_file),
        selected_server=requested_server,
    )
    env_server = should_use_env_server(requested_server)
    server_config = (
        build_env_server_config()
        if env_server
        else get_server_config(root_config, selected_server)
    )
    return CliState(
        config_path=config_file,
        config=server_config,
        root_config=root_config,
        server=ENV_SERVER_NAME if env_server else selected_server,
        server_source="env" if env_server else "config",
        server_read_only=env_server,
        base_url=base_url,
        auth_url=auth_url,
        token=token,
        timeout=timeout,
        no_verify_ssl=no_verify_ssl,
        output=output,
        full=full,
    )


def state_from_ctx(ctx: typer.Context) -> CliState:
    state = ctx.obj
    if not isinstance(state, CliState):
        raise typer.Exit(code=1)
    return state


def fail(message: str, *, code: int = 1) -> NoReturn:
    # err_console, not console: this is the single funnel for every runtime
    # error in the CLI, so printing it on stdout put a non-JSON line into the
    # stream `--output json` promises is parseable — every `| jq` and every
    # agent driving the CLI broke on exactly the failures it needed to read.
    # Escaped: the message carries the server's words and the names in them,
    # and a `[...]` in a name must print, not style the line.
    err_console.print(f"[red]{escape(message)}[/red]")
    raise typer.Exit(code=code)


def env_token_hint(state: CliState) -> str:
    """Where the LEMMA_TOKEN we are running on came from, as a trailing clause.

    Returns ``" (set in <file>)"`` when a project env file supplied it, else the
    empty string. "Unset LEMMA_TOKEN" is only advice a user can act on if they
    can find the variable, and a project ``.lemma.<server>.env.local`` sets it
    for the process without it ever appearing in their shell.
    """
    info = state.project_env or {}
    if "LEMMA_TOKEN" not in (info.get("applied") or []):
        return ""
    return f" (set in {info.get('project_dir')}/{info.get('token_file')})"


def _extract_field_errors(details: Any) -> list[str]:
    """Pull field-level messages out of an API validation payload (FastAPI 422
    shape: a list of {loc, msg}, possibly wrapped in {"detail": [...]})."""
    items = details
    if isinstance(details, dict):
        items = details.get("detail") or details.get("errors") or []
    out: list[str] = []
    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict):
                loc = [str(p) for p in (item.get("loc") or []) if p != "body"]
                name = (
                    ".".join(loc)
                    if loc
                    else str(item.get("field") or item.get("path") or "")
                )
                msg = str(item.get("msg") or item.get("message") or "").strip()
                out.append(f"{name}: {msg}".strip(": ").strip() if name else msg)
            elif isinstance(item, str):
                out.append(item)
    return [line for line in out if line]


def humanize_error(exc: Exception) -> str:
    """Turn raw create/import failures into actionable messages: a bare
    `KeyError` from `*Request.from_dict` becomes 'Missing required field: X',
    API validation details are appended to the API error line, and a status the
    user can act on carries the action.

    The next-step wording comes from `errors.next_step_for`, shared with the
    top-level boundary so the same 401 does not read two different ways
    depending on which handler caught it."""
    if isinstance(exc, KeyError):
        key = exc.args[0] if exc.args else ""
        return f"Missing required field: {key}." if key else "Missing required field."
    if isinstance(exc, LemmaAPIError):
        lines = [str(exc)]
        lines.extend(f"  - {line}" for line in _extract_field_errors(exc.details))
        step = next_step_for(exc)
        if step:
            lines.append(step)
        return "\n".join(lines)
    return str(exc)


def config_section(config: dict[str, Any], key: str) -> dict[str, Any]:
    """``config[key]`` when it is a mapping, else an empty one: a hand-edited
    config file may hold anything there."""
    value = config.get(key)
    return value if isinstance(value, dict) else {}


#: Opens the client a command runs against, given the command's state.
ClientFactory = Callable[["CliState"], AbstractContextManager["Lemma"]]

_client_factory: ContextVar[ClientFactory | None] = ContextVar(
    "lemma_cli_client_factory", default=None
)


@contextmanager
def using_client_factory(factory: ClientFactory) -> Iterator[None]:
    """Open every client in this context with ``factory`` instead of from the
    state's server and token.

    The one seam between a command and the API: a caller that embeds the CLI
    supplies its own client here, and a test supplies a fake one, while the
    command, its state and ``run_with_client``'s error handling all run for
    real. Scoped to the current context, so it cannot leak past the ``with``.
    """
    token = _client_factory.set(factory)
    try:
        yield
    finally:
        _client_factory.reset(token)


@contextmanager
def client_session(state: CliState) -> Iterator[Lemma]:
    factory = _client_factory.get()
    if factory is not None:
        with factory(state) as client:
            yield client
        return
    from lemma_sdk import Lemma

    use_env = state.server_source == "env"
    defaults = config_section(state.config, "defaults")
    runtime = config_section(state.config, "_runtime")
    base_url = resolve_base_url(state.base_url, state.config, use_env=use_env)
    # Remember what we dialed, so the error boundary in app.main() can name the
    # server in a connection failure. state.base_url is only the raw override.
    set_dialed_base_url(base_url)
    with Lemma(
        base_url=base_url,
        token=resolve_token(state.token, state.config, use_env=use_env),
        # The same precedence as `selected_org`: an exported LEMMA_ORG_ID is a
        # selection, and a client that ignored it ran org-scoped calls in the
        # stored default's organization while every message named the other.
        org_id=runtime.get("org")
        or os.getenv("LEMMA_ORG_ID")
        or defaults.get("org_id"),
        # `selected_pod`'s precedence, LEMMA_POD_ID included: ignoring it ran
        # `pod:<name>` refs and pod-scoped calls in the stored default's pod
        # while an agent sandbox (which exports it) meant its own.
        pod_id=_selected_pod(state),
        timeout=state.timeout,
        verify_ssl=resolve_verify_ssl(state.no_verify_ssl),
    ) as client:
        yield client


def _selected_pod(state: CliState) -> str | None:
    from .context import selected_pod  # context imports this module

    return selected_pod(state, required=False)


def refresh_and_retry(state: CliState, fn: Callable[[], Any]) -> Any:
    try:
        return fn()
    except LemmaAPIError as exc:
        can_refresh = (
            exc.status_code == 401
            and state.server_source != "env"
            and not state.token
            and bool(get_refresh_token_from_config(state.config))
        )
        if not can_refresh:
            raise

        refresh_auth_session(state)
        return fn()


def _with_in_memory_keys[V](
    current: dict[str, V], replacement: dict[str, V]
) -> dict[str, V]:
    """Carry the in-memory-only keys of ``current`` onto ``replacement``.

    ``_runtime`` holds this invocation's --org/--pod/--conversation overrides and
    ``_sources`` where settings came from; neither is on disk. A config reloaded
    from disk (or rebuilt from one) lacks them, so swapping it into
    ``state.config`` without this silently dropped ``--pod`` after a token
    refresh and the retried call ran against the saved default pod, or none.
    ``save_config`` strips every ``_``-prefixed key, so carrying them here never
    persists them.
    """
    merged = dict(replacement)
    for key, value in current.items():
        if key.startswith("_"):
            merged[key] = value
    return merged


def refresh_auth_session(state: CliState) -> bool:
    if state.server_source == "env" or state.token:
        return False
    original_access_token = get_access_token_from_config(state.config)
    original_refresh_token = get_refresh_token_from_config(state.config)
    if not original_refresh_token:
        return False

    with config_lock(state.config_path):
        latest_root_raw = load_config(state.config_path)
        if state.root_config is not None:
            latest_root, _ = normalize_server_config(
                latest_root_raw,
                selected_server=state.server,
            )
            latest_config = get_server_config(latest_root, state.server)
        else:
            latest_root = None
            latest_config = latest_root_raw
        latest_access_token = get_access_token_from_config(latest_config)
        latest_refresh_token = get_refresh_token_from_config(latest_config)
        if (
            latest_refresh_token
            and latest_refresh_token != original_refresh_token
            and latest_access_token
            and latest_access_token != original_access_token
        ):
            state.config = _with_in_memory_keys(state.config, latest_config)
            if latest_root is not None:
                state.root_config = latest_root
            return True

        refreshed = refresh_cli_session(
            base_url=resolve_base_url(
                state.base_url,
                latest_config,
                use_env=state.server_source == "env",
            ),
            refresh_token=latest_refresh_token or original_refresh_token,
            verify_ssl=resolve_verify_ssl(state.no_verify_ssl),
            timeout=state.timeout,
        )
        # Persist the config as read from disk plus the new session, then put
        # this invocation's in-memory keys back on top for the retried call.
        refreshed_config = upsert_auth_session(latest_config, refreshed)
        if latest_root is not None:
            state.root_config = put_server_config(
                latest_root, state.server, refreshed_config
            )
            save_config(state.config_path, state.root_config)
        else:
            save_config(state.config_path, refreshed_config)
        state.config = _with_in_memory_keys(state.config, refreshed_config)
    return True


def run_with_client(ctx: typer.Context, fn: Callable[[Lemma, CliState], Any]) -> Any:
    state = state_from_ctx(ctx)
    # Imported here, not at module top: httpx costs ~80ms and every command
    # module imports this one, so an eager import lands on `lemma --help`.
    from httpx import HTTPError

    def invoke() -> Any:
        with client_session(state) as client:
            return fn(client, state)

    try:
        return refresh_and_retry(state, invoke)
    except (LemmaAPIError, HTTPError, OSError, ValueError) as exc:
        # KeyError/TypeError are deliberately NOT caught here: request payloads
        # are built via payload.build_request, which converts a missing/mistyped
        # field into a ValueError. A bare KeyError/TypeError therefore signals a
        # real bug and should surface as a traceback, not a misleading message.
        fail(humanize_error(exc))
    return None


def update_config(
    state: CliState, mutator: Callable[[dict[str, Any]], None]
) -> dict[str, Any]:
    if state.server_read_only:
        fail(
            "The env server is read-only. Change LEMMA_* environment variables or select a stored server with --server."
        )
    mutator(state.config)
    if state.root_config is not None:
        state.root_config = put_server_config(
            state.root_config, state.server, state.config
        )
        save_config(state.config_path, state.root_config)
    else:
        save_config(state.config_path, state.config)
    return state.config


def clear_auth(state: CliState) -> None:
    if state.server_read_only:
        fail(
            f"The env server is read-only. Unset LEMMA_TOKEN{env_token_hint(state)} "
            "or select a stored server with --server."
        )
    state.config = clear_auth_session(state.config)
    if state.root_config is not None:
        state.root_config = put_server_config(
            state.root_config, state.server, state.config
        )
        save_config(state.config_path, state.root_config)
    else:
        save_config(state.config_path, state.config)


def resolved_auth_urls(state: CliState) -> tuple[str, str]:
    return (
        resolve_base_url(
            state.base_url, state.config, use_env=state.server_source == "env"
        ),
        resolve_auth_url(
            state.auth_url, state.config, use_env=state.server_source == "env"
        ),
    )
