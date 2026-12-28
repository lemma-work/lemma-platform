"""`browser`: drive the agent's browser from a run whose shell is on the Mac.

The browser the person watches is driven with the `agent-browser` CLI.
Ordinarily that is just a command line the agent runs through
`exec_command`, which is why no typed browser tools exist. Host execution
(docs/architecture/desktop-host-execution.md) breaks that assumption: the
run's shell is on the user's Mac, or, for a coding agent, Lemma's shell is
withheld entirely.

So this one tool runs exactly one `agent-browser` invocation where the
browser is, with the same session, clocks and output shaping `exec_command`
gives. Where that is comes from the one seam every browser path asks
(`workspace.contracts.browser.host_browser_for`):

- **On the Mac** (Desktop's default): headless Chrome the Agent Host runs.
  The command runs in the run's own host workspace, where the Agent Host has
  put a pinned `agent-browser` on `PATH`, pointed at that Chrome; a
  screenshot lands in the working folder.
- **In the VM** (the opt-in Linux sandbox): the user's VM workspace -- the
  sandbox that keeps its own id and holds the browser -- under the capture
  lock `save-webpage` takes.

It is not a shell: the arguments are split and re-quoted, so nothing but
`agent-browser` can run through it.

Offered only on runs whose commands execute on the host, and only to agents
that could drive the browser before (they have the workspace CLI); see
`services/tool_catalog`.
"""

from __future__ import annotations

import shlex
from typing import Optional

from pydantic import BaseModel, Field

from app.modules.agent.infrastructure.tools.responses import TOOL_COMMENT_DESC
from app.modules.agent.domain.context import ToolContext
from app.modules.agent.domain.tools import ToolGroup, ToolPolicy, tool
from app.modules.agent.infrastructure.tools.workspace_cli.models import (
    ExecCommandRequest,
    ExecCommandResult,
)
from app.modules.agent.infrastructure.tools.workspace_cli.workspace_cli import (
    exec_command_internal,
)
from app.modules.agent.infrastructure.tools.browser.placement import (
    host_browser_of_run,
)
from app.modules.workspace.contracts.linux_sandbox import (
    NO_BROWSER_WITHOUT_LINUX_SANDBOX,
    linux_sandbox_off,
)

AGENT_BROWSER = "agent-browser"

# The lock `save-webpage` holds for the length of one capture. Every command of
# a capture acts on whatever tab the shared session is bound to *now*, so a
# command from here landing mid-capture switched the tab under it, and the
# capture saved the wrong page under the right name.
_CAPTURE_LOCK = "/tmp/lemma-capture.lock"
_CAPTURE_LOCK_WAIT_SECONDS = 45
_LOCK_BUSY_EXIT = 75
_DEFAULT_TIMEOUT_SECONDS = 60


class BrowserCommandRequest(BaseModel):
    args: str = Field(
        description=(
            "The `agent-browser` arguments, as on its command line: "
            "`open https://example.com`, `snapshot -i`, `click @e3`, "
            "`screenshot shots/page.png`."
        )
    )
    comment: Optional[str] = Field(default=None, description=TOOL_COMMENT_DESC)
    timeout_seconds: Optional[int] = Field(
        default=None,
        ge=10,
        le=600,
        description=(
            "How long to wait for the command, instead of the default "
            f"{_DEFAULT_TIMEOUT_SECONDS}s."
        ),
    )


def browser_argv(args: str) -> list[str]:
    """The `agent-browser` command line these arguments make. Raises ValueError."""
    argv = shlex.split(args)
    if argv and argv[0] == AGENT_BROWSER:
        argv = argv[1:]
    if not argv:
        raise ValueError("give the agent-browser arguments, e.g. `open <url>`")
    return [AGENT_BROWSER, *argv]


