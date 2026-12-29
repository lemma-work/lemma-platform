"""``schedule.paused_notice``: email that the platform paused a schedule.

To its owner while they are in the schedule's pod with an open account. After
that the owner can do nothing about it, so the pod's administrators are told
instead: otherwise the one person mailed is the one person who cannot act. An
administrator whose own account is closed is not told either.

A schedule they cannot open stays private in that notice: administrators read
someone else's PERSONAL schedule never, and a RESTRICTED one only with a grant
on it, so their copy names a schedule, or gives its id, only when it is POD or
PUBLIC. They still learn that one of the leaver's automations stopped.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Collection
from uuid import UUID

from app.core.authorization.context import ResourceVisibility
from app.core.infrastructure.work import JobContext
from app.modules.schedule.work.kinds import PausedNotice


IsMember = Callable[[object, UUID, UUID], Awaitable[bool]]
Administrators = Callable[[object, UUID], Awaitable[list[UUID]]]
ActiveAccounts = Callable[[object, Collection[UUID]], Awaitable[Collection[UUID]]]


async def _is_member(uow: object, pod_id: UUID, user_id: UUID) -> bool:
    from app.modules.pod.contracts.members import pod_member_id

    return await pod_member_id(uow, pod_id, user_id) is not None


async def _administrators(uow: object, pod_id: UUID) -> list[UUID]:
    from app.modules.pod.contracts.members import (
        pod_administrators,
    )

    admins = await pod_administrators(uow, pod_id)
    ids = [admin.user_id for admin in admins]
    active = await _active_accounts(uow, ids)
    return [user_id for user_id in ids if user_id in active]


async def _active_accounts(uow: object, user_ids: Collection[UUID]) -> Collection[UUID]:
    from app.modules.identity.contracts.profiles import active_user_ids

    return await active_user_ids(uow.session, user_ids)


async def recipients(
    uow: object,
    *,
    owner_id: UUID,
    pod_id: UUID | None,
    is_member: IsMember = _is_member,
    administrators: Administrators = _administrators,
    active_accounts: ActiveAccounts = _active_accounts,
) -> tuple[list[UUID], bool]:
    """Who hears about the pause, and whether they hear as administrators."""
    active = owner_id in await active_accounts(uow, [owner_id])
    if pod_id is None:
        return ([owner_id] if active else []), False
    if active and await is_member(uow, pod_id, owner_id):
        return [owner_id], False
    return await administrators(uow, pod_id), True


_READ_BY_ANY_MEMBER = frozenset(
    {ResourceVisibility.POD.value, ResourceVisibility.PUBLIC.value}
)


def withheld_from(schedule: object | None, *, as_administrator: bool) -> bool:
    """Whether the administrators' copy must leave the schedule unnamed."""
    if not as_administrator or schedule is None:
        return False
    # An allow-list: anything else -- PERSONAL, RESTRICTED (a grant may not
    # reach them), a level added later -- is withheld.
    return getattr(schedule, "visibility", None) not in _READ_BY_ANY_MEMBER


async def run_paused_notice(ctx: JobContext, payload: PausedNotice) -> None:
    from urllib.parse import quote

    from app.core.config import settings
    from app.core.email.email_sender import EmailSender
    from app.modules.identity.contracts.profiles import user_profile
    from app.modules.schedule.repositories.schedule_repository import (
        ScheduleRepository,
    )
    from app.modules.schedule.services.paused_email import (
        render_schedule_paused_email,
    )

    async with ctx.checkpoint() as uow:
        schedule = await ScheduleRepository(uow=uow).get(payload.schedule_id)
        people, as_administrator = await recipients(
            uow,
            owner_id=payload.user_id,
            pod_id=schedule.pod_id if schedule else None,
        )
        emails = [
            profile.email
            for user_id in people
            if (profile := await user_profile(uow.session, user_id)) is not None
            and profile.email
        ]
    if not emails:
        return
    withheld = withheld_from(schedule, as_administrator=as_administrator)
    review_url = settings.frontend_url.rstrip("/")
    if schedule and schedule.pod_id and not withheld:
        review_url = (
            f"{review_url}/t/{quote(str(schedule.pod_id), safe='')}"
            "/about?section=schedules"
        )
    subject, rendered = render_schedule_paused_email(
        schedule_name=schedule.name if schedule else None,
        schedule_id=payload.schedule_id,
        consecutive_failures=payload.consecutive_failures,
        review_url=review_url,
        reason=payload.reason,
        to_administrator=as_administrator,
        withheld=withheld,
    )
    sender = EmailSender.from_settings()
    for email in emails:
        await sender.send_email(
            to_email=email,
            subject=subject,
            html_content=rendered.html,
            text_content=rendered.text,
        )
