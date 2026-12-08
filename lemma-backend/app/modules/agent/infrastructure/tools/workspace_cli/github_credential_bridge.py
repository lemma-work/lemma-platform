"""Session-scoped GitHub credential delivery for `git`/`gh` CLI use in a workspace.

Every other connector's credential is used exclusively through the in-process
tool-call proxy (`agent/infrastructure/tools/connectors/`): the account is resolved and the
raw token is used server-side to make one HTTP call, and it never enters the
sandbox. That doesn't work for `git`/`gh`, which are open-ended shell tools --
the credential material has to actually be present inside the sandbox for the
shell to use it.

This mirrors the workspace module's own existing pattern for its own
delegated identity token (`WorkspaceSandboxService.get_env_vars` mints a
short-lived `LEMMA_TOKEN` once per session) and the sandbox runtime's stated design
principle that dynamic credentials belong to a session, never to a sandbox's
persisted profile: the token is written once per session into `/tmp` (which
does not survive a workspace recreation, unlike the durable home
volume), re-provisioned periodically rather than trusted forever, and never
returned to the caller, logged, or placed in a tool-result string.

Into *that session's* directory under `/tmp`, and configured through files the
session's own environment names (see `workspace/contracts/session_config`).
A person has one sandbox and every agent session of theirs runs in it, so a
credential file or a `git config --global` shared by the sandbox was whichever
session wrote last: one conversation's push went out as the account another
had just resolved. Nothing here writes global git config any more.

Which account is written is decided in ``github_credential``; this module only
puts the answer in the session.
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from uuid import UUID

from app.core.authorization.current import reset_current_context, set_current_context
from app.core.authorization.context import Context
from app.core.infrastructure.db.session import async_session_maker
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.infrastructure.db.uow_factory import SessionUnitOfWorkFactory
from app.core.infrastructure.redis.client import get_redis
from app.core.config import settings
from app.core.log.log import get_logger
from app.modules.agent.domain.context import ToolContext
from app.modules.agent.infrastructure.tools.authority import tool_authorization_context
from app.modules.agent.infrastructure.tools.workspace_cli.github_credential import (
    AppGitHelper,
    GithubRefusal,
    MintAppGit,
    _GithubCredential,
    _ResolveConnector,
    github_credential_as,
)
from app.modules.connectors.contracts.git_credentials import (
    GH_HOSTS_NAME as _GH_HOSTS_NAME,
    app_git_helper_script,
    app_gitconfig,
    gh_hosts,
    git_credential_store,
    gitconfig,
)
from app.modules.workspace.contracts.session_config import (
    SESSION_CONFIG_ROOT,
    session_config_dir,
    session_gh_config_dir,
    session_git_credentials_path,
    session_gitconfig_path,
)

if TYPE_CHECKING:
    from redis.asyncio import Redis

    from app.modules.agent.infrastructure.tools.workspace_cli.github_loan import (
        BorrowedLoan,
        LoanCheck,
    )

logger = get_logger(__name__)


#: Named again by ``github_loan`` and ``sandbox_borrowers``, which load only
#: once a session borrows (``test_github_loan`` holds them together).
_MARKER_KEY_PREFIX = "workspace:github-credentials:v1"
# How long a copy of the token written into the sandbox may be trusted.
#
# This used to be a flat 45 minutes, reasoning that "GitHub OAuth App tokens do
# not expire on their own". That is true of an OAuth App and false here: this
# connector is a GitHub *App* -- `services/auth/github_app.py` exists precisely
# because it is -- and its user tokens expire in eight hours. The marker was
# therefore not expiry handling at all, and the bridge re-wrote the same dead
# token into the workspace every 45 minutes once it went stale.
#
# So the ceiling stays as the safety net it was described as (an account
# disconnected upstream, a token revoked -- neither of which changes an expiry),
# and the actual expiry, when the provider states one, is what bounds it.
_PROVISIONED_TTL_SECONDS = 45 * 60
#: Twice the longest a live session goes without its credential being rewritten.
_STALE_SESSION_MINUTES = 2 * _PROVISIONED_TTL_SECONDS // 60
# Re-provision this far before the token dies, so a command that starts just
# inside the window does not run past it.
_EXPIRY_SKEW_SECONDS = 5 * 60
# Below this there is nothing worth writing: whatever we put in the sandbox
# would be dead before it was used.
_MIN_PROVISION_SECONDS = 30
# A failed resolution (no connected account, not authorized) is cached too, so
# a session running several git commands in a row doesn't repeat the same DB
# round trip and authorization check for every single one of them.
_UNAVAILABLE_TTL_SECONDS = 5 * 60
# A session given somebody else's account is marked with the loan, re-checked
# against the whole pod-account rule on each later git command (`github_loan`).

# Matches a `git`/`gh` invocation as a whole word at the start of the command
# or after a shell separator -- good enough to gate a cheap, idempotent setup
# step. False negatives (git invoked indirectly through a script) just mean
# the command fails with its own native auth error, same as it would without
# this bridge at all.
_GIT_COMMAND_PATTERN = re.compile(r"(?:^|[;&|(]|\s)(?:git|gh)\s")

# The same question asked of Python source, where there is no command line to
# read. An agent that shells out to git from `execute_python` needs the same
# credential file as one that types it into a shell, and used to get it only if
# something else in the session had already provisioned -- so the very first git
# call of a session failed if it happened to be made this way.
#
# Matched inside string literals on purpose: that is where a command being
# handed to `subprocess` lives. Wrong guesses are cheap in both directions -- a
# false positive provisions a file nothing reads, a false negative fails with
# git's own auth error exactly as it does today.
_GIT_IN_SOURCE_PATTERN = re.compile(
    r"""["'\s(\[]\s*(?:git|gh)(?:\s|["'])|\bgitpython\b|\bdulwich\b""",
    re.IGNORECASE,
)


