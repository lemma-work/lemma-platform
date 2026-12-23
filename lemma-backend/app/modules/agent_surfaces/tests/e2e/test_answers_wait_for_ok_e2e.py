"""An answer made with a member's access, where people outside the pod read it.

It waits for that member's OK before it is posted, and deleting it later
deletes the platform's copy. Real Telegram group, real run, fake Telegram:

* with a stranger in the group the answer is held: nothing reaches the group,
  the timeline shows teammates only that it was given, and the asker is asked
  in their own channel -- "Post it" sends it, "Don't post" keeps it theirs;
* sharing the line itself is the same yes, and closes the question;
* an agent cannot say yes for them, by answering or by sharing;
* a group of members only posts as it always did, unless it is set to wait;
  one set never to wait posts in front of strangers;
* a posted answer deleted by whoever it was made for is deleted in the group,
  every message a long one went as; a platform that refuses leaves a send that
  says the copy may still be there.
"""

from __future__ import annotations

from itertools import count
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.infrastructure.db.session import async_session_maker
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.infrastructure.db.uow_factory import SessionUnitOfWorkFactory
from app.core.infrastructure.work import WorkClass, WorkRegistry
from app.core.infrastructure.work.testing import make_due, run_until_idle
from app.modules.agent_surfaces.domain.ingress_request import (
    SurfacePlatformWebhookIngress,
)
from app.modules.agent_surfaces.events.line_retract_work import (
    register_line_retract_work,
)
from app.modules.agent_surfaces.services.retractions import TAKEN_BACK
from app.modules.agent_surfaces.tests.e2e.group_timeline import a_stranger, say
from app.modules.agent_surfaces.tests.e2e.scripted_llm import (
    process_ingress_and_run_scripted,
    script_text,
)
from app.modules.agent_surfaces.tests.e2e.surface_work_support import (
    direct_lines,
    send_deliveries,
)
from app.modules.agent_surfaces.tests.e2e.test_outsider_isolation_e2e import (
    _group_with_owner,
)
from app.modules.agent_surfaces.tests.e2e.test_telegram_group_outsiders_e2e import (
    GROUP_CHAT,
    MEMBER_TELEGRAM_ID,
    STRANGER_TELEGRAM_ID,
    _group_message,
)
from app.modules.channels.contracts import Principal, Sender, Source
from app.modules.channels.contracts import questions as channel_questions

pytestmark = [pytest.mark.e2e, pytest.mark.drives_work]

ANSWER = "The margin on this deal is 41 percent."
_MESSAGE_IDS = count(7100)


async def _strangers_join(db_session: AsyncSession, group: Source) -> None:
    tom = await a_stranger(
        db_session, group, telegram_id=str(STRANGER_TELEGRAM_ID), name="Tom"
    )
    await say(
        db_session,
        group,
        "Hello all",
        sender=Sender.contact(tom.contact_id, display_name="Tom"),
    )
    await db_session.commit()


async def _ask(db_session: AsyncSession, answer: str = ANSWER) -> None:
    await process_ingress_and_run_scripted(
        db_session,
        SurfacePlatformWebhookIngress(
            source="telegram",
            payload=_group_message(
                text="@lemmabot what's our margin?",
                message_id=next(_MESSAGE_IDS),
                sender_id=MEMBER_TELEGRAM_ID,
                first_name="Arjun",
            ),
            headers={},
        ),
        script=[script_text(answer)],
    )


def _in_group(message_store) -> list[str]:
    return [
        str(sent.get("text") or sent.get("rich_message") or "")
        for sent in message_store.get_all("TELEGRAM")
        if str(sent.get("chat_id")) == str(GROUP_CHAT)
    ]


async def _agent_line(scenario, group: Source) -> dict:
    page = await scenario.owner_client.get(
        f"/pods/{scenario.pod_id}/channels/{group.channel_id}/messages"
    )
    assert page.status_code == 200, page.text
    return [i for i in page.json()["items"] if i["sender"]["kind"] == "AGENT"][-1]


