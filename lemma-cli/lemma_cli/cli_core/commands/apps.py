from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import typer
from lemma_sdk.openapi_client.models.create_app_request import CreateAppRequest
from lemma_sdk.openapi_client.models.update_app_request import UpdateAppRequest

from ..context import selected_org, selected_pod
from ..project_env import write_server_env
from ..app_scaffold import (
    DEFAULT_TEMPLATE_SOURCE,
    AppScaffoldOptions,
    app_name_from_path,
    load_search_config,
    normalize_chat_mode,
    normalize_navigation,
    normalize_style_preset,
    scaffold_app,
    scaffold_html_app,
    title_from_name,
)
from ..confirm import confirm_destructive
from ..io import emit, hint, to_plain, warn
from ..payload import build_request, read_json
from ..sdk import pod_client
from ..state import (
    CliState,
    console,
    fail,
    resolved_auth_urls,
    run_with_client,
    state_from_ctx,
)
from lemma_sdk.config import resolve_auth_url, resolve_base_url, resolve_token
from ...cli_app.app_bundle import (
    classify_app_source,
    deploy_app_bundle,
    pull_app_bundle,
)

app = typer.Typer(help="App commands.")
releases_app = typer.Typer(
    help="App release commands: what each deploy shipped, and rolling back to one."
)
app.add_typer(releases_app, name="releases")


def deploy_asks_first(*, yes: bool, interactive: bool) -> bool:
    """Whether `apps deploy` stops to confirm before uploading.

    Deploying replaces a release, it does not destroy one, so a session with
    nobody to answer -- an agent, CI, a pipe -- deploys rather than stopping on
    a [y/N] it can never answer.
    """
    return interactive and not yes


def _bundle_root(directory: Path) -> Path:
    """The pod-bundle root (nearest ancestor with ``pod.json``) to bind, else the
    given directory itself. Bounded by the git root / filesystem root."""
    directory = directory.resolve()
    current = directory
    while True:
        if (current / "pod.json").is_file():
            return current
        if (current / ".git").exists() or current.parent == current:
            break
        current = current.parent
    return directory


def _app_browser_url(url: str, *, env_key: str, log: bool = True) -> str:
    parsed = urlparse(url)
    if parsed.hostname != "host.docker.internal":
        return url

    netloc = "localhost"
    if parsed.port:
        netloc = f"{netloc}:{parsed.port}"
    browser_url = urlunparse(parsed._replace(netloc=netloc))
    if log:
        warn(
            f"{env_key} uses {browser_url!r} because {url!r} is only reachable "
            "from inside Docker."
        )
    return browser_url


def target_app_env(state: CliState) -> dict[str, str]:
    """The API and sign-in URLs of the server an app is deployed through, as
    the ``VITE_LEMMA_*`` values a build reads when its project sets none."""
    api_url, auth_url = resolved_auth_urls(state)
    return {
        "VITE_LEMMA_API_URL": _app_browser_url(
            api_url, env_key="VITE_LEMMA_API_URL", log=False
        ),
        "VITE_LEMMA_AUTH_URL": _app_browser_url(
            auth_url, env_key="VITE_LEMMA_AUTH_URL", log=False
        ),
    }


@app.command("list")
def list_apps(
    ctx: typer.Context,
    pod: str | None = typer.Option(None, "--pod"),
    limit: int = typer.Option(100, "--limit"),
) -> None:
    """List apps in the pod."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: pod_client(client, s, pod).apps.list(limit=limit),
    )
    if result is not None:
        emit(state, result)


@app.command("get")
def get_app(
    ctx: typer.Context,
    app: str = typer.Argument(...),
    pod: str | None = typer.Option(None, "--pod"),
) -> None:
    """Show an app."""
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx, lambda client, s: pod_client(client, s, pod).apps.get(app)
    )
    if result is not None:
        emit(state, result)


def _origin(url: str) -> str:
    """Return the scheme://host[:port] origin of a URL (no path)."""
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return url.rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc}"


#: The keys agent-browser reads from an automatically discovered
#: `./agent-browser.json`; it ignores the rest as untrusted.
_PROJECT_CONFIG_KEYS = frozenset(
    {
        "headed",
        "json",
        "debug",
        "userAgent",
        "hideScrollbars",
        "annotate",
        "colorScheme",
        "maxOutput",
        "screenshotQuality",
        "screenshotFormat",
        "idleTimeout",
    }
)


