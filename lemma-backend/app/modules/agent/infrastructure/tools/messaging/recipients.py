"""Whom ``channel_post(to=...)`` means: one member, or everybody who holds a role."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.core.infrastructure.db.session import async_session_maker
from app.core.infrastructure.db.uow_factory import SessionUnitOfWorkFactory
from app.modules.agent_surfaces.contracts import direct_messages
from app.modules.pod.contracts.grantees import pod_role_names
from app.modules.pod.contracts.members import pod_members_with_role


@dataclass(frozen=True, slots=True)
class Recipients:
    #: Never empty.
    user_ids: tuple[UUID, ...]
    #: Set when they were named by the role they hold.
    role: str | None = None


def unknown_recipient(reference: str) -> str:
    return (
        f"Nobody in this pod matches '{reference}', and it has no role of that "
        "name. It takes a pod member id, user id, email address, or a role's name "
        "-- a person's name will not resolve. Call list_pod_members to look them up."
    )


async def recipients_of(
    *, pod_id: UUID, reference: str, asker: UUID | None
) -> Recipients | str:
    """Who ``reference`` names, or why it names nobody -- the agent's to read.

    ``asker`` is left out of a role's holders: the agent works for them, and
    asks everybody *else* who holds it. They are here to be asked directly.
    """
    member = await direct_messages.resolve_recipient(pod_id=pod_id, reference=reference)
    if member is not None:
        return Recipients(user_ids=(member,))
    async with SessionUnitOfWorkFactory(async_session_maker)() as uow:
        wanted = reference.strip().casefold()
        roles = await pod_role_names(uow.session, pod_id=pod_id)
        role = next((name for name in roles if name.casefold() == wanted), None)
        if role is None:
            return unknown_recipient(reference)
        holders = await pod_members_with_role(uow, pod_id, role)
    others = tuple(holder for holder in holders if holder != asker)
    if others:
        return Recipients(user_ids=others, role=role)
    if holders:
        return f"Only the person you work for holds {role}: ask them here."
    return f"Nobody in this pod holds {role}."


__all__ = ["Recipients", "recipients_of", "unknown_recipient"]
