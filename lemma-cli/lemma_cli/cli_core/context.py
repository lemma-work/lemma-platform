from __future__ import annotations

import os
import shlex
from typing import TYPE_CHECKING, Any, Callable
from uuid import UUID

from lemma_sdk.config import resolve_base_url
from lemma_sdk.errors import (
    LemmaAPIError,
    LemmaNotFoundError,
    LemmaPermissionError,
)

from .io import list_items, to_plain
from .state import (
    CliState,
    console,
    err_console,
    fail,
    humanize_error,
    update_config,
)

if TYPE_CHECKING:
    from lemma_sdk import Lemma


def _defaults(state: CliState) -> dict[str, Any]:
    defaults = state.config.setdefault("defaults", {})
    if not isinstance(defaults, dict):
        state.config["defaults"] = {}
        return state.config["defaults"]
    return defaults


def selected_org(
    state: CliState, explicit: str | None = None, *, required: bool = True
) -> str | None:
    runtime = (
        state.config.get("_runtime")
        if isinstance(state.config.get("_runtime"), dict)
        else {}
    )
    value = (
        explicit
        or runtime.get("org")
        or os.getenv("LEMMA_ORG_ID")
        or _defaults(state).get("org_id")
    )
    if required and not value:
        fail(
            "No organization selected. Run `lemma orgs`, pass --org, or set LEMMA_ORG_ID."
        )
    return str(value) if value else None


def selected_pod(
    state: CliState, explicit: str | None = None, *, required: bool = True
) -> str | None:
    runtime = (
        state.config.get("_runtime")
        if isinstance(state.config.get("_runtime"), dict)
        else {}
    )
    value = (
        explicit
        or runtime.get("pod")
        or os.getenv("LEMMA_POD_ID")
        or _defaults(state).get("pod_id")
    )
    if required and not value:
        fail(
            f"No pod bound for server '{state.server}'. Pass --pod, set LEMMA_POD_ID, "
            f"or create .lemma.{state.server}.env (run `lemma pods select` or `lemma app init`)."
        )
    return str(value) if value else None


def selected_conversation(
    state: CliState, explicit: str | None = None, *, required: bool = False
) -> str | None:
    runtime = (
        state.config.get("_runtime")
        if isinstance(state.config.get("_runtime"), dict)
        else {}
    )
    value = (
        explicit
        or runtime.get("conversation")
        or os.getenv("LEMMA_CONVERSATION_ID")
        or _defaults(state).get("conversation_id")
    )
    if required and not value:
        fail(
            "No conversation selected. Pass --conversation or set LEMMA_CONVERSATION_ID."
        )
    return str(value) if value else None


def chat_conversation(
    state: CliState, explicit: str | None = None, *, agent: str | None
) -> str | None:
    """The conversation a chat should post into, or None to start a new one.

    Narrower than ``selected_conversation`` on purpose. ``LEMMA_CONVERSATION_ID``
    is ambient: an agent sandbox sets it to the *calling* agent's own
    conversation, so that read commands (``conversations get/messages/stream``)
    can act on "this conversation" with no id. A chat is a send that starts a
    run; posting into the caller's own conversation makes the caller answer
    itself. `lemma chat builder -m "…"` from inside an agent did exactly that —
    the message never reached the builder. So chat never reads the env var.

    What still counts: an id typed on this command line (``--conversation`` or
    the global ``--conversation-id``), and — only when no agent is named — the
    default a person picked with ``lemma conversations select``. Naming an agent
    means "talk to that agent", which a saved default for some other
    conversation must not override.
    """
    runtime = (
        state.config.get("_runtime")
        if isinstance(state.config.get("_runtime"), dict)
        else {}
    )
    value = explicit or runtime.get("conversation")
    if not value and not agent:
        value = _defaults(state).get("conversation_id")
    return str(value) if value else None


def remember_org(
    state: CliState, org_id: str, *, clear_pod: bool = False
) -> dict[str, Any]:
    def mutate(config: dict[str, Any]) -> None:
        defaults = config.setdefault("defaults", {})
        previous_org = defaults.get("org_id")
        defaults["org_id"] = org_id
        if clear_pod and previous_org != org_id:
            defaults.pop("pod_id", None)

    return update_config(state, mutate)