def _json_object(path: Path) -> dict:
    """``path`` as a JSON object, or ``{}`` when it is missing or not one --
    the same files agent-browser would skip."""
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _agent_browser_config(headers: str) -> str:
    """A private agent-browser config file carrying ``headers``; returns its path.

    agent-browser 0.42+ refuses a global option such as ``--headers`` inside a
    batch item ("misplaced global options"), and on the outer command line it
    would put the bearer in argv. A config file passed with ``--config`` is the
    remaining way in: only its path is in argv, and the file is the caller's
    alone (``mkstemp`` creates it 0600). ``--config`` replaces the config
    agent-browser would have read -- ``$AGENT_BROWSER_CONFIG``, which a
    workspace sandbox points at its proxy, profile, Chrome and arguments, or
    else ``~/.agent-browser/config.json`` with the allowlisted keys of
    ``./agent-browser.json`` over it -- so that is copied in first.
    """
    selected = os.environ.get("AGENT_BROWSER_CONFIG")
    if selected:
        settings = _json_object(Path(selected))
    else:
        settings = _json_object(Path.home() / ".agent-browser" / "config.json")
        # Default discovery also takes these keys, and only these, from the
        # project's `./agent-browser.json` -- over the user's own.
        project = _json_object(Path.cwd() / "agent-browser.json")
        settings.update(
            {
                key: value
                for key, value in project.items()
                if key in _PROJECT_CONFIG_KEYS
            }
        )
    # A string of JSON, which is the type agent-browser's config gives it.
    settings["headers"] = headers
    descriptor, path = tempfile.mkstemp(prefix="lemma-agent-browser-", suffix=".json")
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(settings, handle)
    return path


def _run_agent_browser(
    commands: list[list[str]],
    *,
    best_effort: bool = False,
    headers: str | None = None,
) -> None:
    """Drive agent-browser with the command list on stdin, never in argv.

    Process arguments are world-readable on Linux -- any other local user can
    read them from `ps` or /proc/<pid>/cmdline while the call runs, and execve
    auditing records them for good afterwards. That makes argv the wrong place
    for a session bearer token. `agent-browser batch` accepts the whole
    sequence as JSON on stdin, so nothing sensitive reaches the process table.

    ``headers`` go through a private config file (`_agent_browser_config`),
    and agent-browser scopes them to the origin of each ``open`` in the batch.
    """
    config = _agent_browser_config(headers) if headers is not None else None
    try:
        result = subprocess.run(
            [
                "agent-browser",
                *(["--config", config] if config else []),
                "batch",
                "--bail",
            ],
            input=json.dumps(commands),
            capture_output=True,
            text=True,
        )
    finally:
        if config:
            Path(config).unlink(missing_ok=True)
    if result.returncode == 0 or best_effort:
        return

    # `--bail` stops at the first failure, so the tail of its own output is the
    # reason. Relaying it beats the bare exit code the previous loop reported.
    reason = (result.stderr or result.stdout or "").strip().splitlines()
    detail = f": {reason[-1]}" if reason else ""
    fail(f"agent-browser exited with code {result.returncode}{detail}.")