async def _question(scenario, db_session: AsyncSession) -> tuple[str, str]:
    """The asker's own channel, and the line there that asks."""
    asked = [
        line
        for line in await direct_lines(
            db_session, pod_id=scenario.pod_id, user_id=scenario.owner_user["id"]
        )
        if line.client_message_id and line.client_message_id.startswith("draft:")
    ]
    assert len(asked) == 1
    assert ANSWER in asked[0].body
    return str(asked[0].channel_id), str(asked[0].id)


async def _answer(scenario, asked: tuple[str, str], choice: str):
    channel_id, line_id = asked
    return await scenario.owner_client.post(
        f"/pods/{scenario.pod_id}/channels/{channel_id}/messages/{line_id}/answer",
        json={"answer": {"choice": choice}},
    )


async def _retract() -> int:
    registry = WorkRegistry()
    register_line_retract_work(registry)
    await make_due(async_session_maker)
    return await run_until_idle(
        async_session_maker, registry=registry, classes=[WorkClass.DELIVERY]
    )


async def _set(scenario, group: Source, value: bool | None) -> dict:
    changed = await scenario.owner_client.patch(
        f"/pods/{scenario.pod_id}/channels/{group.channel_id}/sources/{group.id}",
        json={"confirm_answers": value},
    )
    assert changed.status_code == 200, changed.text
    return changed.json()


@pytest.fixture
async def group(scenario, db_session, fake_telegram, monkeypatch) -> Source:
    _, made, _ = await _group_with_owner(
        scenario, db_session, fake_telegram, monkeypatch
    )
    await db_session.commit()
    return made


async def test_an_answer_strangers_would_read_waits_and_goes_on_a_yes(
    scenario, db_session: AsyncSession, message_store, group: Source
):
    await _strangers_join(db_session, group)
    await _ask(db_session)

    assert not any("41 percent" in said for said in _in_group(message_store))
    held = await _agent_line(scenario, group)
    assert (held["visibility"], held["can_share"]) == ("asker_only", True)
    assert [d["status"] for d in held["delivered"]] == ["SKIPPED"]
    asked = await _question(scenario, db_session)

    with pytest.raises(channel_questions.AnswerRefused):
        await channel_questions.answer(
            SessionUnitOfWorkFactory(async_session_maker),
            message_id=UUID(asked[1]),
            by=Principal.member(UUID(scenario.owner_user["id"])),
            given={"choice": "Post it"},
            through_agent=True,
        )
    vague = await _answer(scenario, asked, "sure I guess")
    assert vague.status_code == 422, vague.text
    assert await send_deliveries() == 0

    said_yes = await _answer(scenario, asked, "Post it")
    assert said_yes.status_code == 200, said_yes.text
    assert said_yes.json()["question"]["state"] == "ANSWERED"
    await send_deliveries()

    assert sum("41 percent" in said for said in _in_group(message_store)) == 1
    posted = await _agent_line(scenario, group)
    assert posted["visibility"] == "channel"
    assert [d["status"] for d in posted["delivered"]] == ["SENT"]


async def test_a_no_keeps_the_answer_to_whoever_asked(
    scenario, db_session: AsyncSession, message_store, group: Source
):
    await _strangers_join(db_session, group)
    await _ask(db_session)
    said_no = await _answer(
        scenario, await _question(scenario, db_session), "Don't post"
    )
    assert said_no.status_code == 200, said_no.text
    await send_deliveries()

    assert not any("41 percent" in said for said in _in_group(message_store))
    kept = await _agent_line(scenario, group)
    assert (kept["text"], kept["visibility"]) == (ANSWER, "asker_only")


