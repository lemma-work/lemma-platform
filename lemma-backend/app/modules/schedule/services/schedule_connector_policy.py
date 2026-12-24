"""May this person make a schedule listen through this pod connector?

A WEBHOOK schedule on a connector trigger or an MCP server's event names a pod
connector, never an account. Binding it is the person's own use of that
connector, so it is asked exactly as a connector operation is asked
(`resolve_pod_connector`): ``connector.use`` on the connector; for a SHARED one
the account half too; for a PER_MEMBER one the person's own account, which the
pod picks up on this first use. Its typed refusals -- CONNECTION_REQUIRED with
its connect link, CONNECTOR_NEEDS_ACCOUNT, ... -- reach the caller as they are.

Asked at creation, and again of whoever takes a schedule over by changing what
it does (`schedule_ownership.py`). What keeps it running afterwards is the
connector's standing, re-read as the owner on every use (`resolve_as_owner`):
subscribing, matching a delivery, reconciling a subscription.

An APP connector (the organization's GitHub App) is the one with no account:
binding asks ``connector.use`` and nothing more, and what keeps it running is
the App still being installed -- nobody's membership, so the schedule outlives
its owner's. Its standing is ``APP_IDENTITY`` rather than an account id.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Final, Literal, TypeVar
from uuid import UUID

from app.core.authorization.context import Context
from app.core.log.log import get_logger
from app.modules.connectors.contracts.app_connectors import (
    PodConnectorApp,
    bind_pod_connector_or_app,
    resolve_standing_pod_connector_or_app,
)
from app.modules.connectors.contracts.pod_connectors import (
    ConnectorDomainError,
    PodConnectorAccount,
    PodConnectorMode,
)
from app.modules.schedule.domain.errors import ScheduleValidationError
from app.modules.schedule.domain.kinds import ScheduleKind
from app.modules.schedule.domain.schedule import (
    ScheduleCreateEntity,
    ScheduleEntity,
    ScheduleType,
)

logger = get_logger(__name__)

#: ``(uow, ctx, *, pod_id, slug, pod_account_id)``: resolves as ``ctx`` or
#: raises; returns what it resolved (``PodConnectorAccount``).
ConnectorResolve = Callable[..., Awaitable[object]]

_Bindable = TypeVar("_Bindable", ScheduleCreateEntity, ScheduleEntity)

#: What a schedule on an APP connector stands on instead of an account.
APP_IDENTITY: Final = "app"
StandingIdentity = UUID | Literal["app"]


class NotTheMembersOwnAccount(ScheduleValidationError):
    """A PER_MEMBER schedule would listen through somebody else's account."""


def require_the_members_own(
    schedule: ScheduleCreateEntity | ScheduleEntity,
    resolved: object,
    member: UUID | None,
) -> None:
    """A PER_MEMBER schedule listens only on each member's own account.

    One shared with the pod, or the organization's App, would bring everybody's
    events to everybody, once per member. Asked on every use, so a connector
    switched to a shared account stops each member's rather than feeding it.
    """
    if isinstance(resolved, PodConnectorAccount) and (
        resolved.mode is PodConnectorMode.PER_MEMBER
        and resolved.owner_user_id == member
    ):
        return
    raise NotTheMembersOwnAccount(
        f"'{schedule.pod_connector_slug}' does not use each member's own account, "
        "so a schedule on it cannot run for each member. Make it a TEAM schedule, "
        "or name a connector where members connect their own"
    )