def looks_like_git_command(cmd: str) -> bool:
    return bool(_GIT_COMMAND_PATTERN.search(cmd))


def source_may_use_git(code: str) -> bool:
    """Whether this Python is likely to reach GitHub before it finishes."""
    return bool(_GIT_IN_SOURCE_PATTERN.search(code or ""))


async def ensure_github_credentials(
    ctx: ToolContext,
    workspace_session,
    *,
    redis: "Redis | None" = None,
    resolve_credential: Callable[
        [ToolContext],
        Awaitable["_GithubCredential | AppGitHelper | GithubRefusal | None"],
    ]
    | None = None,
    sandbox_use_allowed: "LoanCheck | None" = None,
) -> str | None:
    """Provision a session-scoped GitHub credential file, once per session/TTL.

    Returns a notice for the agent when the pod connector refused -- once, on
    the call that found out; the refusal is cached like any other
    unavailability, so the commands after it say nothing more.

    Also configures a git commit identity (`user.name`/`user.email`) from the
    connected account so an agent never has to discover and set this itself
    before its first commit -- the exact manual step this function exists to
    make unnecessary.

    Only a refusal (the pod connector's typed answer, or no token on the
    account) is treated as a stable result worth caching as unavailable. Any other failure (Redis or
    DB unreachable, a write to the sandbox failing) is left uncached so the
    next git-looking command retries rather than being permanently treated as
    unavailable for the rest of the session -- and, deliberately, is not
    swallowed here: the caller decides whether a broken credential bridge
    should still let the underlying `git`/`gh` command run without
    credentials (it should -- see `exec_command_internal`), which requires
    letting the exception surface up to it rather than hiding it in this
    function.
    """
    session_id = workspace_session.session_id
    if not session_id:
        return None

    # Both collaborators are arguments so a test can watch this function's own
    # decisions -- the marker key, which outcome is cacheable, what lands in
    # the two files -- instead of replacing them inside it. Resolved after the
    # session check, so no client is built for a call that does nothing.
    if redis is None:
        redis = get_redis(url=settings.redis_url)
    if resolve_credential is None:
        resolve_credential = _resolve_github_credential
    # Per session only: which account is written is the pod connector's
    # decision for the person acting, never something a conversation names.
    marker_key = f"{_MARKER_KEY_PREFIX}:{session_id}"
    marker = await redis.get(marker_key)
    took_back = False
    if marker is not None:
        from app.modules.agent.infrastructure.tools.workspace_cli.github_loan import (
            MarkerVerdict,
            settle_marker,
        )

        verdict = await settle_marker(
            marker.decode() if isinstance(marker, bytes) else str(marker),
            workspace_session=workspace_session,
            session_id=session_id,
            marker_key=marker_key,
            redis=redis,
            still_holds=sandbox_use_allowed,
            unavailable_ttl_seconds=_UNAVAILABLE_TTL_SECONDS,
        )
        if verdict is MarkerVerdict.KEEP:
            return None
        if verdict is MarkerVerdict.WITHDRAWN:
            return _SANDBOX_USE_WITHDRAWN.notice()
        took_back = True

    credential = await resolve_credential(ctx)
    if isinstance(credential, AppGitHelper):
        return await _provision_app_helper(
            workspace_session,
            session_id,
            credential,
            redis=redis,
            marker_key=marker_key,
        )
    if not isinstance(credential, _GithubCredential):
        await redis.set(marker_key, "unavailable", ex=_UNAVAILABLE_TTL_SECONDS)
        if credential is not None:
            return credential.notice()
        return _SANDBOX_USE_WITHDRAWN.notice() if took_back else None

    credentials_path = session_git_credentials_path(session_id)
    gh_hosts_path = f"{session_gh_config_dir(session_id)}/{_GH_HOSTS_NAME}"
    await workspace_session.write_file(
        credentials_path, git_credential_store(credential).encode()
    )
    # Same credential, in the form `gh` reads. Written rather than passed
    # through a shell command so the token never appears in an argument list.
    await workspace_session.write_file(gh_hosts_path, gh_hosts(credential).encode())
    # The helper and the commit identity, as a file this session's git
    # includes (see `session_config_env`) rather than `git config --global`,
    # which every session in the sandbox shares. No token in it.
    await workspace_session.write_file(
        session_gitconfig_path(session_id),
        gitconfig(credential, credentials_path).encode(),
    )

    await _lock_down(workspace_session, session_id, credentials_path, gh_hosts_path)

    loan = _loan_of(credential, ctx)
    if loan is not None:
        from app.modules.connectors.contracts.sandbox_borrowers import (
            note_sandbox_borrower,
        )

        # Before the marker: a withdrawal landing between the two then finds
        # this session, rather than missing a copy the marker vouches for.
        await note_sandbox_borrower(
            redis, pod_account_id=loan.pod_account_id, session_id=session_id
        )
    marker_value = loan.marker() if loan is not None else "provisioned"
    await redis.set(marker_key, marker_value, ex=_provisioned_ttl(credential))
    return None


