"""Moving a pod connector to another installation of the same connector.

A pod connector is addressed by its slug, and every grant on it is stored by
its id -- so re-pointing it in place keeps what apps, agents, bundles and
grants already say, where removing it and adding it again lost every grant.
What has to hold for the move:

- the new installation is the same connector (``connector_id``), in the same
  organization as the one it replaces, and not disabled: a different
  connector is a different connector, which keeps its slug for life;
- a SHARED connector's account came from the old installation, so it is let
  go -- the connector waits for an account on the new one -- unless the
  account is on the new installation already;
- an APP connector is checked again against the new installation;
- no schedule listens for events through it: a trigger subscription is held
  at the provider against the old installation's account, and moving the
  connector under it would leave it delivering for an installation the pod no
  longer uses. Those schedules are removed (or moved) first.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.connectors.domain.auth_config import (
    AuthConfigEntity,
    AuthConfigStatus,
)
from app.modules.connectors.domain.errors import (
    ConnectorConflictError,
    InstallationNotFoundError,
)
from app.modules.connectors.domain.pod_connector import PodConnectorEntity
from app.modules.connectors.domain.pod_connector_errors import (
    ConnectorUnavailableError,
    PodConnectorValidationError,
)
from app.modules.connectors.infrastructure.repositories.auth_config_repository import (
    AuthConfigRepository,
)
from app.modules.connectors.infrastructure.repositories.pod_connector_repository import (
    PodAccountRepository,
)
from app.modules.schedule.contracts.connector_usage import (
    schedules_on_pod_connectors,
)

#: How many listening schedules a refusal names.
_NAMED_SCHEDULES = 10


class PodConnectorHasTriggersError(ConnectorConflictError):
    """Schedules listen through the connector; it cannot move under them."""

    def __init__(self, slug: str, schedule_ids: list[str]):
        super().__init__(
            f"Schedules listen for events through '{slug}'. Remove them, move "
            "the connector, then create them again.",
            details={"pod_connector": slug, "schedule_ids": schedule_ids},
        )
        self.code = "POD_CONNECTOR_HAS_TRIGGERS"


async def repointed(
    session: AsyncSession,
    *,
    auth_configs: AuthConfigRepository,
    pod_accounts: PodAccountRepository,
    connector: PodConnectorEntity,
    auth_config_id: UUID,
) -> tuple[PodConnectorEntity, AuthConfigEntity]:
    """``connector`` on ``auth_config_id``, checked; the new installation too.

    Not written: the caller applies the rest of the update and writes once.
    """
    current = await auth_configs.get(connector.auth_config_id)
    target = await auth_configs.get(auth_config_id)
    if (
        current is None
        or target is None
        or target.organization_id != current.organization_id
    ):
        raise InstallationNotFoundError(str(auth_config_id))
    if target.id == current.id:
        return connector, target
    if target.connector_id != current.connector_id:
        raise PodConnectorValidationError(
            f"'{connector.slug}' is a {current.connector_id} connector; that "
            f"installation is {target.connector_id}.",
            reason="connector_mismatch",
        )
    if target.status is AuthConfigStatus.DISABLED:
        raise ConnectorUnavailableError(slug=target.name)
    listening = await schedules_on_pod_connectors(
        session, [(connector.pod_id, connector.slug)], limit=_NAMED_SCHEDULES
    )
    if listening:
        raise PodConnectorHasTriggersError(
            connector.slug, [str(one.schedule_id) for one in listening]
        )
    moved = connector.model_copy(update={"auth_config_id": target.id})
    if connector.shared_pod_account_id is not None:
        shared = await pod_accounts.get(connector.shared_pod_account_id)
        if shared is None or shared.auth_config_id != target.id:
            moved = moved.model_copy(update={"shared_pod_account_id": None})
    return moved, target


__all__ = ["PodConnectorHasTriggersError", "repointed"]