async def require_connector_use(
    schedule: _Bindable,
    ctx: Context | None,
    uow: object,
    *,
    resolve: ConnectorResolve | None = None,
) -> _Bindable:
    """Refuse a binding ``ctx`` could not make by using the connector itself.

    Returns ``schedule`` pinned to what it resolved to: on a PER_MEMBER
    connector the account it will listen through -- the one it already named
    (a deprecated ``account_id``'s), else the person's default now -- so a
    later change of their default does not move it. A SHARED one pins
    nothing: it follows its connector.
    """
    slug = schedule.pod_connector_slug
    if slug is None:
        return schedule
    if schedule.schedule_type is not ScheduleType.WEBHOOK:
        raise ScheduleValidationError(
            "Only a webhook schedule listens through a pod connector."
        )
    if schedule.pod_id is None:
        raise ScheduleValidationError(
            "A schedule listens through a pod connector of its own pod."
        )
    if ctx is None:
        raise RuntimeError("Context is required to bind a schedule to a connector")
    # Binding: holds the connector's binding lock until this transaction
    # commits, so the connector cannot move to another installation under it.
    resolved = await (resolve or bind_pod_connector_or_app)(
        uow,
        ctx,
        pod_id=schedule.pod_id,
        slug=slug,
        pod_account_id=schedule.pod_account_id,
    )
    if schedule.kind == ScheduleKind.PER_MEMBER.value:
        require_the_members_own(schedule, resolved, ctx.user_id)
    pinned = (
        resolved.pinned_pod_account_id
        if isinstance(resolved, PodConnectorAccount | PodConnectorApp)
        else schedule.pod_account_id
    )
    return schedule.model_copy(update={"pod_account_id": pinned})


async def resolve_as_owner(
    uow: object, schedule: ScheduleEntity, *, record_use: bool = True
) -> PodConnectorAccount | PodConnectorApp:
    """What ``schedule``'s pod connector means right now, as its owner (§4.6),
    on the account it pinned while that is still theirs -- or the App, for an
    APP connector, whoever its owner is now.

    Raises the connector's typed refusal when it no longer resolves.
    """
    if schedule.pod_id is None or schedule.pod_connector_slug is None:
        raise ScheduleValidationError(
            "A schedule listens through a pod connector of its own pod."
        )
    resolved = await resolve_standing_pod_connector_or_app(
        uow,
        pod_id=schedule.pod_id,
        slug=schedule.pod_connector_slug,
        on_behalf_of=schedule.user_id,
        pod_account_id=schedule.pod_account_id,
        record_use=record_use,
    )
    if schedule.kind == ScheduleKind.PER_MEMBER.value:
        require_the_members_own(schedule, resolved, schedule.member_id)
    return resolved


async def standing_identity(
    uow: object, schedule: ScheduleEntity
) -> StandingIdentity | None:
    """What ``schedule`` listens as now -- an account id, or ``APP_IDENTITY``
    for an APP connector whose App is still installed -- or ``None`` if it no
    longer resolves.

    For the paths that decide whether to act at all -- a delivery to match --
    where a connector that stopped resolving is an answer, not an error. A
    read with no write: it runs for every matched schedule of every delivery.
    Inside ``standing_resolutions_once`` each (connector, owner, pinned
    account) is resolved once per delivery.
    """
    try:
        resolved = await resolve_as_owner(uow, schedule, record_use=False)
    except (ConnectorDomainError, NotTheMembersOwnAccount) as exc:
        logger.info(
            "schedule.connector.unresolved",
            schedule_id=str(schedule.id),
            code=getattr(exc, "code", type(exc).__name__),
        )
        return None
    if isinstance(resolved, PodConnectorApp):
        return APP_IDENTITY if resolved.installations else None
    return resolved.account_id


async def standing_account(uow: object, schedule: ScheduleEntity) -> UUID | None:
    """The account ``schedule`` listens through now, or ``None`` if none --
    an APP connector's included, which has none. For a subscription held on
    an account (an MCP event), where the App is never what listens."""
    identity = await standing_identity(uow, schedule)
    return identity if isinstance(identity, UUID) else None


__all__ = [
    "APP_IDENTITY",
    "ConnectorResolve",
    "StandingIdentity",
    "standing_identity",
    "require_connector_use",
    "resolve_as_owner",
    "standing_account",
]