@app.command("open")
def open_app(
    ctx: typer.Context,
    app: str | None = typer.Argument(
        None, help="App slug/name to open (resolves its served URL)."
    ),
    url: str | None = typer.Option(
        None,
        "--url",
        help="Open an explicit URL (e.g. a local dev server http://localhost:5173) "
        "instead of resolving an app by name.",
    ),
    pod: str | None = typer.Option(None, "--pod"),
    no_auth: bool = typer.Option(
        False,
        "--no-auth",
        help="Skip token injection (e.g. a `npm run dev` app already "
        "self-authenticates via the dev token).",
    ),
) -> None:
    """Open an app in the agent browser, authenticated as the current agent/user.

    Seeds the current access token into the app's ``localStorage`` (the browser
    SDK's ``injectedToken`` mode — the only signal it honours for its auth check)
    and also registers it as an ``Authorization: Bearer`` header scoped to the API
    origin, then opens the app. Use for a *deployed* app; a local ``npm run dev``
    app already self-authenticates via the dev token, so pass ``--no-auth`` with
    ``--url http://localhost:5173``.
    """
    state = state_from_ctx(ctx)
    if bool(app) == bool(url):
        fail("Provide an app slug or --url (exactly one).")

    if shutil.which("agent-browser") is None:
        fail("agent-browser is not installed or not on PATH.")

    if url:
        app_url = url
    else:
        detail = run_with_client(
            ctx, lambda client, s: pod_client(client, s, pod).apps.get(app)
        )
        if detail is None:
            return
        app_url = getattr(detail, "url", None) or to_plain(detail).get("url")
        if not app_url:
            fail(f"App {app!r} has no served URL yet — deploy it first.")

    commands: list[list[str]] = []
    cleanup: list[list[str]] = []
    headers: str | None = None
    if not no_auth:
        use_env = state.server_source == "env"
        try:
            token = resolve_token(state.token, state.config, use_env=use_env)
        except ValueError as exc:
            fail(str(exc))
            return
        api_origin = _origin(
            resolve_base_url(state.base_url, state.config, use_env=use_env)
        )
        auth_origin = _origin(
            resolve_auth_url(state.auth_url, state.config, use_env=use_env)
        )
        headers = json.dumps({"Authorization": f"Bearer {token}"})
        # Register the bearer scoped to the API origin (agent-browser keeps it per
        # origin and does not leak it to other origins the app loads) so the app's
        # direct, non-SDK API calls carry the header. It reaches each `open` from
        # the batch's config, not a per-item `--headers`, which agent-browser
        # 0.42+ rejects inside a batch; so the app's own origin carries it too,
        # and that origin is handed the same token in localStorage below.
        commands.append(["open", api_origin])
        # The browser SDK only treats the session as authenticated when it finds a
        # token in localStorage ("injectedToken" mode); it never reads the bearer
        # header for its auth check, and in cookie mode it short-circuits to
        # "unauthenticated" before ever calling /users/me. So seed lemma_token into
        # the app's own origin, mirroring the Vite dev-server pattern. First block
        # any redirect to the auth portal, so a cookie-mode app can't bounce us off
        # its origin before the token lands; lift the block once it's seeded.
        if auth_origin and auth_origin != api_origin:
            commands.append(["network", "route", f"{auth_origin}/**", "--abort"])
            cleanup.append(["network", "unroute", f"{auth_origin}/**"])
        commands.append(["open", app_url])
        commands.append(["storage", "local", "set", "lemma_token", token])
        commands.append(["reload"])
    else:
        commands.append(["open", app_url])

    _run_agent_browser(commands, headers=headers)
    # Lift the temporary auth-portal block (best-effort; don't fail the open if it
    # errors) so later agent-browser commands in this session aren't blocked.
    if cleanup:
        _run_agent_browser(cleanup, best_effort=True)

    emit(state, {"ok": True, "url": app_url, "authenticated": not no_auth})


@app.command("create")
def create_app(
    ctx: typer.Context,
    json_payload: str | None = typer.Option(
        None, "--data", "-d", help="Raw JSON payload."
    ),
    file: Path | None = typer.Option(
        None, "--file", "-f", exists=True, dir_okay=False, readable=True
    ),
    pod: str | None = typer.Option(None, "--pod"),
) -> None:
    """Create an app from a JSON payload."""
    payload = read_json(json_payload, file, required=True)
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: pod_client(client, s, pod).apps.create(
            build_request(CreateAppRequest, payload, context="app")
        ),
    )
    if result is not None:
        emit(state, result)


@app.command("update")
def update_app(
    ctx: typer.Context,
    app: str = typer.Argument(...),
    json_payload: str | None = typer.Option(
        None, "--data", "-d", help="Raw JSON payload."
    ),
    file: Path | None = typer.Option(
        None, "--file", "-f", exists=True, dir_okay=False, readable=True
    ),
    pod: str | None = typer.Option(None, "--pod"),
) -> None:
    """Update an app from a JSON payload."""
    payload = read_json(json_payload, file, required=True)
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: pod_client(client, s, pod).apps.update(
            app, build_request(UpdateAppRequest, payload, context="app")
        ),
    )
    if result is not None:
        emit(state, result)


@app.command("delete")
def delete_app(
    ctx: typer.Context,
    app: str = typer.Argument(...),
    pod: str | None = typer.Option(None, "--pod"),
    yes: bool = typer.Option(False, "--yes", "-y"),
) -> None:
    """Delete an app."""
    state = state_from_ctx(ctx)
    confirm_destructive(f"Delete app {app}?", yes)
    result = run_with_client(
        ctx, lambda client, s: pod_client(client, s, pod).apps.delete(app)
    )
    if result is None:
        emit(state, {"ok": True})


