"""A call coordinated by decisions: each turn routed to a task, each report judged."""

from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID, uuid4

import pytest

from app.modules.calls.domain.board import TaskState, TaskView
from app.modules.calls.services.coordinator import Handled, Turn
from app.modules.calls.services.decision_coordinator import (
    DecisionCoordinator,
    Destination,
    route_from,
)
from app.modules.calls.services.decision_questions import route_schema
from app.modules.calls.services.gate import Caller
from app.modules.calls.services.signals import TaskUpdate
from app.modules.decisions.contracts import (
    Answer,
    DecisionCaller,
    DecisionRequest,
    DecisionResult,
    DecisionUnavailableError,
)
from app.modules.decisions.domain.questions import normalize_schema

pytestmark = pytest.mark.unit


def _result(**answers: Answer) -> DecisionResult:
    return DecisionResult(answers=answers, provider="typesafe", model="jev-latest")


class Decide:
    """Answers from a script, in order, and remembers what it was asked."""

    def __init__(self, *results: DecisionResult | Exception) -> None:
        self.results = list(results)
        self.asked: list[DecisionRequest] = []

    async def __call__(
        self, request: DecisionRequest, *, caller: DecisionCaller
    ) -> DecisionResult:
        assert caller.source_type == "call"
        self.asked.append(request)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class Workers:
    def __init__(self) -> None:
        self.opened: list[tuple[UUID, str]] = []
        self.given: list[tuple[UUID, str]] = []

    async def open_task(self, label: str) -> UUID:
        conversation_id = uuid4()
        self.opened.append((conversation_id, label))
        return conversation_id

    async def give(self, conversation_id: UUID, content: str) -> None:
        self.given.append((conversation_id, content))


def _coordinator(decide: Decide, workers: Workers) -> DecisionCoordinator:
    caller = Caller(
        user_id=uuid4(), organization_id=None, pod_id=uuid4(), call_id=uuid4()
    )
    return DecisionCoordinator(workers=workers, caller=caller, decide=decide)


def _turn(text: str, *tasks: TaskView) -> Turn:
    return Turn(
        text=text,
        recent=["Caller: plan the Goa offsite", "Voice: On it."],
        unsent=[],
        status="",
        tasks=tasks,
    )


def _task(label: str, state: TaskState = TaskState.WORKING) -> TaskView:
    return TaskView(uuid4(), label, state, "")


@pytest.mark.parametrize(
    ("answers", "targets", "expected"),
    [
        # Confident conversation stays with the voice.
        ({"action": Answer("voice", 0.9)}, 2, Destination.VOICE),
        ({"action": Answer("voice", None)}, 2, Destination.VOICE),
        # Unsure conversation is work: with a confident task it goes there...
        (
            {"action": Answer("voice", 0.5), "target": Answer("t1", 0.9)},
            2,
            Destination.EXISTING,
        ),
        # ...and with no task at all it is a new one.
        ({"action": Answer("voice", 0.5)}, 0, Destination.NEW),
        ({"action": Answer("new", 0.4)}, 3, Destination.NEW),
        (
            {"action": Answer("existing", 0.9), "target": Answer("t0", 0.8)},
            1,
            Destination.EXISTING,
        ),
        # Work with no confident destination is asked about when it could go
        # to more than one task, and is the one task's when there is one.
        (
            {"action": Answer("existing", 0.9), "target": Answer("t0", 0.3)},
            2,
            Destination.CLARIFY,
        ),
        (
            {"action": Answer("existing", 0.9), "target": Answer("none", 0.9)},
            1,
            Destination.NEW,
        ),
        # A target the question never offered is no target.
        (
            {"action": Answer("existing", 0.9), "target": Answer("t7", 0.9)},
            2,
            Destination.CLARIFY,
        ),
        ({"action": Answer("clarify", 0.9)}, 2, Destination.CLARIFY),
        ({"action": Answer("clarify", 0.9)}, 0, Destination.NEW),
    ],
)
def test_a_routing_answer_leans_the_way_that_loses_nothing(
    answers: Mapping[str, Answer], targets: int, expected: Destination
) -> None:
    assert route_from(_result(**answers), targets).to is expected


def test_a_routing_decision_that_failed_opens_a_task() -> None:
    # Dropping a request is the one outcome worse than a duplicate task.
    assert route_from(None, 3).to is Destination.NEW


def test_the_routing_question_is_one_the_decisions_api_accepts() -> None:
    from app.modules.calls.services.decision_coordinator import MAX_WORKING_TARGETS

    # Named in any script: "é" costs six bytes as the schema is measured.
    tasks = [
        _task(f"task {index} " + "é" * 200) for index in range(MAX_WORKING_TARGETS)
    ]
    schema = normalize_schema(route_schema(tasks))
    assert {question.key for question in schema.questions} == {"action", "target"}


