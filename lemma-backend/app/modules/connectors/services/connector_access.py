"""``connector.read`` against ``connector.use``, once the operation is known.

A call is authorized in two steps. Before the operation is looked up, the
caller needs at least ``connector.read`` (``PodConnectorResolver.resolve_any``
with ``access="read"``): the account half is picked the same either way. Once
the operation has resolved, ``require_call_access`` asks ``connector.use``
unless this call only reads -- by the operation's stored label, or for the raw
passthrough by the method it names. An operation with no label fails closed.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.core.authorization.context import Context, ResourceRef
from app.core.authorization.permissions import Permissions
from app.modules.connectors.domain.operation_access import (
    READ,
    ConnectorAccess,
    call_access,
)
from app.modules.connectors.domain.pod_connector import PodConnectorEntity
from app.modules.connectors.domain.pod_connector_errors import (
    ConnectorUseRefusedError,
)
from app.modules.connectors.services.pod_connector_resolution import (
    PodConnectorResolver,
)


async def held_access(
    ctx: Context, pod_connector: PodConnectorEntity
) -> ConnectorAccess | None:
    """What ``ctx`` may run through ``pod_connector``: every operation
    (``write``), the read-only ones (``read``), or nothing."""
    ref = ResourceRef.connector(pod_connector.pod_id, pod_connector.id)
    if await ctx.can(Permissions.CONNECTOR_USE, ref):
        return "write"
    return "read" if await ctx.can(Permissions.CONNECTOR_READ, ref) else None


async def require_call_access(
    resolver: PodConnectorResolver,
    ctx: Context,
    pod_connector: PodConnectorEntity,
    *,
    operation_name: str,
    stored: str | None,
    execution: Mapping[str, object] | None,
    payload: Mapping[str, object] | None,
) -> None:
    """``connector.use`` for a call that may write; nothing more for a read.

    The refusal is ``require_use``'s -- ``connector.use`` in its
    ``permission_ids``, which a grant card offers -- with the operation and
    what it does added, so the caller can tell it was refused this call and
    not the connector.
    """
    access = call_access(stored, execution, payload)
    if access == READ:
        return
    try:
        await resolver.require_use(ctx, pod_connector)
    except ConnectorUseRefusedError as refusal:
        if isinstance(refusal.details, dict):
            refusal.details["operation"] = operation_name
            refusal.details["operation_access"] = access
        raise


__all__ = ["held_access", "require_call_access"]