def remember_pod(state: CliState, pod_id: str) -> dict[str, Any]:
    return update_config(
        state,
        lambda config: config.setdefault("defaults", {}).update({"pod_id": pod_id}),
    )


def remember_conversation(
    state: CliState, conversation_id: str | None
) -> dict[str, Any]:
    def mutate(config: dict[str, Any]) -> None:
        defaults = config.setdefault("defaults", {})
        if conversation_id:
            defaults["conversation_id"] = conversation_id
        else:
            defaults.pop("conversation_id", None)

    return update_config(state, mutate)


def render_session_selection(
    state: CliState,
    *,
    env: dict[str, str],
    label: str,
    name: str,
    command_hint: str,
    export_only: bool,
    saved: bool,
) -> None:
    """Render a session-scoped `select`: the active org/pod lives in the shell's
    env, so a `select` never mutates the shared config (unless --save-default).

    In ``-x`` (export) mode print ONLY the ``export …`` lines so the user can
    ``eval "$(lemma … select X -x)"``; otherwise print a human summary plus the
    eval one-liner. JSON output mode emits a structured payload for scripts.
    """
    exports = [
        f"export {key}={shlex.quote(value)}" for key, value in env.items() if value
    ]
    if export_only:
        for line in exports:
            print(line)  # noqa: T201 — eval-safe stdout, no rich markup
        return
    if state.output == "json":
        from .io import emit

        emit(state, {"selected": name, "env": env, "saved_default": saved})
        return
    console.print(
        f"[green]{label}[/green] [bold]{name}[/bold] [dim]— active for this shell only[/dim]"
    )
    if saved:
        console.print(f"[dim]also saved as this server's default {label}.[/dim]")
    console.print("[dim]apply to your shell:[/dim] " + f'eval "$({command_hint} -x)"')
    for line in exports:
        console.print(f"  [dim]{line}[/dim]")


#: One page of a name scan, and how many of them to walk. Bounded rather than
#: unbounded: the cost of `lemma --pod my-pod …` must not scale with how many
#: pods a mature org has, and past a thousand a name lookup is the wrong tool.
#: Matches `_MAX_POD_LOOKUP_PAGES` in commands/pods.py, which does the same walk
#: for the UUID case.
LOOKUP_PAGE_SIZE = 200
MAX_LOOKUP_PAGES = 5


def walk_lookup_pages(
    fetch: Callable[[str | None], object],
) -> tuple[list[dict[str, Any]], bool]:
    """Every item across at most `MAX_LOOKUP_PAGES` pages, and whether the walk
    stopped with more still to come.

    The second half is the point. A single page and a bare "not found" is a
    confident wrong answer — the caller can say how far it looked instead, which
    is the difference between a dead end and a hint.
    """
    items: list[dict[str, Any]] = []
    token: str | None = None
    for _page in range(MAX_LOOKUP_PAGES):
        response = fetch(token)
        items.extend(list_items(response))
        plain = to_plain(response)
        token = (
            (str(plain.get("next_page_token") or "") or None)
            if isinstance(plain, dict)
            else None
        )
        if not token:
            return items, False
    return items, True


def _matches(item: dict[str, Any], selector: str) -> bool:
    return selector in {
        str(item.get("id")),
        str(item.get("slug")),
        str(item.get("name")),
    }


def _searched_clause(count: int, truncated: bool) -> str:
    """Say what was actually looked at, when the walk did not see everything.

    A sentence appended to a complete message, not a parenthetical: "not found"
    and "not found in the part we looked at" are different answers, and the
    second one has an action attached.
    """
    if not truncated:
        return ""
    return f" Only the first {count} were searched — pass the id instead."


