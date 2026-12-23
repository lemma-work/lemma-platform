from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from uuid import uuid4

from lemma_sdk.resources.schedules import PodSchedules

POD = uuid4()


class RecordingTransport:
    """Answers every call with a listing, and remembers how it was asked."""

    def __init__(self, items: list[Any]) -> None:
        self.items = items
        self.calls: list[dict[str, Any]] = []
        self.paths: list[tuple[Any, ...]] = []

    def call(self, endpoint: Any, *path_args: Any, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        self.paths.append(path_args)
        return SimpleNamespace(items=self.items)


def test_a_name_goes_straight_to_the_server_as_an_id_does() -> None:
    # The route takes either, so naming a schedule costs no listing first.
    transport = RecordingTransport([])
    schedules = PodSchedules(transport, pod_id=POD)

    for schedule in ("nightly", str(uuid4())):
        for call in (schedules.get, schedules.delete, schedules.run_now):
            transport.paths.clear()
            call(schedule)
            assert transport.paths == [(POD, schedule)]


def test_runs_can_ask_for_one_status_or_leave_out_the_skips() -> None:
    from lemma_sdk.openapi_client.models.schedule_run_status import ScheduleRunStatus

    transport = RecordingTransport([])
    schedule_id = uuid4()
    schedules = PodSchedules(transport, pod_id=POD)

    schedules.runs(str(schedule_id), status="dead_lettered")
    schedules.runs(str(schedule_id), skipped=False)

    assert transport.calls[0]["status"] == ScheduleRunStatus.DEAD_LETTERED
    assert transport.calls[1]["skipped"] is False


def test_skips_pages_with_the_token_the_server_returned() -> None:
    transport = RecordingTransport([])
    schedule_id = uuid4()
    schedules = PodSchedules(transport, pod_id=POD)

    schedules.skips(str(schedule_id))
    schedules.skips(str(schedule_id), limit=10, page_token="next")

    assert transport.calls[0]["limit"] == 50
    assert transport.calls[1]["limit"] == 10
    assert transport.calls[1]["page_token"] == "next"
