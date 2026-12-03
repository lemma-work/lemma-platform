"""What a live call's team reports, and the workers a call opens itself.

A lone sub-agent's short report is delivered into the call's coordinator
marked as said: the call says it to the person at once, and the coordinator
reads that the person already heard it. With other work going, a long report,
or no live call, the report is an ordinary one for the coordinator to relay.

A call coordinated by decisions opens its own workers under the call's
conversation and gives each its requests; they report to nobody.

No worker and no model: runs are started with the enqueue suppressed and
finished by hand, which is all the delivery rules look at.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest

from app.core.domain.errors import DomainError
from app.core.infrastructure.db.session import async_session_maker
from app.core.infrastructure.db.uow_factory import (
    SessionUnitOfWorkFactory,
    create_uow_from_session_maker,
)
from app.modules.agent.contracts.calls import (
    call_tasks,
    call_working,
    open_call_worker,
    speak_into_worker,
)
from app.modules.agent.domain.calls import (
    MAX_VOICED_CHARS,
    VOICED_KEY,
    VOICED_LEAD,
    CallMark,
    CallRole,
)
from app.modules.agent.domain.context import ToolContext
from app.modules.agent.domain.subagent_results import RESULT_SOURCE
from app.modules.agent.domain.value_objects import AgentRunStatus, MessageRole
from app.modules.agent.infrastructure.db.conversations import Conversations
from app.modules.agent.infrastructure.db.runs import Runs
from app.modules.agent.services.run_dispatch import suppress_agent_run_enqueue
from app.modules.agent.services.subagent_result_delivery import SubagentResultDelivery
from app.modules.agent.services.subagent_service import SubAgentService
from app.modules.agent.tests.e2e.lifecycle_helpers import (
    Seeded,
    finish,
    messages,
    owner_uow,
    running_run,
    runs,
    seeded_conversation,
    uow_factory,
)

pytestmark = [pytest.mark.e2e]


async def _live_call(scenario, *, live: bool = True) -> Seeded:
    call = await seeded_conversation(scenario)
    async with create_uow_from_session_maker(async_session_maker) as uow:
        await Conversations(uow).set_call(
            call.conversation_id,
            CallMark(
                call_id=call.conversation_id,
                role=CallRole.COORDINATOR,
                live=live,
                since=datetime.now(UTC),
            ),
        )
        await uow.commit()
    return call


async def _spawn(call: Seeded, run_id: UUID, task: str) -> tuple[UUID, UUID]:
    deps = ToolContext(
        user_id=call.user_id,
        pod_id=call.pod_id,
        conversation_id=call.conversation_id,
        workload_id=call.agent_id,
        agent_name=call.agent_name,
        agent_run_id=run_id,
    )
    service = SubAgentService(SessionUnitOfWorkFactory(async_session_maker))
    with suppress_agent_run_enqueue():
        handle = await service.spawn(deps, input_data=task)
    assert handle.run_id is not None
    return handle.conversation_id, handle.run_id


async def _answers(run_id: UUID, answer: str) -> None:
    async with create_uow_from_session_maker(async_session_maker) as uow:
        await Runs(uow).finish_agent_run(
            agent_run_id=run_id,
            status=AgentRunStatus.COMPLETED,
            output_data={"answer": answer},
        )
        await uow.commit()


async def _settle(conversation_id: UUID) -> None:
    with suppress_agent_run_enqueue():
        await SubagentResultDelivery(uow_factory()).settle(
            conversation_id=conversation_id
        )


async def _reports(call: Seeded) -> list[tuple[str, object]]:
    return [
        (message.text or "", (message.metadata or {}).get(VOICED_KEY))
        for message in await messages(call.conversation_id)
        if message.role == MessageRole.USER
        and (message.metadata or {}).get("source") == RESULT_SOURCE
    ]


async def test_a_lone_short_report_is_said_by_the_call_and_marked_heard(
    scenario,
) -> None:
    call = await _live_call(scenario)
    coordinator_run = await running_run(call)
    child, child_run = await _spawn(call, coordinator_run, "Weather in Pune now.")
    await finish(coordinator_run)
    await _settle(call.conversation_id)

    await _answers(child_run, "Sunny and 31 degrees.")
    await _settle(child)

    [(text, voiced)] = await _reports(call)
    assert voiced == "Sunny and 31 degrees."
    # The coordinator reads it as heard, so it does not say it again.
    assert text.startswith(VOICED_LEAD) and "Sunny and 31 degrees." in text


async def test_a_report_with_other_work_going_waits_for_the_coordinator(
    scenario,
) -> None:
    call = await _live_call(scenario)
    coordinator_run = await running_run(call)
    first, first_run = await _spawn(call, coordinator_run, "Flights to Goa.")
    await _spawn(call, coordinator_run, "Hotels near Baga.")
    await finish(coordinator_run)
    await _settle(call.conversation_id)

    await _answers(first_run, "Indigo at 6:10.")
    await _settle(first)

    [(text, voiced)] = await _reports(call)
    assert voiced is None and not text.startswith(VOICED_LEAD)


async def test_a_report_while_the_coordinator_works_is_the_coordinators(
    scenario,
) -> None:
    """A coordinator run going -- answering another turn -- may be relaying
    something else: the report waits for it rather than talking over it."""
    call = await _live_call(scenario)
    first_run = await running_run(call)
    child, child_run = await _spawn(call, first_run, "Weather in Pune now.")
    await finish(first_run)
    await _settle(call.conversation_id)
    await running_run(call)

    await _answers(child_run, "Sunny and 31 degrees.")
    await _settle(child)

    [(_, voiced)] = await _reports(call)
    assert voiced is None


async def test_a_call_taken_over_reads_back_its_tasks(scenario) -> None:
    call = await _live_call(scenario)
    coordinator_run = await running_run(call)
    done, done_run = await _spawn(call, coordinator_run, "Weather in Pune\nnow")
    going, _ = await _spawn(call, coordinator_run, "Flights to Goa")
    await _answers(done_run, "Sunny, 31.")
    async with owner_uow(call) as uow:
        tasks = await call_tasks(uow, call.conversation_id)
    by_id = {task.conversation_id: task for task in tasks}
    assert by_id[done].state == "done" and by_id[done].report == "Sunny, 31."
    assert by_id[done].brief.startswith("Weather in Pune")
    assert by_id[going].state == "working" and by_id[going].report is None


async def test_a_task_still_working_is_read_back_however_many_came_after(
    scenario,
) -> None:
    from app.modules.agent.infrastructure.db.calls import MAX_RESTORED_TASKS

    call = await _live_call(scenario)
    coordinator_run = await running_run(call)
    oldest, _ = await _spawn(call, coordinator_run, "Long research task")
    await finish(coordinator_run)
    for index in range(MAX_RESTORED_TASKS):
        # A run may delegate only so many tasks: one run each here.
        spawner = await running_run(call)
        _, run = await _spawn(call, spawner, f"Quick lookup {index}")
        await _answers(run, f"Answer {index}.")
        await finish(spawner)
    async with owner_uow(call) as uow:
        tasks = await call_tasks(uow, call.conversation_id)
    assert len(tasks) == MAX_RESTORED_TASKS + 1
    assert tasks[0].conversation_id == oldest and tasks[0].state == "working"


@pytest.mark.parametrize("live", [True, False])
async def test_a_long_report_or_one_after_the_call_is_the_coordinators(
    scenario, live: bool
) -> None:
    call = await _live_call(scenario, live=live)
    coordinator_run = await running_run(call)
    child, child_run = await _spawn(call, coordinator_run, "Compare venues.")
    await finish(coordinator_run)
    await _settle(call.conversation_id)

    answer = "Short." if not live else "x" * (MAX_VOICED_CHARS + 1)
    await _answers(child_run, answer)
    await _settle(child)

    [(_, voiced)] = await _reports(call)
    assert voiced is None


async def test_a_call_opens_workers_that_report_to_nobody(scenario) -> None:
    call = await _live_call(scenario)
    async with owner_uow(call) as uow:
        worker = await open_call_worker(
            uow,
            call_id=call.conversation_id,
            user_id=call.user_id,
            pod_id=call.pod_id,
        )
        await uow.commit()
    async with create_uow_from_session_maker(async_session_maker) as uow:
        opened = await Conversations(uow).get_conversation(worker)
    assert opened is not None
    assert opened.parent_id == call.conversation_id
    assert opened.reports_to_parent is False
    assert opened.call is not None and opened.call.role is CallRole.WORKER
    assert opened.call.call_id == call.conversation_id

    with suppress_agent_run_enqueue():
        async with owner_uow(call) as uow:
            await speak_into_worker(
                uow,
                call_id=call.conversation_id,
                conversation_id=worker,
                user_id=call.user_id,
                pod_id=call.pod_id,
                content="[caller] weather in Pune",
            )
            await uow.commit()
    assert len(await runs(worker)) == 1

    # The call's own conversation is not one of its workers.
    with pytest.raises(DomainError):
        async with owner_uow(call) as uow:
            await speak_into_worker(
                uow,
                call_id=call.conversation_id,
                conversation_id=call.conversation_id,
                user_id=call.user_id,
                pod_id=call.pod_id,
                content="[caller] hello",
            )


async def test_a_call_that_is_not_live_opens_no_worker(scenario) -> None:
    call = await _live_call(scenario, live=False)
    with pytest.raises(DomainError):
        async with owner_uow(call) as uow:
            await open_call_worker(
                uow,
                call_id=call.conversation_id,
                user_id=call.user_id,
                pod_id=call.pod_id,
            )


async def test_anyone_working_anywhere_in_the_call_counts(scenario) -> None:
    """Asked of the database in one question, so no cap on the call's list of
    conversations leaves a working one out: a sub-agent's own sub-agent too."""
    call = await _live_call(scenario)
    coordinator_run = await running_run(call)
    child, child_run = await _spawn(call, coordinator_run, "Research")
    await finish(coordinator_run)
    async with owner_uow(call) as uow:
        assert await call_working(uow, call.conversation_id)
    await _answers(child_run, "Done.")
    async with owner_uow(call) as uow:
        assert not await call_working(uow, call.conversation_id)
