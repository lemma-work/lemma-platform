"""Moving a pod connector to another installation of the same connector.

A pod connector is addressed by its slug, and every grant on it is stored by
its id -- so re-pointing it in place keeps what apps, agents, bundles and
grants already say, where removing it and adding it again lost every grant.
What has to hold for the move:

- the new installation is the same connector, in the same organization as
  the one it replaces, and not disabled: a different connector is a different
  connector, which keeps its slug for life. "The same" is the same
  ``connector_id`` and kind, and for a connector whose installation names its
  own server (an OpenAPI or MCP install) the same server origin -- a generic
  ``connector_id`` is shared by every such install, whatever it talks to;
- a SHARED connector's account came from the old installation, so it is let
  go -- the connector waits for an account on the new one -- unless the
  account is on the new installation already;
- an APP connector is checked again against the new installation;
- no schedule listens for events through it: a trigger subscription is held
  at the provider against the old installation's account, and moving the
  connector under it would leave it delivering for an installation the pod no
  longer uses. Those schedules are removed (or moved) first. The check holds
  the connector's binding lock (``lock_pod_connector_binding``), which binding
  a schedule to it takes too, so one cannot land between the check and the
  move.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.infrastructure.db.transaction_locks import (
    mark_transaction_scoped_lock,
)

from app.modules.connectors.domain.auth_config import (
    AuthConfigEntity,
    AuthConfigStatus,
)
from app.modules.connectors.domain.errors import (
    ConnectorConflictError,
    InstallationNotFoundError,
)
from app.modules.connectors.domain.connector import ConnectorKind
from app.modules.connectors.domain.pod_connector import PodConnectorEntity
from app.modules.connectors.domain.pod_connector_errors import (
    ConnectorUnavailableError,
    PodConnectorValidationError,
)
from app.modules.connectors.infrastructure.models.pod_connector import PodConnector
from app.modules.connectors.infrastructure.repositories.auth_config_repository import (
    AuthConfigRepository,
)
from app.modules.connectors.infrastructure.repositories.pod_connector_repository import (
    PodAccountRepository,
)
from app.modules.schedule.contracts.connector_usage import (
    ScheduleOnConnector,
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


async def lock_pod_connector_binding(
    session: AsyncSession, pod_id: UUID, slug: str
) -> None:
    """Hold, until this transaction commits, the right to change what the pod
    connector ``slug`` is bound to: moving it to another installation, or
    binding a schedule to it. Either waits for the other, so a schedule is
    never created on an installation the connector is just leaving."""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"pod_connector_binding:{pod_id}:{slug}"},
    )
    # Held across functions (the check here, the write in the caller), so no
    # early connection release may commit it away.
    mark_transaction_scoped_lock(session)


#: Installs whose own config names the server they talk to.
_SERVER_KINDS = frozenset({ConnectorKind.HTTP, ConnectorKind.MCP})


def _server_origin(config: Mapping[str, object] | None) -> tuple[str, str, int | None]:
    url = (config or {}).get("server_url")
    if not isinstance(url, str) or not url:
        return ("", "", None)
    parts = urlsplit(url)
    return (parts.scheme.lower(), (parts.hostname or "").lower(), parts.port)


def same_connector(current: AuthConfigEntity, target: AuthConfigEntity) -> bool:
    """Whether ``target`` is another installation of what ``current`` is."""
    if (current.connector_id, current.kind) != (target.connector_id, target.kind):
        return False
    if current.kind not in _SERVER_KINDS:
        return True
    return _server_origin(current.config) == _server_origin(target.config)


async def repointed(
    session: AsyncSession,
    *,
    auth_configs: AuthConfigRepository,
    pod_accounts: PodAccountRepository,
    connector: PodConnectorEntity,
    auth_config_id: UUID,
    lock: Callable[
        [AsyncSession, UUID, str], Awaitable[None]
    ] = lock_pod_connector_binding,
    listening_schedules: Callable[
        ..., Awaitable[Sequence[ScheduleOnConnector]]
    ] = schedules_on_pod_connectors,
) -> tuple[PodConnectorEntity, AuthConfigEntity]:
    """``connector`` on ``auth_config_id``, checked; the new installation too.

    Not written: the caller applies the rest of the update and writes once,
    in this transaction, which holds the binding lock until it commits.
    ``lock`` and ``listening_schedules`` are the binding lock and the schedule
    lookup, as arguments so a test can watch the order they are taken in.
    """
    await lock(session, connector.pod_id, connector.slug)
    # What the row says now, under the lock: a move that committed while this
    # one waited is what this one moves from.
    stored = await session.scalar(
        select(PodConnector.auth_config_id).where(PodConnector.id == connector.id)
    )
    if stored is not None and stored != connector.auth_config_id:
        connector = connector.model_copy(update={"auth_config_id": stored})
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
    if not same_connector(current, target):
        raise PodConnectorValidationError(
            f"'{connector.slug}' is a {current.connector_id} connector on "
            f"{current.name}; {target.name} is not another installation of it.",
            reason="connector_mismatch",
        )
    if target.status is AuthConfigStatus.DISABLED:
        raise ConnectorUnavailableError(slug=target.name)
    listening = await listening_schedules(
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


__all__ = [
    "PodConnectorHasTriggersError",
    "lock_pod_connector_binding",
    "repointed",
    "same_connector",
]