@app.command("deploy")
def deploy_app(
    ctx: typer.Context,
    app: str = typer.Argument(...),
    source: Path = typer.Argument(
        Path("."),
        exists=True,
        file_okay=True,
        dir_okay=True,
        readable=True,
        help=(
            "App source: a single .html file, a static dir (index.html), or a "
            "Vite project dir (package.json). Defaults to the current directory."
        ),
    ),
    source_dir: Path | None = typer.Option(
        None,
        "--source-dir",
        hidden=True,
        exists=True,
        file_okay=True,
        dir_okay=True,
        readable=True,
        help="Deprecated alias for the SOURCE argument.",
    ),
    dist_dir: Path | None = typer.Option(
        None,
        "--dist-dir",
        exists=True,
        file_okay=False,
        dir_okay=True,
        readable=True,
        help="Prebuilt dist directory. Skips npm/pnpm/yarn build.",
    ),
    pod: str | None = typer.Option(None, "--pod"),
    create: bool = typer.Option(
        True,
        "--create/--no-create",
        help="Create a minimal app if it does not already exist.",
    ),
    yes: bool = typer.Option(
        False,
        "--yes",
        "-y",
        help=(
            "Skip the deployment confirmation. Implied when stdin is not a terminal."
        ),
    ),
) -> None:
    """Build and deploy an app bundle.

    Point SOURCE at a single .html file, a prebuilt static dir, or a Vite
    project. HTML/static sources need no build and no VITE_LEMMA_* env — the
    host injects pod context at serve time.
    """
    state = state_from_ctx(ctx)
    # `--source-dir` is the legacy flag; the positional SOURCE supersedes it.
    source_dir = source_dir if source_dir is not None else source

    def run(client, s):  # type: ignore[no-untyped-def]
        from .pods import resolve_pod_id

        pod_id = resolve_pod_id(client, s, pod)
        pod_label = pod_id
        try:
            pod_payload = to_plain(client.pods.get(pod_id))
            pod_name = (
                pod_payload.get("name") if isinstance(pod_payload, dict) else None
            )
            if pod_name:
                pod_label = f"{pod_name} ({pod_id})"
        except Exception:
            pass

        tier = classify_app_source(source_dir)

        if deploy_asks_first(yes=yes, interactive=sys.stdin.isatty()):
            hint("[bold]App deploy[/bold]")
            hint(f"App: {app}")
            hint(f"Pod: {pod_label}")
            hint(f"Source: {source_dir} ({tier})")
            # Pod context (pod id, API/auth URLs) is injected by the host as
            # window.__LEMMA_CONFIG__ at serve time, so the build carries no baked
            # pod and runs on whichever pod it's deployed to.
            hint(
                "Pod context is injected by the host at serve time — the build is "
                "pod-agnostic (VITE_LEMMA_* in .env.local is dev-only)."
            )
            if not typer.confirm("Continue with deploy?"):
                fail("Deploy cancelled.", code=0)

        return deploy_app_bundle(
            client,
            pod_id=pod_id,
            app_name=app,
            source_dir=source_dir,
            dist_dir=dist_dir,
            ensure_exists=create,
            target_env=target_app_env(s),
        )

    result = run_with_client(
        ctx,
        run,
    )
    if result is not None:
        emit(state, result)


@app.command("pull")
def pull_app(
    ctx: typer.Context,
    app: str = typer.Argument(...),
    directory: Path | None = typer.Argument(
        None,
        file_okay=False,
        dir_okay=True,
        help="Where to write the app. Defaults to ./<app>.",
    ),
    pod: str | None = typer.Option(None, "--pod"),
    dist: bool = typer.Option(
        False,
        "--dist",
        help="Pull the built output instead of the source.",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        "-f",
        help="Overwrite the target directory if it is not empty.",
    ),
) -> None:
    """Download a deployed app's source to edit locally.

    What lands is a valid deploy source: a Vite project keeps its files, and a
    no-build app arrives as a single index.html. Edit it, then
    `lemma apps deploy <app> <directory>` to push it back.
    """
    state = state_from_ctx(ctx)
    # Resolve for the filesystem, but echo back what was typed: an absolute temp
    # path in the "next step" line is unreadable and not what anyone retypes.
    written_to = directory or Path(app)
    target = written_to.resolve()

    def run(client, s):  # type: ignore[no-untyped-def]
        from .pods import resolve_pod_id

        return pull_app_bundle(
            client,
            pod_id=resolve_pod_id(client, s, pod),
            app_name=app,
            target_dir=target,
            dist=dist,
            force=force,
        )

    result = run_with_client(ctx, run)
    if result is None:
        return
    if result.get("archive") == "dist" and not dist:
        warn(
            f"{app} has no stored source — pulled its built output instead. "
            "Redeploying it works, but it is not the code you wrote."
        )
    emit(state, result)
    hint(f"Next: edit {written_to}, then `lemma apps deploy {app} {written_to}`")


