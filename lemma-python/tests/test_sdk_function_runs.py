"""Running a function: raising on a failed run, starting without waiting, waiting.

Also what a run is told about its deadline, and that ``ctx.pod.machines`` is
``ctx.machines``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

import pytest

from lemma_sdk import FunctionContext, FunctionRunFailed, LemmaTimeoutError, Pod
from lemma_sdk.errors import LemmaAPIError
from lemma_sdk.openapi_client.models.function_run_response import (
    FunctionRunResponse,
)
from lemma_sdk.resources import functions as functions_mod
from lemma_sdk.runtime import FunctionInvocationBinding, function_invocation_scope

POD = UUID("22222222-2222-4222-8222-222222222222")
RUN = "44444444-4444-4444-8444-444444444444"


def _run(status: str, **extra: Any) -> FunctionRunResponse:
    return FunctionRunResponse.from_dict(
        {
            "completed_at": None,
            "created_at": "2026-01-01T00:00:00Z",
            "function_id": "33333333-3333-4333-8333-333333333333",
            "id": RUN,
            "started_at": None,
            "status": status,
            **extra,
        }
    )


class _Transport:
    """Answers the run endpoint with ``started`` and each read with the next
    of ``reads``."""

    def __init__(self, started: FunctionRunResponse, reads=()) -> None:
        self.started = started
        self.reads = list(reads)
        self.bodies: list[Any] = []
        self.generated = object()

    def call(self, endpoint, *path_args, body=None, body_model=None, **kwargs):
        name = endpoint.__name__
        if name.endswith(".function_run"):
            # The body as sent to the generated model, which carries `wait`
            # once the client is regenerated from the spec that declares it.
            self.bodies.append(dict(body))
            return self.started
        if name.endswith(".function_run_get"):
            return self.reads.pop(0)
        raise AssertionError(name)


def _pod(transport: _Transport) -> Pod:
    pod = Pod(str(POD), token="token", base_url="https://api.example.test")
    pod._transport = transport  # type: ignore[assignment]
    return pod


def test_a_failed_run_raises_with_its_error_and_logs(monkeypatch) -> None:
    monkeypatch.setattr(functions_mod.time, "sleep", lambda _s: None)
    failed = _run("FAILED", error="ValueError: bad input", logs="step 1\n")
    pod = _pod(_Transport(_run("PENDING"), reads=[_run("RUNNING"), failed]))

    with pytest.raises(FunctionRunFailed) as raised:
        pod.functions.run("triage", {"x": 1})

    assert raised.value.run_id == RUN
    assert raised.value.status == "FAILED"
    assert raised.value.error == "ValueError: bad input"
    assert raised.value.logs == "step 1\n"
    assert raised.value.run is failed


def test_run_queues_and_reads_back_rather_than_holding_one_request(
    monkeypatch,
) -> None:
    """A proxy cuts a request that outlives its limit while the run goes on,
    so ``run`` never asks the server to hold the request for the whole run."""
    slept: list[float] = []
    monkeypatch.setattr(functions_mod.time, "sleep", slept.append)
    transport = _Transport(
        _run("PENDING"),
        reads=[_run("RUNNING"), _run("COMPLETED", output_data={"ok": True})],
    )

    run = _pod(transport).functions.run("triage", {"x": 1})

    assert str(run.id) == RUN
    assert run.status.value == "COMPLETED"
    assert transport.bodies[0]["wait"] is False
    assert len(slept) == 1


def test_a_run_answered_finished_is_returned_without_reading_back() -> None:
    # A server from before `wait: false` runs the function in the request.
    transport = _Transport(_run("COMPLETED", output_data={"ok": True}))

    run = _pod(transport).functions.run("triage", {"x": 1})

    assert str(run.id) == RUN


def test_a_server_that_refuses_wait_is_asked_again_without_it() -> None:
    class _OldServer(_Transport):
        def call(self, endpoint, *path_args, body=None, body_model=None, **kwargs):
            if endpoint.__name__.endswith(".function_run") and "wait" in body:
                self.bodies.append(dict(body))
                raise LemmaAPIError(
                    status_code=422,
                    message="Validation error",
                    details=[{"loc": ["body", "wait"], "type": "extra_forbidden"}],
                )
            return super().call(endpoint, *path_args, body=body, **kwargs)

    transport = _OldServer(_run("COMPLETED"))

    run = _pod(transport).functions.run("triage", {"x": 1})

    assert str(run.id) == RUN
    assert [("wait" in body) for body in transport.bodies] == [True, False]


def test_run_gives_up_waiting_after_its_timeout(monkeypatch) -> None:
    clock = iter([0.0, 0.0, 10.0, 20.0])
    monkeypatch.setattr(functions_mod.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(functions_mod.time, "sleep", lambda _s: None)
    transport = _Transport(_run("PENDING"), reads=[_run("RUNNING")] * 3)

    with pytest.raises(LemmaTimeoutError):
        _pod(transport).functions.run("triage", timeout=5)


def test_start_queues_without_waiting_and_wait_polls_to_the_end(
    monkeypatch,
) -> None:
    slept: list[float] = []
    monkeypatch.setattr(functions_mod.time, "sleep", slept.append)
    transport = _Transport(
        _run("PENDING"),
        reads=[_run("PENDING"), _run("RUNNING"), _run("COMPLETED")],
    )
    functions = _pod(transport).functions

    started = functions.runs.start("triage", {"x": 1})
    finished = functions.runs.wait("triage", str(started.id), timeout=60)

    assert transport.bodies[0]["wait"] is False
    assert finished.status.value == "COMPLETED"
    # Backoff: each gap at least as long as the one before.
    assert slept == sorted(slept) and len(slept) == 2


def test_wait_raises_when_the_run_failed(monkeypatch) -> None:
    monkeypatch.setattr(functions_mod.time, "sleep", lambda _s: None)
    transport = _Transport(_run("PENDING"), reads=[_run("FAILED", error="boom")])

    with pytest.raises(FunctionRunFailed, match="boom"):
        _pod(transport).functions.runs.wait("triage", RUN)


def test_wait_gives_up_after_its_timeout(monkeypatch) -> None:
    clock = iter([0.0, 0.0, 10.0, 20.0])
    monkeypatch.setattr(functions_mod.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(functions_mod.time, "sleep", lambda _s: None)
    transport = _Transport(_run("PENDING"), reads=[_run("RUNNING")] * 3)

    with pytest.raises(LemmaTimeoutError):
        _pod(transport).functions.runs.wait("triage", RUN, timeout=5)


def test_runs_is_still_callable_to_list() -> None:
    assert callable(_pod(_Transport(_run("PENDING"))).functions.runs)


# -- what a run knows about its deadline ---------------------------------------


def test_ctx_reports_its_deadline_and_the_time_left() -> None:
    deadline = datetime.now(timezone.utc) + timedelta(seconds=30)
    ctx = FunctionContext(pod_id=POD, function_id="fn", deadline=deadline)

    assert ctx.deadline == deadline
    remaining = ctx.remaining_seconds()
    assert remaining is not None and 25 < remaining <= 30


def test_ctx_reads_the_deadline_from_the_environment(monkeypatch) -> None:
    deadline = datetime.now(timezone.utc) + timedelta(seconds=30)
    monkeypatch.setenv("LEMMA_FUNCTION_DEADLINE", deadline.isoformat())
    assert FunctionContext(pod_id=POD, function_id="fn").deadline == deadline

    monkeypatch.setenv("LEMMA_FUNCTION_DEADLINE", str(deadline.timestamp()))
    from_epoch = FunctionContext(pod_id=POD, function_id="fn").deadline
    assert from_epoch is not None
    assert abs((from_epoch - deadline).total_seconds()) < 0.001


def test_ctx_without_a_deadline_has_no_time_limit(monkeypatch) -> None:
    monkeypatch.delenv("LEMMA_FUNCTION_DEADLINE", raising=False)
    ctx = FunctionContext(pod_id=POD, function_id="fn")

    assert ctx.deadline is None
    assert ctx.remaining_seconds() is None


def test_a_passed_deadline_leaves_no_time() -> None:
    ctx = FunctionContext(
        pod_id=POD,
        function_id="fn",
        deadline=datetime.now(timezone.utc) - timedelta(seconds=5),
    )
    assert ctx.remaining_seconds() == 0.0


# -- ctx.pod.machines ------------------------------------------------------------


def test_ctx_pod_machines_is_ctx_machines() -> None:
    binding = FunctionInvocationBinding(
        base_url="https://api.test", token="run-token", pod_id=POD
    )
    ctx = FunctionContext(pod_id=POD, function_id="fn")

    with function_invocation_scope(binding):
        assert ctx.pod.machines is ctx.machines
        assert ctx.machines._ref("pod:builder") == f"pod:{POD}:builder"


# -- a run for later -----------------------------------------------------------


def test_start_at_sends_run_at_as_an_instant_with_its_offset() -> None:
    transport = _Transport(_run("PENDING"))
    functions = _pod(transport).functions
    when = datetime(2026, 12, 4, 9, 0, tzinfo=timezone(timedelta(hours=1)))

    functions.runs.start("digest", {"x": 1}, at=when)
    functions.runs.start("digest", at=timedelta(minutes=5))

    assert transport.bodies[0]["run_at"] == "2026-12-04T09:00:00+01:00"
    assert transport.bodies[0]["wait"] is False
    sent = datetime.fromisoformat(transport.bodies[1]["run_at"])
    assert (
        timedelta(minutes=4) < sent - datetime.now(timezone.utc) <= timedelta(minutes=5)
    )


def test_start_at_a_naive_time_is_refused_before_any_request() -> None:
    transport = _Transport(_run("PENDING"))

    with pytest.raises(ValueError, match="timezone"):
        _pod(transport).functions.runs.start("digest", at=datetime(2026, 12, 4, 9))  # noqa: DTZ001  the point
    assert transport.bodies == []


def test_cancel_posts_to_the_runs_cancel_route() -> None:
    calls: list[tuple[str, tuple[Any, ...]]] = []

    class _Cancel(_Transport):
        def call(self, endpoint, *path_args, **kwargs):
            calls.append((endpoint.__name__, path_args))
            return _run("CANCELLED")

    run = _pod(_Cancel(_run("PENDING"))).functions.runs.cancel("digest", RUN)

    assert run.status.value == "CANCELLED"
    [(name, path_args)] = calls
    assert name.endswith(".function_run_cancel")
    assert path_args == (POD, "digest", UUID(RUN))
