"""A call started from a chat is held in that chat.

It used to open a separate "Call with ..." conversation every time: the person
stayed on the chat they were in while the call's turns, the agent's work and
the transcript landed in one they were not looking at, and the agent knew the
chat only as a summary pasted under its first turn. Over HTTP against the real
repositories: a call opened with ``conversation_id`` is that conversation, is
picked up again when opened again, and is refused for a conversation that is
not the caller's own chat.
"""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy import update
from starlette import status

from app.core.infrastructure.db.session import async_session_maker
from app.modules.agent.infrastructure.models import ConversationModel
from app.modules.calls.config import calls_settings

pytestmark = pytest.mark.e2e


async def _chat(scenario, title: str) -> str:
    created = await scenario.owner_client.post(
        f"/pods/{scenario.pod_id}/conversations",
        json={"title": title, "type": "CHAT"},
    )
    assert created.status_code == status.HTTP_201_CREATED, created.text
    return created.json()["id"]


async def test_a_call_from_a_chat_is_held_in_that_chat_and_picked_up_again(
    scenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(calls_settings, "gemini_api_key", "test-key-unused")
    await scenario.create_org_with_pod(name_prefix="calls-in-chat")
    pod_id = scenario.pod_id
    chat_id = await _chat(scenario, "Planning the offsite")

    opened = await scenario.owner_client.post(
        f"/pods/{pod_id}/calls",
        json={"conversation_id": chat_id, "display_name": "Ria"},
    )
    assert opened.status_code == status.HTTP_201_CREATED, opened.text
    assert opened.json()["call_id"] == chat_id

    chat = await scenario.owner_client.get(f"/pods/{pod_id}/conversations/{chat_id}")
    assert chat.status_code == status.HTTP_200_OK, chat.text
    body = chat.json()
    # Still the chat it was: its own title, no call brief in its instructions.
    assert body["title"] == "Planning the offsite"
    mark = body["metadata"]["call"]
    assert mark["call_id"] == chat_id and mark["role"] == "coordinator"
    # Not live until a socket holds it, and the chat records when it became one.
    assert mark["live"] is False and mark["since"]

    again = await scenario.owner_client.post(
        f"/pods/{pod_id}/calls",
        json={"conversation_id": chat_id, "display_name": "Ria"},
    )
    assert again.status_code == status.HTTP_201_CREATED, again.text
    assert again.json()["call_id"] == chat_id
    assert (
        await scenario.owner_client.get(f"/pods/{pod_id}/conversations/{chat_id}")
    ).json()["metadata"]["call"]["since"] == mark["since"]


async def test_a_call_is_refused_in_a_chat_that_is_not_the_callers_own(
    scenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(calls_settings, "gemini_api_key", "test-key-unused")
    await scenario.create_org_with_pod(name_prefix="calls-not-own")
    pod_id = scenario.pod_id
    chat_id = await _chat(scenario, "Mine")
    colleague = await scenario.create_user("calls-other")
    await scenario.add_user_to_pod(user=colleague, role="POD_EDITOR")

    theirs = await scenario.owner_client.post(
        f"/pods/{pod_id}/calls",
        json={"conversation_id": chat_id},
        headers={"Authorization": f"Bearer {colleague['token']}"},
    )
    assert theirs.status_code == status.HTTP_404_NOT_FOUND, theirs.text

    # A sub-agent's conversation belongs to its parent's work, not to a call.
    sub_agent = await _chat(scenario, "A sub-agent")
    async with async_session_maker() as session:
        await session.execute(
            update(ConversationModel)
            .where(ConversationModel.id == UUID(sub_agent))
            .values(parent_id=UUID(chat_id))
        )
        await session.commit()
    refused = await scenario.owner_client.post(
        f"/pods/{pod_id}/calls", json={"conversation_id": sub_agent}
    )
    assert refused.status_code == status.HTTP_409_CONFLICT, refused.text


async def test_a_resumed_call_reads_back_its_whole_tree_and_what_it_missed(
    scenario, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What a reconnect reads, against real rows: every conversation in the
    call by its mark (a sub-agent's own sub-agent included), the relays sent
    after the last transcript was written, and the held time it adds."""
    from datetime import UTC, datetime, timedelta

    from app.core.infrastructure.db.uow_factory import SessionUnitOfWorkFactory
    from app.modules.agent.contracts.calls import (
        CALL_TRANSCRIPT_KEY,
        call_conversations,
        call_lineage,
        held_call,
        missed_relays,
        set_call_live,
    )
    from app.modules.agent.infrastructure.models import MessageModel

    monkeypatch.setattr(calls_settings, "gemini_api_key", "test-key-unused")
    await scenario.create_org_with_pod(name_prefix="calls-resume")
    pod_id = scenario.pod_id
    call_id = await _chat(scenario, "The call")
    opened = await scenario.owner_client.post(
        f"/pods/{pod_id}/calls", json={"conversation_id": call_id}
    )
    assert opened.status_code == status.HTTP_201_CREATED, opened.text
    worker = {"call_id": call_id, "role": "worker", "live": True}
    child = await _chat(scenario, "A sub-agent")
    grandchild = await _chat(scenario, "Its sub-agent")
    unrelated = await _chat(scenario, "Another chat")
    now = datetime.now(UTC)
    async with async_session_maker() as session:
        for conversation_id in (child, grandchild):
            await session.execute(
                update(ConversationModel)
                .where(ConversationModel.id == UUID(conversation_id))
                .values(
                    call=worker,
                    parent_id=UUID(child if conversation_id == grandchild else call_id),
                )
            )
        session.add_all(
            [
                MessageModel(
                    conversation_id=UUID(call_id),
                    sequence=1,
                    role="assistant",
                    kind="NOTIFICATION",
                    text="Said on the call -- ...",
                    message_metadata={CALL_TRANSCRIPT_KEY: "t1"},
                    created_at=now,
                ),
                MessageModel(
                    conversation_id=UUID(call_id),
                    sequence=2,
                    role="assistant",
                    kind="TOOL_CALL",
                    tool_name="relay_to_voice",
                    tool_call_id="r1",
                    tool_args={"text": "Found three venues.", "urgency": "now"},
                    created_at=now + timedelta(seconds=5),
                ),
            ]
        )
        await session.commit()

    unit = SessionUnitOfWorkFactory(async_session_maker)
    async with unit() as uow:
        tree = await call_conversations(uow, UUID(call_id))
        assert set(map(str, tree)) == {call_id, child, grandchild}
        assert unrelated not in map(str, tree)
        lineage = await call_lineage(uow, UUID(call_id))
        assert {str(row[0]) for row in lineage} == {call_id, child, grandchild}
        # Made outside a run here: no spawning run, and so no place it ran.
        assert all(row[1] is None and row[2] is None for row in lineage)
        assert [
            (text, urgency, run)
            for _key, text, urgency, run in await missed_relays(uow, UUID(call_id))
        ] == [("Found three venues.", "now", None)]
        await set_call_live(uow, UUID(call_id), live=True)
        await set_call_live(uow, UUID(call_id), live=False, held_for=90.0)
    async with unit() as uow:
        mark = await held_call(uow, UUID(call_id))
    assert mark is not None and mark.live is False
    assert mark.held_seconds == pytest.approx(90.0)


async def test_a_catch_up_finds_a_missed_relay_behind_any_number_heard(
    scenario,
) -> None:
    """More relays than the read's bound were heard live; the one missed after
    them is still found, because heard ones are left out in the query."""
    from datetime import UTC, datetime, timedelta

    from app.core.infrastructure.db.uow_factory import SessionUnitOfWorkFactory
    from app.modules.agent.contracts.calls import relays_since
    from app.modules.agent.infrastructure.db.calls import (
        MAX_MISSED_RELAYS,
        MAX_RELAY_PAGES,
    )
    from app.modules.agent.infrastructure.models import MessageModel

    await scenario.create_org_with_pod(name_prefix="calls-catchup")
    call_id = UUID(await _chat(scenario, "The call"))
    heard_count = MAX_MISSED_RELAYS * MAX_RELAY_PAGES + 30
    start = datetime.now(UTC)
    async with async_session_maker() as session:
        session.add_all(
            [
                MessageModel(
                    conversation_id=call_id,
                    sequence=index + 1,
                    role="assistant",
                    kind="TOOL_CALL",
                    tool_name="relay_to_voice",
                    tool_call_id=f"heard-{index}",
                    tool_args={"text": f"note {index}", "urgency": "context"},
                    created_at=start + timedelta(milliseconds=index),
                )
                for index in range(heard_count)
            ]
            + [
                MessageModel(
                    conversation_id=call_id,
                    sequence=heard_count + 1,
                    role="assistant",
                    kind="TOOL_CALL",
                    tool_name="relay_to_voice",
                    tool_call_id="missed",
                    tool_args={"text": "India 143 for 1.", "urgency": "now"},
                    created_at=start + timedelta(seconds=5),
                )
            ]
        )
        await session.commit()

    heard = frozenset(f"heard-{index}" for index in range(heard_count))
    async with SessionUnitOfWorkFactory(async_session_maker)() as uow:
        found = await relays_since(
            uow, call_id, start - timedelta(seconds=1), heard=heard
        )
    assert found == [("missed", "India 143 for 1.", "now", None)]


async def test_a_catch_up_finds_a_missed_relay_behind_rows_it_cannot_say(
    scenario,
) -> None:
    """Relay rows stored without a usable text do not use up the read's bound:
    the sayable one after more of them than the bound is still found."""
    from datetime import UTC, datetime, timedelta

    from app.core.infrastructure.db.uow_factory import SessionUnitOfWorkFactory
    from app.modules.agent.contracts.calls import relays_since
    from app.modules.agent.infrastructure.db.calls import (
        MAX_MISSED_RELAYS,
        MAX_RELAY_PAGES,
    )
    from app.modules.agent.infrastructure.models import MessageModel

    await scenario.create_org_with_pod(name_prefix="calls-unsayable")
    call_id = UUID(await _chat(scenario, "The call"))
    unsayable = MAX_MISSED_RELAYS * MAX_RELAY_PAGES + 10
    start = datetime.now(UTC)
    shapes: list[object] = [{}, {"text": None}, {"text": 7}, "not an object"]
    async with async_session_maker() as session:
        session.add_all(
            [
                MessageModel(
                    conversation_id=call_id,
                    sequence=index + 1,
                    role="assistant",
                    kind="TOOL_CALL",
                    tool_name="relay_to_voice",
                    tool_call_id=f"bad-{index}",
                    tool_args=shapes[index % len(shapes)],
                    created_at=start + timedelta(milliseconds=index),
                )
                for index in range(unsayable)
            ]
            + [
                MessageModel(
                    conversation_id=call_id,
                    sequence=unsayable + 1,
                    role="assistant",
                    kind="TOOL_CALL",
                    tool_name="relay_to_voice",
                    tool_call_id="missed",
                    tool_args={"text": "India 143 for 1.", "urgency": "now"},
                    created_at=start + timedelta(seconds=5),
                )
            ]
        )
        await session.commit()

    async with SessionUnitOfWorkFactory(async_session_maker)() as uow:
        found = await relays_since(uow, call_id, start - timedelta(seconds=1))
    assert found == [("missed", "India 143 for 1.", "now", None)]


async def test_a_catch_up_says_relays_and_voiced_reports_in_the_order_written(
    scenario,
) -> None:
    """Reports the call says itself are read back with the relays, oldest
    first, and the ones heard live -- however many -- hide none it missed."""
    from datetime import UTC, datetime, timedelta

    from app.core.infrastructure.db.uow_factory import SessionUnitOfWorkFactory
    from app.modules.agent.contracts.calls import VOICED_KEY, relays_since
    from app.modules.agent.infrastructure.db.calls import MAX_MISSED_RELAYS
    from app.modules.agent.infrastructure.models import MessageModel

    await scenario.create_org_with_pod(name_prefix="calls-voiced")
    call_id = UUID(await _chat(scenario, "The call"))
    start = datetime.now(UTC)
    heard_count = MAX_MISSED_RELAYS + 5

    def voiced(sequence: int, text: str, at: timedelta) -> MessageModel:
        return MessageModel(
            conversation_id=call_id,
            sequence=sequence,
            role="user",
            kind="TEXT",
            text="[call] The person already heard this report ...",
            message_metadata={"source": "subagent_result", VOICED_KEY: text},
            created_at=start + at,
        )

    heard_rows = [
        voiced(index + 1, f"old {index}", timedelta(milliseconds=index))
        for index in range(heard_count)
    ]
    report = voiced(heard_count + 1, "Sunny, 31.", timedelta(seconds=5))
    async with async_session_maker() as session:
        session.add_all(
            [
                *heard_rows,
                report,
                MessageModel(
                    conversation_id=call_id,
                    sequence=heard_count + 2,
                    role="assistant",
                    kind="TOOL_CALL",
                    tool_name="relay_to_voice",
                    tool_call_id="after",
                    tool_args={"text": "Want tomorrow's too?", "urgency": "now"},
                    created_at=start + timedelta(seconds=6),
                ),
            ]
        )
        await session.commit()

    heard = frozenset(f"voiced:{row.id}" for row in heard_rows)
    async with SessionUnitOfWorkFactory(async_session_maker)() as uow:
        found = await relays_since(
            uow, call_id, start - timedelta(seconds=1), heard=heard
        )
    assert found == [
        (f"voiced:{report.id}", "Sunny, 31.", "when_idle", None),
        ("after", "Want tomorrow's too?", "now", None),
    ]


async def test_a_resumed_call_says_reports_nobody_was_connected_to_hear(
    scenario,
) -> None:
    """After the last connection wrote its transcript, a relay and a report
    the call was to say itself both went unheard: a resumed call reads both
    back, oldest first."""
    from datetime import UTC, datetime, timedelta

    from app.core.infrastructure.db.uow_factory import SessionUnitOfWorkFactory
    from app.modules.agent.contracts.calls import (
        CALL_TRANSCRIPT_KEY,
        VOICED_KEY,
        missed_relays,
    )
    from app.modules.agent.infrastructure.models import MessageModel

    await scenario.create_org_with_pod(name_prefix="calls-resume-voiced")
    call_id = UUID(await _chat(scenario, "The call"))
    start = datetime.now(UTC)
    async with async_session_maker() as session:
        session.add_all(
            [
                MessageModel(
                    conversation_id=call_id,
                    sequence=1,
                    role="system",
                    kind="NOTIFICATION",
                    text="Caller: weather?",
                    message_metadata={CALL_TRANSCRIPT_KEY: "t1"},
                    created_at=start,
                ),
                MessageModel(
                    conversation_id=call_id,
                    sequence=2,
                    role="user",
                    kind="TEXT",
                    text="[call] The person already heard this report ...",
                    message_metadata={VOICED_KEY: "Sunny, 31."},
                    created_at=start + timedelta(seconds=1),
                ),
                MessageModel(
                    conversation_id=call_id,
                    sequence=3,
                    role="assistant",
                    kind="TOOL_CALL",
                    tool_name="relay_to_voice",
                    tool_call_id="r1",
                    tool_args={"text": "Want tomorrow's too?", "urgency": "now"},
                    created_at=start + timedelta(seconds=2),
                ),
            ]
        )
        await session.commit()

    async with SessionUnitOfWorkFactory(async_session_maker)() as uow:
        found = await missed_relays(uow, call_id)
    # Keyed as the live call hears them, so one heard meanwhile is not said twice.
    assert [key for key, *_ in found] == [found[0][0], "r1"]
    assert found[0][0].startswith("voiced:")
    assert [relay[1:] for relay in found] == [
        ("Sunny, 31.", "when_idle", None),
        ("Want tomorrow's too?", "now", None),
    ]


async def test_a_run_whose_relay_a_resumed_call_reads_back_is_not_announced_again(
    scenario,
) -> None:
    """A relay sent while nobody was connected is said on resume; when the run
    that sent it ends, it is not announced as finished on top of it."""
    from contextlib import asynccontextmanager
    from datetime import UTC, datetime, timedelta
    from uuid import uuid4

    from app.modules.agent.contracts.calls import CALL_TRANSCRIPT_KEY
    from app.modules.agent.infrastructure.models import (
        AgentRunModel,
        MessageModel,
    )
    from app.modules.calls.services.agents import CallAgents
    from app.modules.calls.services.caller import Party
    from app.modules.calls.services.signals import Finished, Relay

    await scenario.create_org_with_pod(name_prefix="calls-resume-run")
    call_id = UUID(await _chat(scenario, "The call"))
    async with async_session_maker() as session:
        chat = await session.get(ConversationModel, call_id)
        assert chat is not None
        start = datetime.now(UTC)
        run = AgentRunModel(
            id=uuid4(),
            conversation_id=call_id,
            agent_id=chat.agent_id,
            status="running",
            started_at=start,
        )
        session.add(run)
        await session.flush()
        session.add_all(
            [
                MessageModel(
                    conversation_id=call_id,
                    sequence=1,
                    role="system",
                    kind="NOTIFICATION",
                    text="Caller: weather?",
                    message_metadata={CALL_TRANSCRIPT_KEY: "t1"},
                    created_at=start,
                ),
                MessageModel(
                    conversation_id=call_id,
                    agent_run_id=run.id,
                    sequence=2,
                    role="assistant",
                    kind="TOOL_CALL",
                    tool_name="relay_to_voice",
                    tool_call_id="r1",
                    tool_args={"text": "Sunny, 31.", "urgency": "when_idle"},
                    created_at=start + timedelta(seconds=1),
                ),
            ]
        )
        await session.commit()

    @asynccontextmanager
    async def quiet(conversation_id):
        async def nothing():
            return
            yield

        yield nothing()

    party = Party(
        user_id=UUID(scenario.owner_user["id"]), pod_id=UUID(str(scenario.pod_id))
    )
    agents = CallAgents(call_id=call_id, party=party, stream=quiet)
    await agents.start()
    agents._read(
        call_id,
        {
            "type": "message",
            "agent_run_id": str(run.id),
            "data": {"role": "assistant", "kind": "TEXT", "text": "Told them."},
        },
    )
    agents._read(
        call_id, {"type": "completed", "agent_run_id": str(run.id), "data": {}}
    )
    signals = []
    while not agents._signals.empty():
        signals.append(agents._signals.get_nowait())
    await agents.close()
    assert Relay(text="Sunny, 31.", urgency="when_idle") in signals
    assert not any(isinstance(signal, Finished) for signal in signals)