@app.command("init")
def init_app(
    ctx: typer.Context,
    directory: Path = typer.Argument(
        Path("."), help="Directory to initialize. Must be empty."
    ),
    name: str | None = typer.Option(None, "--name", "--app-name"),
    pod: str | None = typer.Option(
        None, "--pod", help="Pod id or slug to use for this app."
    ),
    title: str | None = typer.Option(None, "--title"),
    html: bool = typer.Option(
        False,
        "--html",
        help=(
            "Scaffold a single no-build index.html wired to the host-served SDK "
            "instead of a full Vite project. Skips the template clone and install."
        ),
    ),
    nav: str = typer.Option("sidebar", "--nav", help="sidebar, topbar, single-page"),
    agent: str | None = typer.Option(
        None, "--agent", help="Agent name to wire into the optional chat surface."
    ),
    chat_mode: str = typer.Option(
        "right-sidebar", "--chat-mode", help="page, popup, right-sidebar"
    ),
    members: bool = typer.Option(False, "--members/--no-members"),
    search_config: str | None = typer.Option(
        None, "--search-config", help="JSON or @file for Lemma global search."
    ),
    theme_toggle: bool = typer.Option(True, "--theme-toggle/--no-theme-toggle"),
    style: str = typer.Option(
        "soft",
        "--style",
        "--theme",
        help="Template style preset: neobrutal, editorial, soft, terminal.",
    ),
    template: str = typer.Option(
        DEFAULT_TEMPLATE_SOURCE,
        "--template",
        "--template-source",
        help=(
            "App starter template. Defaults to the bundled offline starter; "
            "pass a git URL or local path to override."
        ),
    ),
    sdk_path: str | None = typer.Option(
        None,
        "--sdk-path",
        help=(
            "Local checkout of the lemma-sdk npm package to depend on "
            "(file: path). Auto-detected from a sibling lemma-typescript "
            "checkout when omitted."
        ),
    ),
    install: bool = typer.Option(
        True,
        "--install/--no-install",
        help="Install dependencies after writing files.",
    ),
    proxy: bool = typer.Option(
        False,
        "--proxy/--no-proxy",
        help=(
            "Serve API calls through a same-origin '/api' dev proxy (no CORS in "
            "dev). Off by default; the dev server is otherwise allowed in backend "
            "CORS."
        ),
    ),
    registry: bool = typer.Option(
        False,
        "--registry/--no-registry",
        help="Deprecated. Registry scaffolding is no longer installed by app init.",
    ),
) -> None:
    """Scaffold a new app project locally."""
    state = state_from_ctx(ctx)

    if html:
        try:
            app_name = name or app_name_from_path(directory)
            steps = scaffold_html_app(
                directory, title=title or title_from_name(app_name)
            )
        except (OSError, ValueError) as exc:
            fail(str(exc))
            return
        if state.output == "json":
            emit(
                state,
                {
                    "directory": str(directory.resolve()),
                    "name": app_name,
                    "mode": "html",
                    "steps": steps,
                },
            )
            return
        for step in steps:
            console.print(f"[green]✓[/green] {step}")
        console.print()
        console.print(f"[bold]HTML app ready:[/bold] {directory.resolve()}")
        console.print(
            f"Next: edit index.html, then "
            f"`lemma apps deploy {app_name} {directory}/index.html`"
        )
        return

    try:
        selected_pod_id = pod or selected_pod(state, required=False)
        if not selected_pod_id:
            fail("No pod selected. Pass --pod or run `lemma pods` first.")
        app_name = name or app_name_from_path(directory)
        base_url = resolve_base_url(
            state.base_url,
            state.config,
            use_env=state.server_source == "env",
        )
        auth_url = resolve_auth_url(
            state.auth_url,
            state.config,
            use_env=state.server_source == "env",
        )
        log_rewrite = state.output != "json"
        options = AppScaffoldOptions(
            target_dir=directory,
            name=app_name,
            pod_id=selected_pod_id,
            api_url=_app_browser_url(
                base_url, env_key="VITE_LEMMA_API_URL", log=log_rewrite
            ),
            auth_url=_app_browser_url(
                auth_url, env_key="VITE_LEMMA_AUTH_URL", log=log_rewrite
            ),
            title=title or title_from_name(app_name),
            navigation=normalize_navigation(nav),
            agent_name=agent,
            chat_mode=normalize_chat_mode(chat_mode),
            members=members,
            search_config=load_search_config(search_config),
            theme_toggle=theme_toggle,
            install=install,
            registry=registry,
            style_preset=normalize_style_preset(style),
            template_source=template,
            sdk_path=sdk_path,
            proxy=proxy,
        )
        steps = scaffold_app(options)
    except (OSError, ValueError) as exc:
        fail(str(exc))
        return

    # Bind the folder to this pod on the active server so later `lemma` commands
    # target it automatically. Skipped under the read-only env server (a workspace sandbox).
    binding_path: Path | None = None
    if not state.server_read_only:
        values = {"LEMMA_POD_ID": selected_pod_id}
        org_id = selected_org(state, required=False)
        if org_id:
            values["LEMMA_ORG_ID"] = org_id
        try:
            binding_path = write_server_env(
                _bundle_root(options.target_dir), state.server, values
            )
        except OSError:
            binding_path = None

    if state.output == "json":
        emit(
            state,
            {
                "directory": str(options.target_dir.resolve()),
                "name": options.name,
                "steps": steps,
                "binding": str(binding_path) if binding_path else None,
            },
        )
        return

    for step in steps:
        console.print(f"[green]✓[/green] {step}")
    if binding_path:
        console.print(
            f"[green]✓[/green] Bound to pod on server '{state.server}' "
            f"([dim]{binding_path}[/dim])"
        )
    console.print()
    console.print(f"[bold]App scaffold ready:[/bold] {options.target_dir.resolve()}")
    console.print(f"Next: cd {options.target_dir.resolve()} && npm run dev")


