"""A function run asked for later, once: ``run_at`` on an execute.

Through the API, against real Postgres and the shipping work runtime: the run
is written PENDING with a ``function.run`` item due at ``run_at``; nothing
starts it before then; its start window counts from ``run_at``; it then runs
like any queued run. Only the sandbox is replaced (``function_work_support``).
Refused before anything is written: too soon, too far, or a pod already
holding its cap of delayed runs. Cancelled before its time, it never runs.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text

from app.core.infrastructure.work import RetryPolicy, WorkClass, WorkRegistry
from app.core.infrastructure.work.testing import run_until_idle
from app.core.ports.plan_limits import DelayedRunLimits
from app.modules.function.config import function_settings
from app.modules.function.events.run_deadline import register_function_deadline
from app.modules.function.events.run_work import register_function_run_work
from app.modules.function.infrastructure.models import FunctionRunModel
from app.modules.function.tests.e2e.function_work_support import (
    FakeRuntime,
    callback_settler,
    fake_runtime,
    loopback_dispatcher_factory,
    seed_function,
)
from app.modules.test_support.e2e.waiters import eventually
from app.modules.test_support.plan_limits import SetPlan, plan

pytestmark = [pytest.mark.e2e, pytest.mark.drives_work]

__all__ = ["plan"]


@dataclass
class Harness:
    runtime: FakeRuntime
    registry: WorkRegistry
    sessions: object
    client: AsyncClient
    pod_id: UUID
    user_id: UUID

    async def function(self) -> str:
        async with self.sessions() as session:  # type: ignore[operator]
            function = await seed_function(
                session, pod_id=self.pod_id, user_id=self.user_id, mode="complete"
            )
            await session.commit()
            return function.name

    async def start(self, name: str, run_at: datetime | None, **extra: object):
        body: dict[str, object] = {"input_data": {}, **extra}
        if run_at is not None:
            body["run_at"] = run_at.isoformat()
        return await self.client.post(
            f"/pods/{self.pod_id}/functions/{name}/runs", json=body
        )

    async def drain(self) -> int:
        return await run_until_idle(
            self.sessions,  # type: ignore[arg-type]
            registry=self.registry,
            classes=[WorkClass.AUTOMATION, WorkClass.EVENTS],
        )

    async def row(self, run_id: str) -> FunctionRunModel:
        async with self.sessions() as session:  # type: ignore[operator]
            row = await session.scalar(
                select(FunctionRunModel).where(FunctionRunModel.id == UUID(run_id))
            )
            assert row is not None
            return row


@pytest.fixture
async def harness(
    db_manager, test_pod, fixed_test_user, authenticated_client, monkeypatch
) -> AsyncIterator[Harness]:
    # A second ahead is enough here; the API runs in this process, so patching
    # the settings object is what it reads.
    monkeypatch.setattr(function_settings, "function_delayed_run_min_lead_seconds", 1)
    async with fake_runtime() as runtime:
        runtime.on_accepted = callback_settler(db_manager.session_factory)
        registry = WorkRegistry()
        register_function_run_work(
            registry,
            dispatcher_factory=loopback_dispatcher_factory(runtime.url),
            retry=RetryPolicy(max_attempts=3, unavailable_budget=timedelta(hours=1)),
        )
        register_function_deadline(registry)
        yield Harness(
            runtime,
            registry,
            db_manager.session_factory,
            authenticated_client,
            UUID(test_pod["id"]),
            UUID(fixed_test_user["id"]),
        )


async def test_a_delayed_run_waits_for_its_time_then_runs(harness: Harness) -> None:
    name = await harness.function()
    run_at = datetime.now(timezone.utc) + timedelta(seconds=2)

    # `wait: true` is overruled: a run for later never holds the request.
    started = await harness.start(name, run_at, wait=True)

    assert started.status_code == 202, started.text
    run = started.json()
    assert run["status"] == "PENDING"
    assert datetime.fromisoformat(run["scheduled_for"]) == run_at
    row = await harness.row(run["id"])
    # The start window counts from run_at, not from the request.
    window = timedelta(seconds=function_settings.function_queued_start_deadline_seconds)
    assert row.deadline_at == row.scheduled_for + window

    await harness.drain()
    assert (await harness.row(run["id"])).status == "PENDING"
    assert harness.runtime.invocations[run["id"]] == 0

    async def drained_status() -> str:
        await harness.drain()
        return str((await harness.row(run["id"])).status)

    await eventually(
        label="the delayed run ran once its time came",
        probe=drained_status,
        done=lambda status: status == "COMPLETED",
        timeout_seconds=20,
    )
    finished = await harness.row(run["id"])
    assert finished.started_at is not None and finished.started_at >= run_at
    assert harness.runtime.invocations[run["id"]] == 1


async def test_a_delayed_run_cancelled_before_its_time_never_runs(
    harness: Harness,
) -> None:
    name = await harness.function()
    started = await harness.start(
        name, datetime.now(timezone.utc) + timedelta(seconds=2)
    )
    assert started.status_code == 202, started.text
    run_id = started.json()["id"]

    cancelled = await harness.client.post(
        f"/pods/{harness.pod_id}/functions/{name}/runs/{run_id}/cancel"
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "CANCELLED"

    await eventually(
        label="the start item came due and found nothing to start",
        probe=_queued_starts(harness, run_id),
        done=lambda queued: queued == 0,
        timeout_seconds=20,
    )
    assert (await harness.row(run_id)).status == "CANCELLED"
    assert harness.runtime.invocations[run_id] == 0

    again = await harness.client.post(
        f"/pods/{harness.pod_id}/functions/{name}/runs/{run_id}/cancel"
    )
    assert again.status_code == 409, again.text


def _queued_starts(harness: Harness, run_id: str):
    async def probe() -> int:
        await harness.drain()
        async with harness.sessions() as session:  # type: ignore[operator]
            return int(
                await session.scalar(
                    text(
                        "SELECT count(*) FROM work_items WHERE kind = 'function.run' "
                        "AND payload->>'run_id' = :run"
                    ),
                    {"run": run_id},
                )
                or 0
            )

    return probe


async def test_too_soon_too_far_and_naive_are_refused_before_anything_is_written(
    harness: Harness, monkeypatch
) -> None:
    monkeypatch.setattr(function_settings, "function_delayed_run_min_lead_seconds", 10)
    name = await harness.function()
    now = datetime.now(timezone.utc)

    soon = await harness.start(name, now + timedelta(seconds=3))
    far = await harness.start(name, now + timedelta(days=7, minutes=1))
    naive = await harness.client.post(
        f"/pods/{harness.pod_id}/functions/{name}/runs",
        json={"run_at": (now + timedelta(hours=1)).replace(tzinfo=None).isoformat()},
    )

    assert (soon.status_code, soon.json()["code"]) == (422, "RUN_AT_TOO_SOON")
    assert (far.status_code, far.json()["code"]) == (422, "RUN_AT_TOO_FAR")
    assert naive.status_code == 422, naive.text
    listed = await harness.client.get(f"/pods/{harness.pod_id}/functions/{name}/runs")
    assert listed.json()["items"] == []


async def test_a_pod_holds_only_its_cap_of_delayed_runs(
    harness: Harness, plan: SetPlan
) -> None:
    """The plan sets the cap (and the horizon); the count is the pod's."""
    plan.delayed_runs = DelayedRunLimits(max_horizon_seconds=3600, max_pending=2)
    name = await harness.function()
    later = datetime.now(timezone.utc) + timedelta(minutes=30)

    answers = [await harness.start(name, later) for _ in range(3)]
    beyond = await harness.start(name, later + timedelta(hours=1))

    assert [a.status_code for a in answers] == [202, 202, 422], [
        a.text for a in answers
    ]
    assert answers[2].json()["code"] == "TOO_MANY_DELAYED_RUNS"
    assert (beyond.status_code, beyond.json()["code"]) == (422, "RUN_AT_TOO_FAR")

    # A cancelled one gives its place back; a run started now never took one.
    first = answers[0].json()["id"]
    cancelled = await harness.client.post(
        f"/pods/{harness.pod_id}/functions/{name}/runs/{first}/cancel"
    )
    assert cancelled.status_code == 200, cancelled.text
    assert (await harness.start(name, later)).status_code == 202
    assert (await harness.start(name, None, wait=False)).status_code == 202