async def test_a_new_request_opens_a_task_and_gives_it_the_call_around_it() -> None:
    decide = Decide(_result(action=Answer("new", 0.9), target=Answer("none", 0.9)))
    workers = Workers()
    coordinator = _coordinator(decide, workers)
    handled = await coordinator.take(_turn("find flights to Goa for twelve"))
    assert handled is Handled.PASSED_ON
    [(opened, label)] = workers.opened
    assert label == "find flights to Goa for twelve"
    [(given, brief)] = workers.given
    assert given == opened
    assert brief.startswith("[caller] find flights to Goa for twelve")
    assert "Caller: plan the Goa offsite" in brief
    evidence = decide.asked[0].evidence
    assert isinstance(evidence, dict) and evidence["focused_task"] == "none"


async def test_a_follow_up_goes_to_the_task_it_is_about_which_is_then_in_focus() -> (
    None
):
    flights, venues = _task("Find flights"), _task("Shortlist venues")
    decide = Decide(
        _result(action=Answer("existing", 0.9), target=Answer("t1", 0.9)),
        _result(action=Answer("existing", 0.9), target=Answer("t1", 0.9)),
    )
    workers = Workers()
    coordinator = _coordinator(decide, workers)
    assert await coordinator.take(
        _turn("only ones near the beach", flights, venues)
    ) is (Handled.PASSED_ON)
    assert workers.opened == []
    assert workers.given[0][0] == venues.conversation_id
    await coordinator.take(_turn("and with a pool", flights, venues))
    evidence = decide.asked[1].evidence
    assert isinstance(evidence, dict) and evidence["focused_task"] == "t1"


async def test_chit_chat_and_an_unclear_request_reach_no_task() -> None:
    decide = Decide(
        _result(action=Answer("voice", 0.95)),
        _result(action=Answer("clarify", 0.9), target=Answer("none", 0.9)),
    )
    workers = Workers()
    coordinator = _coordinator(decide, workers)
    tasks = (_task("Find flights"), _task("Shortlist venues"))
    assert await coordinator.take(_turn("haha okay", *tasks)) is Handled.VOICE
    assert await coordinator.take(_turn("cancel it", *tasks)) is Handled.CLARIFY
    assert workers.given == []


async def test_a_routing_decision_that_cannot_be_had_still_reaches_the_team() -> None:
    decide = Decide(DecisionUnavailableError("timeout"))
    workers = Workers()
    handled = await _coordinator(decide, workers).take(_turn("what's the weather"))
    assert handled is Handled.PASSED_ON
    assert len(workers.opened) == 1


async def test_a_failed_task_is_said_at_once_without_asking_anybody() -> None:
    decide, workers = Decide(), Workers()
    update = TaskUpdate(uuid4(), TaskState.FAILED, report="the site is down")
    [say] = await _coordinator(decide, workers).reported(
        update, label="Book the hall", status="", recent=[]
    )
    assert say.urgency == "now" and "the site is down" in say.text
    assert decide.asked == []


@pytest.mark.parametrize(
    ("verdict", "urgency"),
    [
        (Answer("speak", 0.9), "when_idle"),
        (Answer("context", 0.9), "context"),
        # Unsure: known, never dropped, never cutting in.
        (Answer("ignore", 0.4), "context"),
        (Answer("speak", 0.4), "context"),
    ],
)
async def test_a_report_is_said_known_or_dropped_as_decided(
    verdict: Answer, urgency: str
) -> None:
    decide, workers = Decide(_result(delivery=verdict)), Workers()
    update = TaskUpdate(uuid4(), TaskState.DONE, report="Indigo at 6:10, 4.2k each.")
    [say] = await _coordinator(decide, workers).reported(
        update, label="Find flights", status="", recent=["Caller: any flights?"]
    )
    assert say.urgency == urgency
    assert say.text == 'Your team finished "Find flights": Indigo at 6:10, 4.2k each.'


async def test_a_report_with_nothing_new_is_dropped_and_one_undecided_is_said() -> None:
    update = TaskUpdate(uuid4(), TaskState.DONE, report="Same as before.")
    dropped = _coordinator(Decide(_result(delivery=Answer("ignore", 0.9))), Workers())
    assert await dropped.reported(update, label="x", status="", recent=[]) == ()
    failing = _coordinator(Decide(DecisionUnavailableError("timeout")), Workers())
    [say] = await failing.reported(update, label="x", status="", recent=[])
    assert say.urgency == "when_idle"


