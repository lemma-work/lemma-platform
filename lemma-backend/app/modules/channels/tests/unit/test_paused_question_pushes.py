"""A paused run's question is pushed only when nothing showed it to them.

A run asked by email that pauses on ``ask_user`` has its prompt shown in that
email thread by the surface, and its question line is that prompt, at the
email place. It used to be pushed as well -- a question waiting on a member
always called them -- and a push by email opens a new chain: the question
arrived twice. A run asked nowhere (a scheduled run) has nothing showing it
outside the app, so its line still calls the member, once.

``fan_out`` folds a line for each member who hears of it; these are the two
decisions it is made of: whom the question calls (``calls_for_answer``) and
whether a seat hears of the line (``_hears``). The rows themselves are watched
against Postgres in ``channels/tests/e2e/test_delivery_producers_e2e.py``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

# Through the contracts, which load ``pushes`` the way the app does: importing
# it first meets its cycle with ``services.messages`` half-built.
from app.modules.channels.contracts import (
    Asker,
    Channel,
    ChannelKind,
    ChannelMessage,
    Member,
    Principal,
    Question,
    QuestionKind,
    QuestionState,
    Sender,
    Visibility,
)
from app.modules.channels.services.pushes import _hears, calls_for_answer

pytestmark = pytest.mark.unit

MEMBER = uuid4()
EMAIL_PLACE = uuid4()


def _their_channel() -> Channel:
    now = datetime.now(UTC)
    return Channel(
        id=uuid4(),
        pod_id=uuid4(),
        kind=ChannelKind.DIRECT,
        visibility=Visibility.PRIVATE,
        member_user_id=MEMBER,
        created_at=now,
        last_line_at=now,
    )


def _question(channel: Channel, asker: Asker) -> Question:
    return Question(
        message_id=uuid4(),
        channel_id=channel.id,
        pod_id=channel.pod_id,
        ref=f"tool:{asker.conversation_id}:{asker.key}",
        kind=QuestionKind.ASK,
        state=QuestionState.OPEN,
        question={"tool": "ask_user", "prompt": "Which draft?"},
        awaits=Principal.member(MEMBER),
        asker=asker.kind,
        asked_by=asker,
    )


def _paused_question(
    channel: Channel,
    *,
    at: UUID | None,
    asker: Asker | None = None,
) -> tuple[ChannelMessage, Question]:
    """The agent's line asking what its run paused on, ``at`` a place or none."""
    asker = asker or Asker.tool(uuid4(), "call-1")
    question = _question(channel, asker)
    line = ChannelMessage(
        id=question.message_id,
        channel_id=channel.id,
        pod_id=channel.pod_id,
        seq=7,
        sender=Sender.agent(uuid4(), on_behalf_of=Principal.member(MEMBER)),
        text="On it. Which draft should I add this to?",
        created_at=datetime.now(UTC),
        target_source_id=at,
        reply_to_id=uuid4() if at is not None else None,
        conversation_id=asker.conversation_id,
        agent_run_id=uuid4(),
        question=question,
    )
    return line, question


def _seat(channel: Channel) -> Member:
    return Member(channel_id=channel.id, user_id=MEMBER)


def _told(channel: Channel, line: ChannelMessage, question: Question) -> bool:
    """Whether ``fan_out`` folds the line for the member: heard by their seat,
    or called as somebody it waits on."""
    awaited = calls_for_answer(question, line)
    return awaited == MEMBER or _hears(
        channel, line, _seat(channel), named=set(), awaited=awaited
    )


def test_a_pause_asked_at_an_email_place_is_pushed_to_nobody():
    """Its surface showed it in the email thread: the line at that place is
    that prompt, and nothing calls the member about it again."""
    channel = _their_channel()
    line, question = _paused_question(channel, at=EMAIL_PLACE)

    assert calls_for_answer(question, line) is None
    assert _told(channel, line, question) is False


def test_a_scheduled_runs_pause_is_pushed_to_its_member_once():
    """Asked nowhere: nothing outside the app showed it, so it calls them --
    one member, one fold, urgent."""
    channel = _their_channel()
    line, question = _paused_question(channel, at=None)

    assert calls_for_answer(question, line) == MEMBER
    assert _told(channel, line, question) is True


def test_a_question_a_conversation_put_to_them_at_a_place_still_calls():
    """Only a paused run's own question is shown by its surface: a question
    another conversation asked them (``channel_post``) still calls them."""
    channel = _their_channel()
    asker = Asker.message(uuid4(), "batch-1")
    line, question = _paused_question(channel, at=EMAIL_PLACE, asker=asker)

    assert calls_for_answer(question, line) == MEMBER
    assert _told(channel, line, question) is True


def test_a_line_asking_nothing_calls_nobody():
    channel = _their_channel()
    line, _ = _paused_question(channel, at=None)

    assert calls_for_answer(None, line) is None
