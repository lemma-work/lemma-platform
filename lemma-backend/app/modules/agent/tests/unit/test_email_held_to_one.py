"""A member's new email thread during a release, before migration 0082.

For a few minutes of a release this code runs against the schema before it
(CONTRIBUTING, expand then contract), whose unique index still holds a
member's email to one conversation per agent. Opening a second is refused
there; the email continues the one they have instead of being lost. Any
other refusal is not explained away.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.modules.agent.infrastructure.db.channel_conversations import (
    ChannelConversations,
    Held,
)

pytestmark = pytest.mark.unit


class _Refused(Exception):
    def __init__(self, constraint_name: str) -> None:
        super().__init__(constraint_name)
        self.constraint_name = constraint_name


def _refused_on(constraint: str) -> IntegrityError:
    return IntegrityError("INSERT INTO agent_conversations", {}, _Refused(constraint))


def _seats(held) -> tuple[ChannelConversations, list[str]]:
    savepoints: list[str] = []

    @asynccontextmanager
    async def begin_nested():
        savepoints.append("begun")
        yield

    session = SimpleNamespace(
        begin_nested=begin_nested, scalar=AsyncMock(return_value=held)
    )
    return ChannelConversations(SimpleNamespace(session=session)), savepoints


def _where() -> dict:
    return {
        "channel_id": uuid4(),
        "pod_id": uuid4(),
        "agent_id": uuid4(),
        "user_id": uuid4(),
    }


async def test_a_second_email_conversation_refused_by_the_old_index_continues_the_one_held():
    held = uuid4()
    seats, savepoints = _seats(held)

    async def opening():
        raise _refused_on("uq_agent_conversations_channel_person")

    found = await seats.opened_or_held(opening, **_where())

    assert found == Held(conversation_id=held)
    assert savepoints == ["begun"]


async def test_an_opening_the_schema_allows_is_returned_as_opened():
    seats, _ = _seats(None)
    opened = object()

    async def opening():
        return opened

    assert await seats.opened_or_held(opening, **_where()) is opened


async def test_any_other_refusal_reaches_the_caller():
    seats, _ = _seats(uuid4())

    async def opening():
        raise _refused_on("agent_conversations_pkey")

    with pytest.raises(IntegrityError):
        await seats.opened_or_held(opening, **_where())


async def test_a_refusal_with_no_conversation_held_reaches_the_caller():
    seats, _ = _seats(None)

    async def opening():
        raise _refused_on("uq_agent_conversations_channel_person")

    with pytest.raises(IntegrityError):
        await seats.opened_or_held(opening, **_where())