def locked_command(argv: list[str], *, timeout_seconds: int | None) -> str:
    """``argv`` run while holding the capture lock.

    The wait stays inside this call's own patience: a command still queued when
    the call gave up would otherwise run later, unasked -- a click landing
    after the agent had moved on. ``-o`` keeps the lock from leaking into a
    daemon the command starts, which is what once held it for the life of a
    sandbox.
    """
    patience = timeout_seconds or _DEFAULT_TIMEOUT_SECONDS
    wait = max(1, min(_CAPTURE_LOCK_WAIT_SECONDS, patience - 10))
    return shlex.join(
        [
            "flock",
            "-o",
            "-w",
            str(wait),
            "-E",
            str(_LOCK_BUSY_EXIT),
            _CAPTURE_LOCK,
            *argv,
        ]
    )


_MAC_BROWSER_AWAY = (
    "The browser on this Mac cannot be reached right now -- its Agent Host may "
    "have disconnected. Try the command again once it is back."
)


async def _no_project(*_args: object, **_kwargs: object) -> None:
    """A browser command needs no repository cloned for it."""


async def browser_command_internal(
    ctx: ToolContext,
    request: BrowserCommandRequest,
    *,
    runtime=None,
    place=host_browser_of_run,
) -> ExecCommandResult:
    """``place`` says where this run's browser is (`host_browser_of_run`)."""
    try:
        argv = browser_argv(request.args)
    except ValueError as exc:
        return ExecCommandResult(success=False, error=f"Invalid arguments: {exc}")
    placed = await place(ctx)
    if placed is not None:
        _browser, host_ctx = placed
        # No capture lock: `web_fetch` renders the Mac's pages in a tab of its
        # own over CDP, so nothing here can switch a capture's tab under it.
        return await exec_command_internal(
            host_ctx,
            ExecCommandRequest(
                cmd=shlex.join(argv),
                comment=request.comment,
                timeout_seconds=request.timeout_seconds,
            ),
            runtime=runtime,
            prepare_project=_no_project,
        )
    if getattr(ctx, "browser_on_the_mac", None):
        # Settled on the Mac for this run, and the Mac's browser is not there
        # now. Not the VM's instead: its screenshots would land in the VM, and
        # the run reads the paths it was told about on the Mac.
        return ExecCommandResult(success=False, error=_MAC_BROWSER_AWAY)
    if linux_sandbox_off():
        # Not the Mac's, and there is no VM's: say which switch would fix it.
        return ExecCommandResult(success=False, error=NO_BROWSER_WITHOUT_LINUX_SANDBOX)
    # The VM workspace, whatever this run's own shell is: dropping the host
    # workspace from a copy of the context is what routes it there.
    vm_ctx = ctx.model_copy(update={"host_workspace": None})
    result = await exec_command_internal(
        vm_ctx,
        ExecCommandRequest(
            cmd=locked_command(argv, timeout_seconds=request.timeout_seconds),
            comment=request.comment,
            timeout_seconds=request.timeout_seconds,
        ),
        runtime=runtime,
        prepare_project=_no_project,
    )
    if result.exit_code == _LOCK_BUSY_EXIT and not (result.stdout or "").strip():
        return result.model_copy(
            update={
                "success": False,
                "error": (
                    "The browser is busy saving a page for `web_fetch`, so this "
                    "command was not run. Try it again in a moment."
                ),
            }
        )
    return result


async def browser(
    ctx: ToolContext,
    request: BrowserCommandRequest,
) -> ExecCommandResult:
    """
    Drive the browser the person watches in Lemma, with `agent-browser`.

    One `agent-browser` command per call, e.g. `open https://localhost:3000`,
    `snapshot -i`, `click @e2`, `fill @e5 "text"`,
    `screenshot shots/shot.png`. Load the `browser` skill for the full command
    set. Save a screenshot under a relative path: it lands in your working
    folder, where `view_image(workspace_file_path=...)` reads it. (On an install
    that keeps the browser in Lemma's Linux VM, a relative path lands in the
    VM; give an absolute path under `/home/user/` there instead.) A dev server you started
    opens at the same `localhost` URL.

    Not a shell: only `agent-browser` runs, and pipes or `&&` are passed to it
    as arguments.
    """
    return await browser_command_internal(ctx, request)


SPECS = (tool(browser, ToolGroup.VM_BROWSER, ToolPolicy(kind="sandbox")),)
