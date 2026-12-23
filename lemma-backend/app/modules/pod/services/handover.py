"""Handing one person's work in a pod to another member.

What somebody made in a pod is under their name: the agents, apps, tables,
functions and workflows they own, the rows that are theirs, the team
automations that run as them, the customers they look after. When they leave,
or change jobs, all of it needs a new name on it, and before this each had to
be found and fixed by hand -- or, for rows on a per-user table, could not be.

Who may: whoever manages members, over nobody who holds more than they do.
Owning a resource is full control of it, so a kind moves only if the caller
could already change and delete any of that kind (``CONTROLS``); the rest are
reported as left alone. Otherwise a custom role holding only
``pod.member.manage`` could hand itself every agent in the pod.

A PERSONAL resource is one nobody else can see, administrators included. It is
never taken from somebody still in the pod. Once they have left nobody can
reach it at all, so it moves then if asked for (``include_personal``).

Never moved: private files, conversations, connected accounts and personal
automations. Those are the person's, not the job's.

Resources move here, in one transaction with the ``MemberWorkHandedOver``
fact. Tables, rows, automations and customers' chats follow in the modules
that keep them.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select, update

from app.core.authorization.context import (
    Context,
    ResourceType,
    ResourceVisibility,
)
from app.core.authorization.permissions import Permissions
from app.core.authorization.resource_tables import RESOURCE_TABLES
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.infrastructure.work import facts
from app.core.log.log import get_logger
from app.modules.pod.contracts.lifecycle import MemberWorkHandedOver
from app.modules.pod.domain.errors import PodMemberNotFoundError, PodValidationError
from app.modules.pod.infrastructure.pod_repositories import PodMemberRepository

logger = get_logger(__name__)

#: What a person can own, and the permissions that already mean full control
#: of any one of them.
CONTROLS: dict[ResourceType, tuple[str, ...]] = {
    ResourceType.AGENT: (Permissions.AGENT_UPDATE, Permissions.AGENT_DELETE),
    ResourceType.APP: (Permissions.APP_UPDATE, Permissions.APP_DELETE),
    ResourceType.DATASTORE_TABLE: (
        Permissions.DATASTORE_TABLE_UPDATE,
        Permissions.DATASTORE_TABLE_DELETE,
    ),
    ResourceType.FUNCTION: (Permissions.FUNCTION_UPDATE, Permissions.FUNCTION_DELETE),
    ResourceType.WORKFLOW: (Permissions.WORKFLOW_UPDATE, Permissions.WORKFLOW_DELETE),
}

#: Moved by the datastore, not here: a table's row policies name its owner, and
#: its rules may keep rows from the very administrator handing it over.
_MOVED_ELSEWHERE = frozenset({ResourceType.DATASTORE_TABLE})


@dataclass(frozen=True, slots=True)
class OwnedKind:
    """How much of one kind of resource a person owns in a pod."""

    resource_type: ResourceType
    count: int
    #: Of ``count``, the ones only they can see.
    personal: int
    #: Whether the caller may hand this kind over.
    can_hand_over: bool


def may_hand_over(ctx: Context, resource_type: ResourceType) -> bool:
    return all(ctx.has_permission(held) for held in CONTROLS[resource_type])


async def owned_work(
    uow: SqlAlchemyUnitOfWork, *, pod_id: UUID, user_id: UUID, ctx: Context
) -> list[OwnedKind]:
    """What ``user_id`` owns in the pod. Counts only: a PERSONAL resource's
    name is not an administrator's to read."""
    kinds: list[OwnedKind] = []
    for resource_type in CONTROLS:
        table = RESOURCE_TABLES[resource_type]
        shown = await uow.session.execute(
            select(table.visibility_column, func.count())
            .where(table.pod_column == pod_id, table.owner_column == user_id)
            .group_by(table.visibility_column)
        )
        counts = {str(visibility): int(count) for visibility, count in shown.all()}
        if counts:
            kinds.append(
                OwnedKind(
                    resource_type=resource_type,
                    count=sum(counts.values()),
                    personal=counts.get(ResourceVisibility.PERSONAL.value, 0),
                    can_hand_over=may_hand_over(ctx, resource_type),
                )
            )
    automations = await _automations_that_move(uow, pod_id=pod_id, user_id=user_id)
    if automations:
        kinds.append(
            OwnedKind(
                resource_type=ResourceType.SCHEDULE,
                count=automations,
                personal=0,
                can_hand_over=True,
            )
        )
    return kinds


async def _automations_that_move(
    uow: SqlAlchemyUnitOfWork, *, pod_id: UUID, user_id: UUID
) -> int:
    """Theirs that the pod relies on. A personal one stays with its person,
    so it is no part of what there is to hand over."""
    table = RESOURCE_TABLES[ResourceType.SCHEDULE]
    count = await uow.session.scalar(
        select(func.count()).where(
            table.pod_column == pod_id,
            table.owner_column == user_id,
            table.owner_column.class_.kind != "PERSONAL",
        )
    )
    return int(count or 0)


async def hand_over(
    uow: SqlAlchemyUnitOfWork,
    *,
    pod_id: UUID,
    from_user_id: UUID,
    to_user_id: UUID,
    ctx: Context,
    include_personal: bool = False,
) -> int:
    """Move ``from_user_id``'s work to ``to_user_id``; how many resources
    moved here.

    The route has asked for ``pod.member.manage`` and bounded the caller
    against the person whose work it is.
    """
    if ctx.user_id is None:
        raise PodValidationError("Only a person can hand work over")
    if from_user_id == to_user_id:
        raise PodValidationError("Choose somebody else to hand the work to")
    members = PodMemberRepository(uow)
    if await members.get_by_pod_and_user_id(pod_id, to_user_id) is None:
        raise PodMemberNotFoundError()
    if include_personal and await members.get_by_pod_and_user_id(pod_id, from_user_id):
        raise PodValidationError(
            "What only they can see stays theirs while they are in the space"
        )

    moved = 0
    for resource_type in CONTROLS:
        if resource_type in _MOVED_ELSEWHERE or not may_hand_over(ctx, resource_type):
            continue
        table = RESOURCE_TABLES[resource_type]
        statement = (
            update(table.owner_column.class_)
            .where(table.pod_column == pod_id, table.owner_column == from_user_id)
            .values({table.owner_column.key: to_user_id})
            .returning(table.id_column)
        )
        if not include_personal:
            statement = statement.where(
                table.visibility_column != ResourceVisibility.PERSONAL.value
            )
        moved += len((await uow.session.scalars(statement)).all())
    await facts.emit(
        uow,
        MemberWorkHandedOver(
            pod_id=pod_id,
            from_user_id=from_user_id,
            to_user_id=to_user_id,
            by_user_id=ctx.user_id,
            include_personal=include_personal,
        ),
    )
    logger.info(
        "pod.member.work_handed_over",
        pod_id=str(pod_id),
        from_user_id=str(from_user_id),
        to_user_id=str(to_user_id),
        count=moved,
    )
    return moved


__all__ = ["CONTROLS", "OwnedKind", "hand_over", "may_hand_over", "owned_work"]