#: The App's credential helper, in the session's own directory.
_APP_HELPER_NAME = "git-credential-lemma-app.py"


async def _provision_app_helper(
    workspace_session,
    session_id: str,
    helper: AppGitHelper,
    *,
    redis: "Redis",
    marker_key: str,
) -> str | None:
    """Sign the session's git in as the App: a helper that asks Lemma for a
    token on each repository git reaches, and no token on disk for git.

    `gh` gets the App's token on the conversation's repository when it names
    one; otherwise its hosts file is emptied, so nothing an earlier
    provisioning wrote for it outlives this one. An account's credential file
    from earlier in the session is emptied the same way.
    """
    credentials_path = session_git_credentials_path(session_id)
    gh_hosts_path = f"{session_gh_config_dir(session_id)}/{_GH_HOSTS_NAME}"
    script_path = f"{session_config_dir(session_id)}/{_APP_HELPER_NAME}"
    await workspace_session.write_file(
        script_path, app_git_helper_script(helper).encode()
    )
    await workspace_session.write_file(credentials_path, b"")
    await workspace_session.write_file(
        gh_hosts_path, gh_hosts(helper.gh).encode() if helper.gh else b""
    )
    await workspace_session.write_file(
        session_gitconfig_path(session_id),
        app_gitconfig(helper, script_path).encode(),
    )
    await _lock_down(
        workspace_session, session_id, credentials_path, gh_hosts_path, script_path
    )
    await redis.set(marker_key, "provisioned", ex=_provisioned_ttl(helper))
    return None if helper.gh is not None else _APP_GH_WITHOUT_REPOSITORY


_APP_GH_WITHOUT_REPOSITORY = (
    "[workspace notice] git signs in to GitHub as the organization's GitHub "
    "App here, one repository at a time: clone, fetch and push work on any "
    "repository the App is installed on. `gh` has no token in this workspace, "
    "because it names no repository: open pull requests and comment through "
    "the GitHub connector's operations."
)


async def _lock_down(workspace_session, session_id: str, *files: str) -> None:
    """Only the sandbox's user reads the session's credential files, and
    directories of ended sessions go."""
    session_dir = session_config_dir(session_id)
    await workspace_session.exec_command(
        cmd=" && ".join(
            [
                f"chmod 700 {shlex.quote(session_dir)}",
                f"chmod 700 {shlex.quote(session_gh_config_dir(session_id))}",
                *(f"chmod 600 {shlex.quote(path)}" for path in files),
                # Other sessions' directories nobody has refreshed in
                # `_STALE_SESSION_MINUTES` are of sessions that ended: a live
                # one is rewritten well within that. Nothing else ever removes
                # them, and each held a GitHub credential readable to any
                # process in the sandbox. This one's was just written.
                # In a subshell, so a failed sweep never hides a failed chmod.
                (
                    f"(find {shlex.quote(SESSION_CONFIG_ROOT)} -mindepth 1 "
                    f"-maxdepth 1 -type d -mmin +{_STALE_SESSION_MINUTES} "
                    "-exec rm -rf {} + 2>/dev/null || true)"
                ),
            ]
        ),
        timeout=15,
    )


