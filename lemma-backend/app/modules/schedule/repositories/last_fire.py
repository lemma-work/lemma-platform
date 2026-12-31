"""A schedule's last fire, read from its newest run instead of stamped on the row.

Stamping ``last_fired_at`` & co. on ``schedules`` was an UPDATE of a shared
row on every event a trigger saw, matched or not. The ledger already has the
answer: the newest ``schedule_runs`` row, one index probe per schedule shown --
or the newest ``trigger_skips`` row when that is later: a change the trigger let
pass (its condition did not hold, a bulk write it skips) starts no run, and
"skipped" must still read differently from "never arrived". Both ledgers keep why
nothing started, and ``last_skipped_because`` carries it: a full schedule or a closed
account is not an event the filter turned down.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Row, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.schedule.domain.schedule import (
    SKIPPED_BY_FILTER,
    ScheduleEntity,
    ScheduleFireStatus,
    ScheduleRunStatus,
)

_LATEST = text(
    """
    SELECT s.id AS schedule_id, r.created_at, r.target_run_id, r.status,
           r.target_outcome, r.error_type, r.skipped_because, r.judged
      FROM unnest(CAST(:ids AS uuid[])) AS s(id)
      CROSS JOIN LATERAL (
            SELECT created_at, target_run_id, status, target_outcome, error_type,
                   metadata ->> 'skipped_because' AS skipped_because,
                   llm_output <> CAST('{}' AS jsonb) AS judged
              FROM schedule_runs
             WHERE schedule_id = s.id
             ORDER BY created_at DESC, id DESC
             LIMIT 1
      ) r
    """
)

_LATEST_SKIP = text(
    """
    SELECT s.id AS schedule_id, k.at, k.reason
      FROM unnest(CAST(:ids AS uuid[])) AS s(id)
      CROSS JOIN LATERAL (
            SELECT at, reason FROM trigger_skips
             WHERE schedule_id = s.id
             ORDER BY at DESC
             LIMIT 1
      ) k
    """
)

_ERRORS = frozenset(
    {
        ScheduleRunStatus.FAILED.value,
        ScheduleRunStatus.DEAD_LETTERED.value,
        ScheduleRunStatus.TARGET_FAILED.value,
    }
)
_SKIPS = frozenset(
    {ScheduleRunStatus.FILTERED.value, ScheduleRunStatus.FILTERING.value}
)


def fire_status_of(status: str) -> ScheduleFireStatus:
    if status in _SKIPS:
        return ScheduleFireStatus.FILTERED
    if status in _ERRORS:
        return ScheduleFireStatus.ERROR
    return ScheduleFireStatus.TRIGGERED


def _skipped_because(row: Row[tuple[object, ...]]) -> str | None:
    """Why this run started nothing; ``None`` for one that started, one its
    filter is still judging, and one skipped before reasons were kept."""
    if row.status != ScheduleRunStatus.FILTERED.value:
        return None
    if row.skipped_because:
        return str(row.skipped_because)
    return SKIPPED_BY_FILTER if row.judged else None


async def with_last_fire(
    session: AsyncSession, entities: Sequence[ScheduleEntity]
) -> None:
    """Fill each entity's ``last_*`` fields from its newest run, in place."""
    if not entities:
        return
    ids: list[UUID] = [entity.id for entity in entities]
    rows = (await session.execute(_LATEST, {"ids": ids})).all()
    latest = {row.schedule_id: row for row in rows}
    skips = await session.execute(_LATEST_SKIP, {"ids": ids})
    skipped = {row.schedule_id: row for row in skips.all()}
    for entity in entities:
        row = latest.get(entity.id)
        skip = skipped.get(entity.id)
        # A page that skips one change and fires another writes both in one
        # transaction; the skip's ``at`` is that transaction's start, so the
        # run, created inside it, wins the tie.
        if skip is not None and (row is None or skip.at > row.created_at):
            entity.last_fired_at = skip.at
            entity.last_run_id = None
            entity.last_fire_status = ScheduleFireStatus.FILTERED
            entity.last_skipped_because = skip.reason
            entity.last_error = None
            continue
        if row is None:
            continue
        status = row.target_outcome or row.status
        entity.last_fired_at = row.created_at
        entity.last_run_id = row.target_run_id
        entity.last_fire_status = fire_status_of(status)
        entity.last_skipped_because = _skipped_because(row)
        entity.last_error = row.error_type if status in _ERRORS else None
