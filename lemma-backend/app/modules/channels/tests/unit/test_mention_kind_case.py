"""A mention's ``kind`` is read in any case: ``member`` names the same person
as ``MEMBER``. Anything else is still refused."""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.channels.api.message_schemas import (
    ChannelEditRequest,
    ChannelPostRequest,
)
from app.modules.channels.domain.parts import MentionPart, read_parts

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("kind", ["member", "Member", "MEMBER"])
def test_a_mention_kind_is_upper_cased(kind: str) -> None:
    part = MentionPart.model_validate({"type": "mention", "kind": kind, "id": uuid4()})
    assert part.kind == "MEMBER"


def test_a_post_and_an_edit_take_lower_case_kinds() -> None:
    agent = uuid4()
    posted = ChannelPostRequest.model_validate(
        {"text": "hi", "parts": [{"type": "mention", "kind": "agent", "id": agent}]}
    )
    edited = ChannelEditRequest.model_validate(
        {"parts": [{"type": "mention", "kind": "contact", "id": agent}]}
    )
    assert [p.kind for p in posted.parts] == ["AGENT"]  # type: ignore[union-attr]
    assert edited.parts is not None
    assert [p.kind for p in edited.parts] == ["CONTACT"]  # type: ignore[union-attr]


def test_an_unknown_kind_is_still_refused() -> None:
    with pytest.raises(ValidationError):
        MentionPart.model_validate({"type": "mention", "kind": "robot", "id": uuid4()})
    with pytest.raises(ValidationError):
        MentionPart.model_validate({"type": "mention", "kind": 3, "id": uuid4()})


def test_a_stored_lower_case_kind_is_read_rather_than_dropped() -> None:
    [part] = read_parts([{"type": "mention", "kind": "member", "id": str(uuid4())}])
    assert isinstance(part, MentionPart) and part.kind == "MEMBER"
