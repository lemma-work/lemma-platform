"""A member's email belongs to the conversation that sent it -- what the
database answers for that.

One person's place on the inbox carries several conversations' email, one per
thread. So which email the next one answers is a conversation's own, never the
place's last word: the last email the person sent *in that conversation*
(``heard_in``), else the last one *that conversation* sent them
(``last_sent_by_conversation``). And a push that opened a conversation for a
line finds it again when it is retried (``opened_for_line``).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.agent.contracts.email_threads import conversation_opened_for_line
from app.modules.agent.domain.value_objects import ConversationOrigin
from app.modules.agent.infrastructure.models.conversation import ConversationModel
from app.modules.channels.contracts import (
    AccountKey,
    MembersHome,
    NewLine,
    Place,
    Principal,
    Sender,
    Source,
    SourceKind,
    post,
    source_for,
)
from app.modules.channels.contracts.deliveries import last_sent_by_conversation
from app.modules.channels.contracts.places import heard_in
from app.modules.channels.infrastructure.delivery_models import (
    ChannelMessageDeliveryModel,
)

pytestmark = pytest.mark.e2e

ADDRESS = "asha@example.com"


async def _email_place(uow: SqlAlchemyUnitOfWork, pod_id: UUID, owner: UUID) -> Source:
    return await source_for(
        uow,
        pod_id=pod_id,
        place=Place(
            surface_id=None,
            platform="RESEND",
            account=AccountKey(workspace="inbox"),
            kind=SourceKind.PERSON,
            external_channel_id=None,
            external_user_id=ADDRESS,
        ),
        home=MembersHome(user_id=owner),
    )


async def _conversation(
    session: AsyncSession,
    *,
    pod_id: UUID,
    user_id: UUID,
    channel_id: UUID | None,
    origin: ConversationOrigin = ConversationOrigin.SURFACE,
    metadata: dict | None = None,
) -> UUID:
    conversation = ConversationModel(
        id=uuid4(),
        user_id=user_id,
        pod_id=pod_id,
        channel_id=channel_id,
        platform="RESEND" if channel_id else None,
        conversation_type="CHAT",
        origin=origin,
        title="An email thread",
        conversation_metadata=metadata,
    )
    session.add(conversation)
    await session.flush()
    return conversation.id


async def _heard(
    uow: SqlAlchemyUnitOfWork,
    place: Source,
    *,
    owner: UUID,
    conversation_id: UUID,
    message_id: str,
) -> dict[str, object]:
    """An email of theirs, taken up by ``conversation_id``: what answers it."""
    ref = {
        "external_thread_id": f"<root-{conversation_id}@example.com>",
        "sender_external_user_id": ADDRESS,
        "reply_target": {"recipient_email": ADDRESS, "in_reply_to": message_id},
    }
    await post(
        uow,
        channel_id=place.channel_id,
        line=NewLine(
            sender=Sender.member(owner),
            text="add this to draft",
            source_id=place.id,
            conversation_id=conversation_id,
            external_message_id=message_id,
            external_thread_id=str(ref["external_thread_id"]),
            reply_ref=ref,
        ),
    )
    return ref


async def _pushed(
    uow: SqlAlchemyUnitOfWork,
    session: AsyncSession,
    place: Source,
    *,
    pod_id: UUID,
    owner: UUID,
    conversation_id: UUID,
    email_id: str,
    sent_at: datetime,
) -> None:
    """A line ``conversation_id`` wrote in their channel, pushed to them by
    email as ``email_id``."""
    line = await post(
        uow,
        channel_id=place.channel_id,
        line=NewLine(
            sender=Sender.agent(pod_id, on_behalf_of=Principal.member(owner)),
            text="Your brief",
            conversation_id=conversation_id,
        ),
    )
    assert line is not None
    session.add(
        ChannelMessageDeliveryModel(
            message_id=line.id,
            channel_id=line.channel_id,
            pod_id=pod_id,
            seq=line.seq,
            recipient_user_id=owner,
            platform="RESEND",
            status="SENT",
            external_message_id=email_id,
            sent_at=sent_at,
        )
    )
    await session.flush()


async def test_the_next_email_answers_its_own_conversations_thread(
    scenario, db_session: AsyncSession
):
    await scenario.create_org_with_pod(name_prefix="Email threads")
    pod_id = UUID(scenario.pod_id)
    owner = UUID(scenario.owner_user["id"])
    uow = SqlAlchemyUnitOfWork(db_session)
    place = await _email_place(uow, pod_id, owner)
    brief = await _conversation(
        db_session, pod_id=pod_id, user_id=owner, channel_id=place.channel_id
    )
    invoice = await _conversation(
        db_session, pod_id=pod_id, user_id=owner, channel_id=place.channel_id
    )
    never = await _conversation(
        db_session, pod_id=pod_id, user_id=owner, channel_id=place.channel_id
    )

    # They answered the brief, then -- later -- wrote about an invoice: the
    # place's last word is the invoice thread.
    to_brief = await _heard(
        uow, place, owner=owner, conversation_id=brief, message_id="<r-1@example.com>"
    )
    await _heard(
        uow, place, owner=owner, conversation_id=invoice, message_id="<i-1@example.com>"
    )
    await db_session.commit()

    assert await heard_in(uow, brief, source_id=place.id) == to_brief
    assert await heard_in(uow, never, source_id=place.id) is None

    # What each conversation last sent them, and only them.
    now = datetime.now(timezone.utc)
    for conversation_id, email_id, at in (
        (brief, "email-1", now - timedelta(minutes=5)),
        (invoice, "email-2", now - timedelta(minutes=3)),
        (brief, "email-3", now - timedelta(minutes=1)),
    ):
        await _pushed(
            uow,
            db_session,
            place,
            pod_id=pod_id,
            owner=owner,
            conversation_id=conversation_id,
            email_id=email_id,
            sent_at=at,
        )
    await db_session.commit()

    async def last(conversation_id: UUID) -> str | None:
        return await last_sent_by_conversation(
            uow,
            conversation_id=conversation_id,
            platform="RESEND",
            recipient_user_id=owner,
            source_id=place.id,
        )

    assert await last(brief) == "email-3"
    assert await last(invoice) == "email-2"
    assert await last(never) is None


async def test_a_push_finds_the_conversation_it_opened_for_its_line(
    scenario, db_session: AsyncSession
):
    await scenario.create_org_with_pod(name_prefix="Email push")
    pod_id = UUID(scenario.pod_id)
    owner = UUID(scenario.owner_user["id"])
    uow = SqlAlchemyUnitOfWork(db_session)
    place = await _email_place(uow, pod_id, owner)
    line_id, other_line = uuid4(), uuid4()
    opened = await _conversation(
        db_session,
        pod_id=pod_id,
        user_id=owner,
        channel_id=place.channel_id,
        origin=ConversationOrigin.NOTIFICATION,
        metadata={"channel_message_id": str(line_id)},
    )
    # Not a push's: a chat that happens to carry the same key.
    await _conversation(
        db_session,
        pod_id=pod_id,
        user_id=owner,
        channel_id=None,
        origin=ConversationOrigin.CHAT,
        metadata={"channel_message_id": str(other_line)},
    )
    await db_session.commit()

    async def found(user_id: UUID, line: UUID) -> UUID | None:
        return await conversation_opened_for_line(
            uow, pod_id=pod_id, user_id=user_id, line_id=line
        )

    assert await found(owner, line_id) == opened
    assert await found(uuid4(), line_id) is None
    assert await found(owner, other_line) is None