def resolve_org(client: Lemma, selector: str) -> dict[str, Any]:
    try:
        return client.orgs.get(selector).to_dict()
    except LemmaNotFoundError, LemmaPermissionError:
        # Only "it is not there / not yours" falls through to the slug scan. A
        # bare `except Exception` here turned an expired session, a 500 and a
        # dropped connection into "Organization not found", which sends the user
        # hunting for a typo that does not exist. Everything else propagates to
        # run_with_client, which names the status.
        pass
    orgs, truncated = walk_lookup_pages(
        lambda token: client.orgs.list(limit=LOOKUP_PAGE_SIZE, page_token=token)
    )
    for org in orgs:
        if _matches(org, selector):
            return org
    fail(f"Organization not found: {selector}.{_searched_clause(len(orgs), truncated)}")
    # fail() is NoReturn, but ruff's RET503 cannot see that; this line is for
    # the linter, not the reader.
    raise AssertionError("unreachable")


def selected_org_id(
    client: Lemma,
    state: CliState,
    explicit: str | None = None,
    *,
    required: bool = True,
) -> str | None:
    """The selected organization as the id the API takes.

    `--org`, LEMMA_ORG_ID and the stored default may name it by slug or name
    (`lemma orgs` shows all three); routes take the id, and a slug sent as-is
    came back "badly formed hexadecimal UUID string". An id costs nothing; a
    slug or name pays one lookup.
    """
    selector = selected_org(state, explicit, required=required)
    if not selector:
        return None
    try:
        return str(UUID(selector))
    except ValueError:
        return str(resolve_org(client, selector)["id"])


def resolve_pod(
    client: Lemma, state: CliState, selector: str, org: str | None = None
) -> dict[str, Any]:
    pod, problem = _find_pod(client, state, selector, org)
    if pod is None:
        fail(problem)
    return pod


def _find_pod(
    client: Lemma, state: CliState, selector: str, org: str | None = None
) -> tuple[dict[str, Any] | None, str]:
    """The pod ``selector`` names, or None and why it was not found.

    Reports rather than failing, so a caller with something to fall back on
    (``pod_org_id(strict=False)``) can carry on without an error printed for a
    pod it never needed.
    """
    try:
        return client.pods.get(selector).to_dict(), ""
    except LemmaNotFoundError, LemmaPermissionError:
        pass  # see resolve_org: only "not there / not yours" scans by slug

    org_id = selected_org_id(client, state, org, required=False)
    if not org_id:
        return (
            None,
            (
                "Pod lookup by slug needs an organization. Run `lemma orgs`, "
                "pass --org, or set LEMMA_ORG_ID."
            ),
        )
    # for_org is a view of this client -- same endpoint, credential and
    # connection pool. Constructing a second Lemma here opened a second pool
    # nobody closed and re-ran settings resolution, which can answer differently
    # from the client already in hand.
    scoped = client.for_org(str(org_id))
    pods, truncated = walk_lookup_pages(
        lambda token: scoped.pods.list(limit=LOOKUP_PAGE_SIZE, page_token=token)
    )
    for pod in pods:
        if _matches(pod, selector):
            return pod, ""
    return None, pod_lookup_error(selector, state) + _searched_clause(
        len(pods), truncated
    )


def pod_lookup_error(pod_id: str, state: CliState, exc: Exception | None = None) -> str:
    """A pod-not-found/forbidden message that names the server, so a folder pointed
    at the wrong server (or a stale ``LEMMA_POD_ID``) is obvious. Non 403/404 API
    errors fall through to the normal humanized message."""
    status = getattr(exc, "status_code", None) if exc is not None else None
    if exc is not None and status not in (None, 403, 404):
        return humanize_error(exc)
    base = resolve_base_url(
        state.base_url, state.config, use_env=state.server_source == "env"
    )
    return (
        f"Pod '{pod_id}' not found on server '{state.server}' ({base}). "
        "It may not exist there, or you may be pointed at the wrong server. "
        "Check LEMMA_POD_ID / LEMMA_SERVER (or .lemma.env), or run `lemma pods list`."
    )


def _runtime(state: CliState) -> dict[str, Any]:
    runtime = state.config.setdefault("_runtime", {})
    if not isinstance(runtime, dict):
        runtime = {}
        state.config["_runtime"] = runtime
    return runtime


