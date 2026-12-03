"""A function run asked to start later, once: ``run_at`` on an execute.

The run is written now, PENDING, with the ``function.run`` item that starts it
due at ``run_at`` (``run_repository._schedule``), so nothing new has to wake
up for it: the work runtime already holds items until they are due. Its start
window counts from ``run_at``, not from the request, or a run asked for an
hour out would fail as never started before its time came. Cancelling it
before then (``function_run_controller``) leaves the item to find a run that
is no longer PENDING, which it leaves alone.

Three bounds, each refused with its own code before anything is written:

* nearer than ``function_delayed_run_min_lead_seconds`` -- a run to start now,
  which the caller should ask for as one (``RUN_AT_TOO_SOON``);
* further than the horizon -- a schedule's job (``RUN_AT_TOO_FAR``);
* a pod with its cap of delayed runs already waiting
  (``TOO_MANY_DELAYED_RUNS``), counted under a lock on the pod in the
  transaction that writes the new run (``hold_delayed_slot``).

The horizon and the cap are the deployment's settings unless the pod's plan
says otherwise (``PlanLimits.delayed_function_run_limits``).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.ports.plan_limits import DelayedRunLimits
from app.modules.function.config import function_settings
from app.modules.function.domain.errors import FunctionDomainError


@dataclass(frozen=True, slots=True)
class DelayedStart:
    """A checked ``run_at``, and how many delayed runs its pod may hold."""

    run_at: datetime
    max_pending: int


def start_deadline(delayed: DelayedStart | None, *, window_seconds: int) -> datetime:
    """When a new run fails as never started: its start window after now, or
    after its ``run_at``."""
    starts = delayed.run_at if delayed is not None else datetime.now(timezone.utc)
    return starts + timedelta(seconds=window_seconds)


def _refused(code: str, message: str, **details: object) -> FunctionDomainError:
    return FunctionDomainError(message, code=code, status_code=422, details=details)


def _span(seconds: int) -> str:
    for unit, size in (("day", 86_400), ("hour", 3_600), ("minute", 60)):
        if seconds % size == 0:
            count = seconds // size
            return f"{count} {unit}{'' if count == 1 else 's'}"
    return f"{seconds} second{'' if seconds == 1 else 's'}"


def checked_run_at(
    run_at: datetime, *, now: datetime, horizon_seconds: int
) -> datetime:
    """``run_at`` in UTC, or the refusal that says which bound it missed."""
    lead = function_settings.function_delayed_run_min_lead_seconds
    when = run_at.astimezone(timezone.utc)
    if when < now + timedelta(seconds=lead):
        raise _refused(
            "RUN_AT_TOO_SOON",
            f"run_at must be at least {_span(lead)} from now; to run it now, "
            "leave run_at out.",
            min_lead_seconds=lead,
        )
    if when > now + timedelta(seconds=horizon_seconds):
        raise _refused(
            "RUN_AT_TOO_FAR",
            f"run_at may be at most {_span(horizon_seconds)} from now; "
            "for later or repeated runs, use a schedule.",
            max_horizon_seconds=horizon_seconds,
        )
    return when


async def _plan_limits(uow: SqlAlchemyUnitOfWork, pod_id: UUID) -> DelayedRunLimits:
    from app.core.plan_limits import build_plan_limits

    # A provider written before this question existed has no method for it,
    # and is read as having no opinion.
    ask = getattr(build_plan_limits(uow), "delayed_function_run_limits", None)
    if ask is None:
        return DelayedRunLimits()
    from app.modules.pod.contracts.members import pod_organization_id

    organization_id = await pod_organization_id(uow, pod_id)
    if organization_id is None:
        return DelayedRunLimits()
    return await ask(organization_id=organization_id) or DelayedRunLimits()


async def delayed_start(
    uow: SqlAlchemyUnitOfWork,
    pod_id: UUID,
    run_at: datetime,
    *,
    now: datetime | None = None,
) -> DelayedStart:
    """Check ``run_at`` against the pod's bounds before a run is written."""
    limits = await _plan_limits(uow, pod_id)
    horizon = (
        limits.max_horizon_seconds
        or function_settings.function_delayed_run_max_horizon_seconds
    )
    return DelayedStart(
        run_at=checked_run_at(
            run_at, now=now or datetime.now(timezone.utc), horizon_seconds=horizon
        ),
        max_pending=limits.max_pending
        or function_settings.function_delayed_runs_max_pending_per_pod,
    )


__all__ = ["DelayedStart", "checked_run_at", "delayed_start", "start_deadline"]
