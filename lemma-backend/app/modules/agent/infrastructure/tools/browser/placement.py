"""Which browser a run's browser work goes to: the Mac's, or the VM's.

The workspace decides where the person's browser is (`host_browser_for`, the
one seam the live view and the sign-in checks ask too). A run can only use
the Mac's from a workspace on that Mac: `agent-browser` runs there, under the
Agent Host's Seatbelt, with the browser's address in its environment, and a
screenshot lands in the run's folder.

- A run whose commands execute on the Mac (`host_workspace`) uses its own.
- A coding-agent run on the Mac (`host_runs_native_commands`) has no Lemma
  workspace of its own: its shell is its own. The conversation's host
  workspace is opened for the browser instead, on the Mac the browser is on.
  That run already executes on that Mac by the same rule
  (`host_execution_selection`), so this widens nothing it could reach.
"""

from __future__ import annotations

from dataclasses import replace
from uuid import UUID

from app.modules.agent.domain.context import ToolContext
from app.modules.workspace.contracts.browser import host_browser_for


async def _open_conversation_workspace(ctx: ToolContext, host_id: UUID):
    """The conversation's host workspace on ``host_id``, opened (or reopened)
    with the folder its first open used."""
    from app.modules.agent.agent_host.api import host_folder_for
    from app.modules.workspace.contracts.host_execution import open_host_workspace

    folder = await host_folder_for(ctx.conversation_id)
    if folder is None:
        return None
    workspace = await open_host_workspace(
        owner_id=ctx.user_id,
        conversation_id=ctx.conversation_id,
        host_id=host_id,
        day=folder.day,
        slug=folder.slug,
        root_hint=folder.root_hint,
    )
    return replace(workspace, host_id=host_id)


async def _usable_host(ctx: ToolContext) -> UUID | None:
    from app.modules.agent.agent_host.api import host_execution_host_id

    return await host_execution_host_id(ctx.user_id, ctx.conversation_id)


async def on_the_mac(
    ctx: ToolContext,
    *,
    find_host=_usable_host,
    open_workspace=_open_conversation_workspace,
) -> ToolContext:
    """``ctx``, with the host workspace a coding-agent run's files are in.

    A coding agent on the Mac (`host_runs_native_commands`) writes its files
    there, in the conversation's folder, so a tool that reads or saves one for
    it -- `view_image`, `generate_image`, a preview of a server it started --
    has to look there rather than in a VM that never saw them. Every other run
    is returned as it was: its commands are on the Mac already
    (`host_workspace`) or in the VM.
    """
    if ctx.host_workspace is not None or not ctx.host_runs_native_commands:
        return ctx
    host_id = await find_host(ctx)
    if host_id is None:
        return ctx
    opened = await open_workspace(ctx, host_id)
    if opened is None:
        return ctx
    return ctx.model_copy(update={"host_workspace": opened})


async def host_browser_of_run(
    ctx: ToolContext,
    *,
    find=host_browser_for,
    open_workspace=_open_conversation_workspace,
):
    """``(browser, ctx)`` when this run drives the browser on the Mac: the
    browser, and the context whose host workspace its commands run in. None
    for the VM's browser.

    The Mac the seam names has to be the run's own: a run pinned to another
    of the person's Macs is not sent to this one's. ``find`` is the
    workspace's seam; ``open_workspace`` opens a coding-agent run's.
    """
    host = ctx.host_workspace
    if host is None and not ctx.host_runs_native_commands:
        return None
    browser = await find(ctx.user_id)
    if browser is None:
        return None
    if host is None:
        opened = await open_workspace(ctx, browser.host_id)
        if opened is None:
            return None
        host = opened
    elif host.host_id is not None and host.host_id != browser.host_id:
        return None
    # A browser-only copy: the agent's own `machine:` routes its shell, and a
    # named machine would send this command to that machine's session instead
    # of the Mac the browser is on.
    return browser, ctx.model_copy(update={"host_workspace": host, "machine": None})


__all__ = ["host_browser_of_run", "on_the_mac"]
