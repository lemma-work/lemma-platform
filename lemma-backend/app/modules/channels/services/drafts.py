"""An agent's answer that waits for its asker's OK before it leaves Lemma.

An answer made with a member's own access may say what only they can see. Among
teammates that is theirs to ask for; where people outside the pod read the
place too, the member it was made for says whether it goes. A place decides
(``channel_sources.confirm_answers``): always, never, or -- unset -- whenever
outsiders are known to be there.

A held answer is a line only its asker reads (``projection.asker_only``) whose
send is ``SKIPPED`` for ``AWAITING_OK``. They are asked in their own channel,
and **posting it is sharing it**: the answer to the question, and the share
button on the line itself, both come through ``MemberLines.share``, which
calls ``release``. Declining keeps the line to them (``keep_back``). Only the
person says yes: an agent -- theirs included, which may be reading a
stranger's words -- never does.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING
from uuid import UUID

from app.core.config import settings
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.infrastructure.work import facts
from app.modules.channels.contracts.facts import ChannelDeliveryDue
from app.modules.channels.domain.entities import (
    Asker,
    Channel,
    ChannelKind,
    ChannelMessage,
    Principal,
    QuestionKind,
    QuestionState,
    Sender,
    Source,
    SourceKind,
)
from app.modules.channels.domain.deliveries import DeliveryReasonCode
from app.modules.channels.infrastructure.deliveries import DeliveryRepository
from app.modules.channels.infrastructure.lines import NewLine
from app.modules.channels.infrastructure.members import MemberRepository
from app.modules.channels.infrastructure.questions import NewQuestion
from app.modules.channels.infrastructure.settled_deliveries import SettledDeliveries
from app.modules.channels.services import questions

if TYPE_CHECKING:
    from app.modules.channels.services.posting import Timeline

POST_IT = "Post it"
DO_NOT_POST = "Don't post"

#: What the channel shows of a send that waits, and of one declined.
AWAITING_OK = "Waiting for the person who asked to say it can be posted."
NOT_POSTED = "The person who asked chose not to post it."

#: As much of the answer as the question repeats; the rest is on its line.
_MAX_QUOTED = 3000


async def confirms_answers(
    uow: SqlAlchemyUnitOfWork, channel: Channel, source: Source
) -> bool:
    """Whether an agent's answer for a member waits for their OK here."""
    if channel.kind is not ChannelKind.GROUP or source.kind is not SourceKind.CHAT:
        return False
    if source.confirm_answers is not None:
        return source.confirm_answers
    return source.shared_externally or await MemberRepository(uow.session).has_contacts(
        channel.id
    )


def draft_ref(message_id: UUID) -> str:
    """The question about this line, by the ref it is asked under."""
    return f"draft:{message_id}"


def made_for(sender: Sender) -> UUID | None:
    """The member an agent's line was made for, with their access."""
    behalf = sender.on_behalf_of
    return behalf.user_id if behalf is not None else None


async def ask_to_post(
    timeline: Timeline,
    channel: Channel,
    message: ChannelMessage,
    places: Sequence[Source],
) -> None:
    """Ask the member the answer was made for, in their own channel."""
    from app.modules.channels.services.posting import Post

    user_id = made_for(message.sender)
    assert user_id is not None  # only such a line is held
    where = next((place.title for place in places if place.title), None)
    where = where or channel.title or "the group"
    text = (
        f"Post this answer in {where}? People outside the space may read it "
        f"there, so it waits for your OK.\n\n{_quoted(message.text)}\n\n"
        f"Decide in Lemma: {_link(channel)}"
    )
    direct = await timeline.channels.direct(pod_id=channel.pod_id, user_id=user_id)
    await timeline.post(
        direct,
        Post(
            line=NewLine(
                sender=message.sender,
                text=text,
                client_message_id=draft_ref(message.id),
            ),
            question=NewQuestion(
                kind=QuestionKind.ASK,
                ref=draft_ref(message.id),
                asker=Asker.draft(message.id),
                question=_choices(f"Post this answer in {where}?"),
                awaits=Principal.member(user_id),
            ),
        ),
    )


def _choices(prompt: str) -> dict[str, object]:
    """In the shape ``ask_user`` keeps a question, which the chat draws as
    buttons."""
    return {
        "tool": "message",
        "prompt": prompt,
        "questions": [
            {
                "question": prompt,
                "options": [{"label": POST_IT}, {"label": DO_NOT_POST}],
            }
        ],
    }


def _quoted(text: str) -> str:
    said = text.strip()
    if len(said) > _MAX_QUOTED:
        said = said[:_MAX_QUOTED].rstrip() + "…"
    return "\n".join(f"> {line}" for line in said.splitlines())


def _link(channel: Channel) -> str:
    base = settings.frontend_url.rstrip("/")
    return f"{base}/t/{channel.pod_id}/channel/{channel.id}"


async def is_held(uow: SqlAlchemyUnitOfWork, message_id: UUID) -> bool:
    return any(
        delivery.reason_code is DeliveryReasonCode.AWAITING_OK
        for delivery in await DeliveryRepository(uow.session).of_messages(
            [message_id], to_places=True
        )
    )


async def release(uow: SqlAlchemyUnitOfWork, message_id: UUID, *, by: UUID) -> None:
    """They said it can go: its sends are due, and the question is answered."""
    released = await SettledDeliveries(uow.session).release_held(message_id)
    for delivery in released:
        await facts.emit(
            uow,
            ChannelDeliveryDue(
                pod_id=delivery.pod_id,
                delivery_id=delivery.id,
                target=delivery.target_key,
            ),
        )
    if released:
        await _settle(uow, released[0].pod_id, message_id, by=by, choice=POST_IT)


async def keep_back(
    uow: SqlAlchemyUnitOfWork,
    message_id: UUID,
    *,
    by: UUID | None,
    code: DeliveryReasonCode = DeliveryReasonCode.NOT_POSTED,
    reason: str = NOT_POSTED,
) -> None:
    """It does not go: declined, or its line was deleted while it waited --
    by somebody else (``by`` is ``None``), and then nobody answered."""
    kept = await SettledDeliveries(uow.session).drop_held(
        message_id, code=code, reason=reason
    )
    if not kept:
        return
    if by is not None:
        await _settle(uow, kept[0].pod_id, message_id, by=by, choice=DO_NOT_POST)
        return
    await questions.close_ref(
        uow,
        pod_id=kept[0].pod_id,
        ref=draft_ref(message_id),
        state=QuestionState.CANCELLED,
    )


async def _settle(
    uow: SqlAlchemyUnitOfWork, pod_id: UUID, message_id: UUID, *, by: UUID, choice: str
) -> None:
    await questions.close_ref(
        uow,
        pod_id=pod_id,
        ref=draft_ref(message_id),
        state=QuestionState.ANSWERED,
        answer={"choice": choice},
        by=Principal.member(by),
    )


__all__ = [
    "AWAITING_OK",
    "DO_NOT_POST",
    "POST_IT",
    "ask_to_post",
    "confirms_answers",
    "draft_ref",
    "is_held",
    "keep_back",
    "made_for",
    "release",
]