_SANDBOX_USE_WITHDRAWN = GithubRefusal(
    code="SHARED_ACCOUNT_NOT_FOR_SANDBOX",
    status_code=403,
    message=(
        "the account this pod's 'github' connector lent this workspace is no "
        "longer available to it here -- its owner stopped allowing it inside "
        "sandboxes or sharing it with you, or the connector now runs as another "
        "account -- so its token was removed from this workspace. Use the "
        "GitHub connector operations instead."
    ),
)


def _loan_of(credential: _GithubCredential, ctx: ToolContext) -> "BorrowedLoan | None":
    if credential.borrowed_pod_account_id is None:
        return None
    from app.modules.agent.infrastructure.tools.workspace_cli.github_loan import (
        BorrowedLoan,
    )

    return BorrowedLoan(
        pod_account_id=credential.borrowed_pod_account_id,
        pod_id=ctx.pod_id,
        borrower=credential.borrower_user_id or ctx.user_id,
    )


def _provisioned_ttl(credential: "_GithubCredential | AppGitHelper") -> int:
    """How long the copy in the sandbox may be trusted before it is rewritten.

    The provider's own expiry when there is one, less a margin so a command
    starting just inside the window does not run past it; the flat ceiling
    otherwise, which is all a non-expiring credential needs.
    """
    if credential.expires_at is None:
        return _PROVISIONED_TTL_SECONDS
    remaining = (credential.expires_at - datetime.now(timezone.utc)).total_seconds()
    usable = int(remaining) - _EXPIRY_SKEW_SECONDS
    return max(_MIN_PROVISION_SECONDS, min(_PROVISIONED_TTL_SECONDS, usable))


async def _resolve_github_credential(
    ctx: ToolContext,
    *,
    uow_factory: Callable[[], AbstractAsyncContextManager[SqlAlchemyUnitOfWork]]
    | None = None,
    # Resolved at call time, not bound here. A default is evaluated once, at
    # import, so a test that replaces `tool_authorization_context` on its own
    # module never reaches this -- and the test passes anyway, because the real
    # collaborator failing looks like the fake one failing.
    delegated_context: Callable[[SqlAlchemyUnitOfWork, ToolContext], Awaitable[Context]]
    | None = None,
    resolve_connector: _ResolveConnector | None = None,
    refresh_credentials: Callable[
        [SqlAlchemyUnitOfWork, object, UUID], Awaitable[dict[str, object] | None]
    ]
    | None = None,
    mint_app_git: MintAppGit | None = None,
    identify_app: Callable[[], Awaitable[object]] | None = None,
) -> _GithubCredential | AppGitHelper | GithubRefusal | None:
    """The token of the account the pod's `github` connector resolves to.

    Or, for a `github` running as the organization's GitHub App, the helper
    that signs git in as the App one repository at a time
    (``git_app_credentials``).

    Resolved as the run's actor -- a named agent as its person intersected
    with its own grants, the assistant as the person -- through the same
    resolver as every connector operation, so the pod connector's mode decides
    the account and its typed refusals come back as a `GithubRefusal`.

    Only the acting person's own account is written into a sandbox, or a
    shared one whose owner ticked "allow use inside sandboxes". A token there
    is readable by every later command, and a SHARED connector's account
    belongs to somebody who shared it for operations run through Lemma -- a
    shell holding it is a further thing only they can allow (design §3.8).

    The unit of work and the connector collaborators are arguments so this can
    be exercised without a database.
    """
    if uow_factory is None:
        uow_factory = SessionUnitOfWorkFactory(async_session_maker)

    async with uow_factory() as uow:
        auth_ctx = await (delegated_context or tool_authorization_context)(uow, ctx)
        token = set_current_context(auth_ctx)
        try:
            return await github_credential_as(
                uow,
                auth_ctx,
                pod_id=ctx.pod_id,
                user_id=ctx.user_id,
                resolve_connector=resolve_connector,
                refresh_credentials=refresh_credentials,
                repository=ctx.workspace_repo,
                mint_app_git=mint_app_git,
                identify_app=identify_app,
            )
        finally:
            reset_current_context(token)
