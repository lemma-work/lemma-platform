"""What answering "post this answer?" does (``services/drafts``)."""

from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from app.core.infrastructure.db.session import async_session_maker
from app.core.infrastructure.db.uow_factory import SessionUnitOfWorkFactory
from app.modules.channels.domain.entities import QuestionAsker
from app.modules.channels.infrastructure.repository import ChannelRepository
from app.modules.channels.infrastructure.lines import LineRepository
from app.modules.channels.services.drafts import DO_NOT_POST, POST_IT, keep_back
from app.modules.channels.services.messages import LineRefused, MemberLines
from app.modules.channels.services.questions import (
    Answering,
    AnswerRefused,
    answers_for,
)


def _chosen(answer: Mapping[str, object]) -> str:
    """Which of the two they picked. Words that are neither are refused:
    posting is never read into something vaguer."""
    said = answer.get("choice") or answer.get("text")
    if isinstance(said, str):
        for choice in (POST_IT, DO_NOT_POST):
            if said.strip().casefold() == choice.casefold():
                return choice
    raise AnswerRefused(f"Choose “{POST_IT}” or “{DO_NOT_POST}”", status_code=422)


@answers_for(QuestionAsker.DRAFT)
async def answer_draft(answering: Answering) -> Mapping[str, object] | None:
    choice = _chosen(answering.answer)
    user_id = answering.by.user_id
    asked = answering.question.asked_by
    if user_id is None or asked is None:
        raise AnswerRefused("That answer is gone", status_code=404)
    message_id = UUID(asked.key)
    async with SessionUnitOfWorkFactory(async_session_maker)() as uow:
        line = await LineRepository(uow.session).get(message_id)
        channel = (
            await ChannelRepository(uow.session).get(line.channel_id) if line else None
        )
        if channel is None:
            raise AnswerRefused("That answer is gone", status_code=404)
        if choice == POST_IT:
            try:
                await MemberLines(uow).share(channel, message_id, user_id=user_id)
            except LineRefused as refused:
                raise AnswerRefused(
                    str(refused), status_code=refused.status_code
                ) from refused
        else:
            await keep_back(uow, message_id, by=user_id)
        await uow.commit()
    return {"choice": choice}