async def test_sharing_the_line_posts_it_and_settles_the_question(
    scenario, db_session: AsyncSession, message_store, group: Source
):
    await _strangers_join(db_session, group)
    await _ask(db_session)
    held = await _agent_line(scenario, group)
    asked = await _question(scenario, db_session)

    shared = await scenario.owner_client.post(
        f"/pods/{scenario.pod_id}/channels/{group.channel_id}"
        f"/messages/{held['id']}/share"
    )
    assert shared.status_code == 200, shared.text
    await send_deliveries()
    assert sum("41 percent" in said for said in _in_group(message_store)) == 1
    late = await _answer(scenario, asked, "Don't post")
    assert late.status_code == 409, late.text


async def test_a_group_of_members_posts_at_once_unless_set_to_wait(
    scenario, db_session: AsyncSession, message_store, group: Source
):
    await _ask(db_session)
    assert sum("41 percent" in said for said in _in_group(message_store)) == 1

    assert (await _set(scenario, group, True))["confirms_answers_now"] is True
    await _ask(db_session)
    assert sum("41 percent" in said for said in _in_group(message_store)) == 1

    await _strangers_join(db_session, group)
    assert (await _set(scenario, group, False))["confirms_answers_now"] is False
    await _ask(db_session)
    assert sum("41 percent" in said for said in _in_group(message_store)) == 2

    by_default = await _set(scenario, group, None)
    assert by_default["confirm_answers"] is None
    assert by_default["confirms_answers_now"] is True


async def test_a_posted_answer_deleted_here_is_deleted_there(
    scenario, db_session: AsyncSession, message_store, group: Source
):
    long_answer = "\n\n".join(f"Point {n}: {'detail ' * 60}" for n in range(16))
    await _ask(db_session, long_answer)
    parts = sum("detail" in said for said in _in_group(message_store))
    assert parts > 1
    line = await _agent_line(scenario, group)
    path = f"/pods/{scenario.pod_id}/channels/{group.channel_id}/messages/{line['id']}"

    deleted = await scenario.owner_client.delete(path)
    assert deleted.status_code == 204, deleted.text
    assert await _retract() == 1

    gone = message_store.get_all("TELEGRAM_DELETE")
    assert len({one["message_id"] for one in gone}) == parts
    assert {str(one["chat_id"]) for one in gone} == {str(GROUP_CHAT)}
    sends = await scenario.owner_client.get(f"{path}/deliveries")
    assert [d["reason"] for d in sends.json()["items"]] == [TAKEN_BACK]


async def test_a_platform_that_refuses_leaves_the_send_saying_so(
    scenario, db_session: AsyncSession, fake_telegram, group: Source
):
    await _ask(db_session)
    line = await _agent_line(scenario, group)
    path = f"/pods/{scenario.pod_id}/channels/{group.channel_id}/messages/{line['id']}"
    fake_telegram.refuse_next["deleteMessage"] = 1
    assert (await scenario.owner_client.delete(path)).status_code == 204
    await _retract()
    sends = await scenario.owner_client.get(f"{path}/deliveries")
    assert [d["reason"] for d in sends.json()["items"]] == [
        "Deleted here. The copy sent to Telegram may still be there."
    ]


async def test_a_waiting_answer_deleted_is_never_asked_about_again(
    scenario, db_session: AsyncSession, message_store, group: Source
):
    await _strangers_join(db_session, group)
    await _ask(db_session)
    line = await _agent_line(scenario, group)
    asked = await _question(scenario, db_session)
    gone = await scenario.owner_client.delete(
        f"/pods/{scenario.pod_id}/channels/{group.channel_id}/messages/{line['id']}"
    )
    assert gone.status_code == 204, gone.text
    async with async_session_maker() as session:
        question = await channel_questions.question_of(
            SqlAlchemyUnitOfWork(session), UUID(asked[1])
        )
    assert question is not None and not question.is_waiting
    assert (await _answer(scenario, asked, "Post it")).status_code == 409
    assert await send_deliveries() == 0
