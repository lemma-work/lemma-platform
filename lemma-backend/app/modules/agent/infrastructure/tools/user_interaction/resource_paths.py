"""Whether the pod file a ``display_resource`` call names is there to show.

Checked when the agent calls, not when somebody opens the result: the agent
can still fix a missing or broken file; the person reading later cannot.
"""

from __future__ import annotations

from app.core.domain.errors import DomainError
from app.core.widget_html_validation import validate_widget_html
from app.modules.agent.domain.context import ToolContext
from app.modules.agent.infrastructure.tools.tool_errors import safe_described_error
from app.modules.agent.infrastructure.tools.user_interaction.models import (
    DisplayResourceRequest,
    DisplayResourceType,
)


async def resource_path_error(
    ctx: ToolContext, request: DisplayResourceRequest
) -> str | None:
    """Why the pod file this request names cannot be shown, or None."""
    if not request.path:
        return None
    if request.type == DisplayResourceType.WIDGET:
        return await _widget_file_error(ctx, request.path)
    if request.type == DisplayResourceType.FILE:
        return await _pod_file_error(ctx, request.path)
    return None


async def _widget_file_error(ctx: ToolContext, path: str) -> str | None:
    """Why this pod file cannot be the widget, or None when it can.

    The whole point of a file-backed widget is that it can be fixed by editing
    the file, so the checks that applied to an inline fragment apply here too --
    and they are worth more here, because the author is still in the loop.
    """
    # Imported here, as they were in the tool module: loading the
    # user-interaction tools does not load the pod-data stack.
    from app.modules.agent.infrastructure.tools.pod.pod_common import resolve_pod_path
    from app.modules.agent.infrastructure.tools.pod.pod_data_access import pod_services

    resolved = resolve_pod_path(ctx, path)
    try:
        async with pod_services(ctx) as services:
            _, raw = await services.file.download_file_content_by_path(
                services.ctx.pod_id, resolved, services.ctx
            )
    except DomainError as problem:
        # Missing, or not this agent's to read. Both are things it can act on
        # from here, which is the whole reason this check runs now and not at
        # serve time. An infrastructure failure is neither, and propagates.
        return (
            f"No readable pod file at '{resolved}'. Write the widget's HTML "
            "there with pod_write_file first "
            f"({safe_described_error(problem)})."
        )
    try:
        source = raw.decode("utf-8")
    except UnicodeDecodeError:
        return f"'{resolved}' is not text, so it cannot be a widget's source."
    errors = validate_widget_html(source)
    if errors:
        return f"Invalid WIDGET source at '{resolved}': " + " ".join(errors)
    return None


def _as_written_by_renderers(path: str) -> str:
    """The path the surfaces will link to: they forgive backslashes, doubled
    slashes and a ``/pod`` prefix, so the check must too."""
    normalized = path.replace("\\", "/").strip()
    while "//" in normalized:
        normalized = normalized.replace("//", "/")
    if normalized == "/pod" or normalized.startswith("/pod/"):
        normalized = normalized[len("/pod") :] or "/"
    return normalized


async def _pod_file_error(ctx: ToolContext, path: str) -> str | None:
    """Why there is nothing at this pod path to show, or None when there is.

    Unchecked, a path the agent had not uploaded yet answered "ready for
    display", the agent told the person to look at it, and the chat showed a
    broken card -- or, for a screenshot it had only viewed itself, nothing.
    """
    # Imported here, as they were in the tool module: loading the
    # user-interaction tools does not load the pod-data stack.
    from app.modules.agent.infrastructure.tools.pod.pod_common import resolve_pod_path
    from app.modules.agent.infrastructure.tools.pod.pod_data_access import pod_services

    resolved = resolve_pod_path(ctx, _as_written_by_renderers(path))
    try:
        async with pod_services(ctx) as services:
            await services.file.get_file_by_path(
                services.ctx.pod_id, resolved, services.ctx
            )
    except DomainError as problem:
        return (
            f"No readable pod file at '{resolved}'. Upload it first "
            "(`lemma files upload <local file> <pod path>`), then display that "
            f"path ({safe_described_error(problem)})."
        )
    return None
