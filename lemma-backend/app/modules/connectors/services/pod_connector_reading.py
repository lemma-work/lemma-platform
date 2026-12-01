"""Who may read a pod connector's declaration.

A member reads every connector in the pod (``pod.read``). A workload holds no
``pod.read`` -- no grant gives it -- yet one granted ``connector.read`` or
``connector.use`` on a connector has to be able to look at that connector: its
status, its mode, whether it can run. So a caller without ``pod.read`` sees
the connectors it holds a grant on, and nothing else, and never whose account
a SHARED one runs as beyond the owner's id: the email and name of a person are
the pod's members' to see, not their software's.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from uuid import UUID

from app.core.authorization.context import Context, ResourceRef
from app.core.authorization.permissions import Permissions
from app.modules.connectors.api.schemas.pod_connector_schemas import (
    PodConnectorResponse,
)
from app.modules.connectors.domain.pod_connector import PodConnectorEntity
from app.modules.connectors.domain.pod_connector_errors import (
    PodConnectorNotFoundError,
)
from app.modules.connectors.services.connector_access import held_access

Present = Callable[[PodConnectorEntity], Awaitable[PodConnectorResponse]]


def without_owner_details(response: PodConnectorResponse) -> PodConnectorResponse:
    """``response`` with the shared account's owner's name and email left out."""
    if response.shared_account is None:
        return response
    return response.model_copy(
        update={
            "shared_account": response.shared_account.model_copy(
                update={"display_name": None, "email": None}
            )
        }
    )


async def readable_connectors(
    ctx: Context,
    pod_id: UUID,
    connectors: Sequence[PodConnectorEntity],
    present: Present,
) -> list[PodConnectorResponse]:
    """Every connector for a member; the granted ones, stripped, otherwise.

    With none granted either, the ``pod.read`` refusal is the answer, as it
    was before a grant counted.
    """
    if await ctx.can(Permissions.POD_READ, ResourceRef.pod(pod_id)):
        return [await present(connector) for connector in connectors]
    granted = [c for c in connectors if await held_access(ctx, c) is not None]
    if not granted:
        await ctx.require(Permissions.POD_READ, ResourceRef.pod(pod_id))
    return [without_owner_details(await present(c)) for c in granted]


async def readable_connector(
    ctx: Context,
    pod_id: UUID,
    slug: str,
    connector: PodConnectorEntity | None,
    present: Present,
) -> PodConnectorResponse:
    """One connector, for a member or for a caller holding a grant on it.

    A caller who may not read the pod hears that for a slug that names
    nothing, not whether it exists."""
    member = await ctx.can(Permissions.POD_READ, ResourceRef.pod(pod_id))
    if connector is None or (not member and await held_access(ctx, connector) is None):
        await ctx.require(Permissions.POD_READ, ResourceRef.pod(pod_id))
        raise PodConnectorNotFoundError(slug)
    presented = await present(connector)
    return presented if member else without_owner_details(presented)


__all__ = ["readable_connector", "readable_connectors", "without_owner_details"]