@releases_app.command(
    "list",
    epilog=(
        "Examples:\n\n"
        "  lemma apps releases list dashboard\n"
        "  lemma apps releases list dashboard --all --json"
    ),
)
def list_app_releases(
    ctx: typer.Context,
    app: str = typer.Argument(...),
    pod: str | None = typer.Option(None, "--pod"),
    limit: int = typer.Option(50, "--limit", min=1),
    page_token: str | None = typer.Option(
        None, "--page-token", help="next_page_token from the previous page."
    ),
    all_pages: bool = typer.Option(
        False, "--all", help="Every release, paged to the end."
    ),
) -> None:
    """List an app's releases, newest first (the live one is marked).

    Each release has a preview_url that serves exactly that build.
    """
    state = state_from_ctx(ctx)

    def run(client, s):  # type: ignore[no-untyped-def]
        apps = pod_client(client, s, pod).apps
        if all_pages:
            return {"items": apps.list_all_releases(app, page_size=limit)}
        return apps.list_releases(app, limit=limit, page_token=page_token)

    result = run_with_client(ctx, run)
    if result is not None:
        emit(state, result)


@releases_app.command(
    "promote",
    epilog=("Examples:\n\n  lemma apps releases promote dashboard v6   # roll back"),
)
def promote_app_release(
    ctx: typer.Context,
    app: str = typer.Argument(...),
    release: str = typer.Argument(
        ..., help="Release number (7 or v7) or a prefix of its dist digest."
    ),
    pod: str | None = typer.Option(None, "--pod"),
) -> None:
    """Serve an existing release again -- a rollback, with no rebuild or upload.

    Only the app's current-release pointer moves; promote the newer release to
    undo it.
    """
    state = state_from_ctx(ctx)
    result = run_with_client(
        ctx,
        lambda client, s: pod_client(client, s, pod).apps.promote_release(app, release),
    )
    if result is not None:
        emit(state, result)