async def test_a_task_is_given_everything_said_since_the_team_last_heard() -> None:
    decide = Decide(_result(action=Answer("new", 0.9)))
    workers = Workers()
    unsent = [f"Caller: line {index}" for index in range(12)]
    turn = Turn(
        text="so book it", recent=unsent[-10:], unsent=unsent, status="", tasks=()
    )
    await _coordinator(decide, workers).take(turn)
    [(_, brief)] = workers.given
    # Twelve unsent lines, though only ten are recent.
    assert "Caller: line 0" in brief and "Caller: line 11" in brief


async def test_a_broken_item_goes_to_the_task_that_drew_it() -> None:
    workers = Workers()
    coordinator = _coordinator(Decide(), workers)
    drew = uuid4()
    await coordinator.repair("[canvas] fix it", owner=drew)
    assert workers.given == [(drew, "[canvas] fix it")]
    # Not knowing who drew it, and with no task in focus, nobody is told.
    await coordinator.repair("[canvas] fix it", owner=None)
    assert len(workers.given) == 1


async def test_an_old_task_still_working_can_still_be_routed_to() -> None:
    from app.modules.calls.services.decision_coordinator import MAX_TARGETS

    old = _task("Long research", TaskState.WORKING)
    newer = [_task(f"lookup {index}", TaskState.DONE) for index in range(MAX_TARGETS)]
    decide = Decide(_result(action=Answer("existing", 0.9), target=Answer("t0", 0.9)))
    workers = Workers()
    await _coordinator(decide, workers).take(
        _turn("how's the research going", old, *newer)
    )
    # Offered first and routed to, not replaced by a duplicate.
    assert workers.opened == []
    assert workers.given[0][0] == old.conversation_id
    evidence = decide.asked[0].evidence
    assert isinstance(evidence, dict) and len(evidence["tasks"]) == MAX_TARGETS


async def test_every_working_task_can_be_routed_to_however_many_there_are() -> None:
    from app.modules.calls.services.decision_coordinator import MAX_TARGETS

    working = [_task(f"research {index}") for index in range(MAX_TARGETS + 1)]
    done = [_task("old lookup", TaskState.DONE)]
    decide = Decide(_result(action=Answer("existing", 0.9), target=Answer("t0", 0.9)))
    workers = Workers()
    await _coordinator(decide, workers).take(
        _turn("and the first one?", *done, *working)
    )
    evidence = decide.asked[0].evidence
    assert isinstance(evidence, dict)
    # All 25 working, the oldest first; no room left for the finished one.
    assert [task["task"] for task in evidence["tasks"]] == [t.label for t in working]
    assert workers.given[0][0] == working[0].conversation_id


async def test_a_call_running_as_many_tasks_as_routing_can_name_opens_no_more() -> None:
    from app.modules.calls.services.decision_coordinator import (
        MAX_WORKING_TARGETS,
        TooManyTasks,
    )

    # Past the cap, the oldest would be out of reach: a request for it would
    # open a duplicate. So no new task opens; the voice is told why.
    for count in (MAX_WORKING_TARGETS, MAX_WORKING_TARGETS + 1):
        working = [_task(f"research {index}") for index in range(count)]
        decide = Decide(_result(action=Answer("new", 0.9)))
        workers = Workers()
        with pytest.raises(TooManyTasks):
            await _coordinator(decide, workers).take(_turn("one more", *working))
        assert workers.opened == [] and workers.given == []
    # Routing to one already going still works at the cap.
    working = [_task(f"research {index}") for index in range(MAX_WORKING_TARGETS)]
    decide = Decide(_result(action=Answer("existing", 0.9), target=Answer("t0", 0.9)))
    workers = Workers()
    await _coordinator(decide, workers).take(_turn("the first one", *working))
    assert workers.given[0][0] == working[0].conversation_id


async def test_tasks_just_opened_count_before_the_board_hears_of_them() -> None:
    from app.modules.calls.services.decision_coordinator import (
        MAX_WORKING_TARGETS,
        TooManyTasks,
    )

    # The board shows one short of the cap, and lags: it hears of the task
    # opened for the first turn only later.
    stale = [_task(f"research {index}") for index in range(MAX_WORKING_TARGETS - 1)]
    decide = Decide(
        _result(action=Answer("new", 0.9)), _result(action=Answer("new", 0.9))
    )
    workers = Workers()
    coordinator = _coordinator(decide, workers)
    assert await coordinator.take(_turn("one more", *stale)) is Handled.PASSED_ON
    with pytest.raises(TooManyTasks):
        await coordinator.take(_turn("and another", *stale))
    assert len(workers.opened) == 1