#: Where `org_for` notes that ``_runtime["org"]`` came from the pod, not from
#: ``--org``: the two must stay apart, or the second call in one invocation
#: would read the pod's own org as a flag the user typed.
_ORG_FROM_POD = "org_from_pod"
#: Per-invocation memo of pod selector -> organization id. ``_runtime`` is
#: in-memory only (``save_config`` drops ``_`` keys), so this never outlives
#: the command.
_POD_ORGS = "pod_orgs"


def pod_org_id(
    client: Lemma, state: CliState, pod: str | None = None, *, strict: bool = True
) -> str | None:
    """The organization the selected pod belongs to, or None with no pod.

    One ``pods.get`` per pod per invocation. ``strict=False`` answers None for
    a pod that cannot be read rather than failing, for callers that have an
    organization to fall back on: a stale default pod must not break a command
    that never needed it.
    """
    selector = selected_pod(state, pod, required=False)
    if not selector or not hasattr(client, "pods"):
        return None
    memo = _runtime(state).setdefault(_POD_ORGS, {})
    if selector in memo:
        return memo[selector]
    try:
        try:
            UUID(selector)
            info = to_plain(client.pods.get(selector))
        except ValueError:
            # A name that matches no pod (a stale default) is reported, not
            # failed on here: a lenient caller falls back to its organization.
            info, problem = _find_pod(client, state, selector)
            if info is None:
                if not strict:
                    return None
                fail(problem)
    except LemmaAPIError as exc:
        if not strict:
            return None
        fail(pod_lookup_error(selector, state, exc))
    org = (
        info.get("organization_id") or info.get("org_id")
        if isinstance(info, dict)
        else None
    )
    memo[selector] = str(org) if org else None
    return memo[selector]


def _same_org(client: Lemma, selector: str, org_id: str) -> bool:
    """Whether an ``--org`` value (id, slug or name) names ``org_id``."""
    try:
        return str(UUID(selector)) == str(UUID(org_id))
    except ValueError:
        pass
    try:
        found = resolve_org(client, selector)
    except LemmaAPIError:
        return False
    return str(found.get("id")) == str(org_id)


def org_for(
    client: Lemma,
    state: CliState,
    explicit: str | None = None,
    *,
    pod: str | None = None,
) -> str:
    """The organization a command acts in, taken from its pod when it has one.

    Precedence: ``explicit`` or ``--org``; else the selected pod's own
    organization; else ``LEMMA_ORG_ID`` or the stored default. A pod lives in
    exactly one organization, so for anything addressed through a pod, its org
    is the right answer -- a stored default org that differs is a leftover
    from another project, not a choice. ``--org`` still wins, because it was
    typed for this command, but a mismatch is said out loud: an installation
    name or member looked up in the wrong org fails with a "not found" that
    hides the real cause.

    The answer is cached into ``_runtime`` so later ``selected_org`` calls in
    the same invocation see it.
    """
    runtime = _runtime(state)
    flag = explicit or (runtime.get("org") if not runtime.get(_ORG_FROM_POD) else None)
    pod_org = pod_org_id(
        client, state, pod, strict=not (flag or selected_org(state, required=False))
    )
    if flag:
        if pod_org and not _same_org(client, str(flag), pod_org):
            err_console.print(
                f"[yellow]warning[/yellow] --org {flag} is not the organization of "
                f"the selected pod ({pod_org}); using --org as given."
            )
        return str(flag)
    if pod_org:
        runtime["org"] = pod_org
        runtime[_ORG_FROM_POD] = True
        return pod_org
    org = selected_org(state, required=False)
    if org:
        return org
    fail(
        "No organization selected. Pass --org, set LEMMA_ORG_ID, or target a pod "
        "whose org can be resolved."
    )
    raise AssertionError("unreachable")  # see resolve_org: RET503 only


def org_client(client: Lemma, state: CliState, pod: str | None = None) -> Lemma:
    """``client`` scoped to the organization :func:`org_for` picks.

    For org-level lookups made on a pod's behalf -- an installation named for
    ``pod-add`` lives in the pod's organization, not the stored default's.
    """
    if not hasattr(client, "for_org"):
        return client
    return client.for_org(org_for(client, state, pod=pod))
