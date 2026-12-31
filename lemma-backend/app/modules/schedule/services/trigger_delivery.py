"""One page of record changes, delivered to one DATASTORE trigger.

The shared half of DATASTORE delivery: whatever reads a pod's changes (the
change log's ``changes.deliver``) hands each trigger a page of changes already
narrowed to its table and past its cursor, and this decides, in the caller's
main-database transaction, what the trigger does with each:

* not one of the trigger's operations → nothing (its subscription never asked
  for it);
* for a ``rows: OWNER_READABLE`` trigger, another person's own row → nothing,
  not even a skip count (``owner_can_see``);
* a row the ``when`` condition does not hold for, or an outside row the trigger
  does not take → one aggregated ``trigger_skips`` row per page and reason, so
  "why didn't it run" has an answer;
* a ``bulk`` or ``import`` write → the trigger's write mode for it
  (``bulk_writes`` / ``import_writes``, else the pod's
  ``triggers.bulk_writes_default`` for bulk, else ``skip``):
    - ``skip`` → one aggregated ``trigger_skips`` row per page and reason;
    - ``each`` → fired like a normal write;
    - ``batch`` → one planned batch per page, fired once with the changes as a
      list (``batch:<schedule>:<first>``);
* a normal write → one fire per change (``chg:<xid>:<seq>``).

Fires stop at the daily ceiling: the trigger pauses and the rest of the page's
matches are recorded as ``fire_cap`` skips. Every write is keyed (run source,
skip page, planned batch), so redelivering a page after a crash changes
nothing.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import JsonValue

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.infrastructure.work import WorkWriter
from app.core.domain.record_conditions import evaluate_match_conditions
from app.modules.schedule.domain.schedule import (
    DatastoreScheduleConfig,
    ScheduleEntity,
    TriggerWriteMode,
)
from app.modules.schedule.domain.value_objects import DatastoreOperation
from app.modules.schedule.repositories.trigger_records import TriggerRecords
from app.modules.schedule.services.fire_cap import (
    FIRE_CAP,
    fires_left_today,
    pause_at_fire_cap,
)
from app.modules.schedule.services.trigger_fire import (
    FireOutcome,
    TriggerEvent,
    fire_trigger,
    run_person,
)

BULK_WRITE = "bulk_write"
IMPORT_WRITE = "import_write"
CONDITION_NOT_MET = "condition_not_met"
OUTSIDE_ROW = "outside_row"
#: The trigger fell further behind its table than the change log keeps a
#: subscriber waiting, and was moved past what it had not read.
LAG_EXCEEDED = "lag_exceeded"


class WriteIntent(StrEnum):
    NORMAL = "normal"
    BULK = "bulk"
    IMPORT = "import"


@dataclass(frozen=True, slots=True, order=True)
class ChangePosition:
    """Where a change sits in its pod's log: ``(xid, seq)``, totally ordered."""

    xid: int
    seq: int

    def __str__(self) -> str:
        return f"{self.xid}:{self.seq}"


@dataclass(frozen=True, slots=True)
class TriggerChange:
    position: ChangePosition
    operation: DatastoreOperation
    record_id: str
    intent: WriteIntent = WriteIntent.NORMAL
    #: The row after the write (before it, for a delete).
    row: Mapping[str, JsonValue] = field(default_factory=dict)
    changed: Sequence[str] | None = None
    previous: Mapping[str, JsonValue] | None = None
    #: The person who owns the changed row (on an RLS table), if anyone does.
    owner_user_id: UUID | None = None
    #: Whose row it is on a table where each person has their own, whoever
    #: wrote it -- a row written from outside the pod is stamped with the
    #: member who opened the table. ``None`` on a shared table. Decides who
    #: may see the change, never whose authority a run uses.
    row_user_id: UUID | None = None
    occurred_at: datetime | None = None
    from_outside: bool = False
    metadata: Mapping[str, JsonValue] = field(default_factory=dict)

    @property
    def source_event_id(self) -> str:
        return f"chg:{self.position}"


@dataclass(slots=True)
class PageResult:
    fired: int = 0
    filtering: int = 0
    batches: int = 0
    skipped: dict[str, int] = field(default_factory=dict)
    paused: bool = False


def write_mode(
    schedule_config: DatastoreScheduleConfig,
    intent: WriteIntent,
    *,
    pod_bulk_default: TriggerWriteMode | None,
) -> TriggerWriteMode:
    """What this trigger does with a change of ``intent``."""
    if intent is WriteIntent.BULK:
        return schedule_config.bulk_writes or pod_bulk_default or TriggerWriteMode.SKIP
    if intent is WriteIntent.IMPORT:
        return schedule_config.import_writes or TriggerWriteMode.SKIP
    return TriggerWriteMode.EACH


#: Which rows of a table with row rules the trigger's owner reads
#: (``trigger_row_view``): given the row's owner and the row.
RowView = Callable[[UUID | None, Mapping[str, JsonValue]], bool]


def without_columns(
    changes: Sequence[TriggerChange], hidden: frozenset[str]
) -> list[TriggerChange]:
    """``changes`` without the ``hidden`` columns, and without any update
    that changed only those."""
    if not hidden:
        return list(changes)
    return [
        redacted(change, hidden)
        for change in changes
        if not change.changed or not hidden.issuperset(change.changed)
    ]


def redacted(change: TriggerChange, hidden: frozenset[str]) -> TriggerChange:
    """``change`` with nothing in it about the ``hidden`` columns."""
    return replace(
        change,
        row={k: v for k, v in change.row.items() if k not in hidden},
        changed=None
        if change.changed is None
        else [name for name in change.changed if name not in hidden],
        previous=None
        if change.previous is None
        else {k: v for k, v in change.previous.items() if k not in hidden},
    )


#: The columns of the changed table a person may not read.
HiddenColumns = Callable[[UUID], Awaitable[frozenset[str]]]


def owner_can_see(
    schedule: ScheduleEntity,
    config: DatastoreScheduleConfig,
    change: TriggerChange,
    row_view: RowView | None = None,
) -> bool:
    """Whether a ``rows: OWNER_READABLE`` trigger may be handed ``change``.

    The live change feed's rule (``LiveSubscription.wants``): a row that is
    somebody's reaches only them, and a shared row reaches every reader of
    the table. A trigger that sees every change is not asked.
    """
    if config.rows != "OWNER_READABLE":
        return True
    if row_view is not None:
        return row_view(change.row_user_id, change.row)
    return change.row_user_id is None or change.row_user_id == schedule.user_id


def skip_reason(
    schedule: ScheduleEntity, config: DatastoreScheduleConfig, change: TriggerChange
) -> str | None:
    """Why the trigger lets a change of one of its operations pass, or ``None``."""
    if change.from_outside and not schedule.include_outside_rows:
        return OUTSIDE_ROW
    if not config.when:
        return None
    held = evaluate_match_conditions(
        config.when,
        operation=change.operation,
        payload=dict(change.row),
        changed=list(change.changed) if change.changed is not None else None,
        previous=dict(change.previous) if change.previous is not None else None,
    )
    return None if held else CONDITION_NOT_MET


@dataclass(slots=True)
class _Sorted:
    skips: dict[str, list[TriggerChange]] = field(default_factory=dict)
    each: list[TriggerChange] = field(default_factory=list)
    batch: list[TriggerChange] = field(default_factory=list)


def _sort(
    schedule: ScheduleEntity,
    config: DatastoreScheduleConfig,
    changes: Sequence[TriggerChange],
    pod_bulk_default: TriggerWriteMode | None,
    row_view: RowView | None = None,
) -> _Sorted:
    """The page's matching changes, by what the trigger does with each."""
    sorted_page = _Sorted()
    for change in sorted(changes, key=lambda c: c.position):
        if config.operations and change.operation not in config.operations:
            continue
        if not owner_can_see(schedule, config, change, row_view):
            # Not even counted as a skip: how often other people's rows
            # change is itself something the owner could not read.
            continue
        if (reason := skip_reason(schedule, config, change)) is not None:
            sorted_page.skips.setdefault(reason, []).append(change)
            continue
        mode = write_mode(config, change.intent, pod_bulk_default=pod_bulk_default)
        if mode is TriggerWriteMode.SKIP:
            reason = BULK_WRITE if change.intent is WriteIntent.BULK else IMPORT_WRITE
            sorted_page.skips.setdefault(reason, []).append(change)
        elif mode is TriggerWriteMode.BATCH:
            sorted_page.batch.append(change)
        else:
            sorted_page.each.append(change)
    return sorted_page


class _Page:
    """Fires one trigger's page against its remaining daily budget."""

    def __init__(
        self,
        uow: SqlAlchemyUnitOfWork,
        schedule: ScheduleEntity,
        writer: WorkWriter,
        budget: int | None,
        hidden_from: HiddenColumns | None = None,
    ) -> None:
        self.uow = uow
        self.schedule = schedule
        self.writer = writer
        self.budget = budget
        self.hidden_from = hidden_from
        self.result = PageResult()
        self.capped: list[TriggerChange] = []

    async def at_ceiling(self, first: TriggerChange) -> bool:
        """Past the ceiling the trigger pauses once; everything after is capped."""
        if self.result.paused:
            return True
        if self.budget is None or self.budget > 0:
            return False
        # Keyed as the page's own fire_cap row is (the change's position), so
        # that row rewrites this one instead of appearing beside it.
        await pause_at_fire_cap(
            self.uow,
            self.schedule,
            source_event_id=str(first.position),
            work=self.writer,
        )
        self.result.paused = True
        return True

    async def _event_for_its_person(self, change: TriggerChange) -> TriggerEvent:
        """The change, without the columns the row's owner may not read when
        the run is theirs. The schedule's owner, who may read them, still
        decides what fires: only what the run is handed is cut down."""
        event = _event(change)
        person = change.owner_user_id
        if self.hidden_from is None or person is None:
            return event
        if run_person(self.schedule, person) != person:
            return event
        hidden = await self.hidden_from(person)
        return _event(redacted(change, hidden)) if hidden else event

    async def fire_each(self, changes: Sequence[TriggerChange]) -> None:
        for change in changes:
            if await self.at_ceiling(change):
                self.capped.append(change)
                continue
            outcome = await fire_trigger(
                self.uow,
                self.schedule,
                await self._event_for_its_person(change),
                work=self.writer,
                cap_checked=True,
            )
            if outcome is FireOutcome.STARTED:
                self.result.fired += 1
                self.budget = None if self.budget is None else self.budget - 1
            elif outcome is FireOutcome.FILTERING:
                self.result.filtering += 1


async def deliver_page(
    uow: SqlAlchemyUnitOfWork,
    schedule: ScheduleEntity,
    changes: Sequence[TriggerChange],
    *,
    pod_bulk_default: TriggerWriteMode | None = None,
    work: WorkWriter | None = None,
    row_view: RowView | None = None,
    hidden_from: HiddenColumns | None = None,
) -> PageResult:
    config = schedule.datastore_config
    if config is None or not schedule.is_active:
        return PageResult()
    records = TriggerRecords(uow.session)
    sorted_page = _sort(schedule, config, changes, pod_bulk_default, row_view)
    page = _Page(
        uow,
        schedule,
        work or WorkWriter.of(uow),
        await fires_left_today(uow, schedule),
        hidden_from,
    )
    for reason, skipped in sorted_page.skips.items():
        await _record(records, schedule.id, reason, skipped, page.result)
    await page.fire_each(sorted_page.each)
    if sorted_page.batch:
        if await page.at_ceiling(sorted_page.batch[0]):
            page.capped.extend(sorted_page.batch)
        else:
            await _fire_batch(
                uow, records, schedule, sorted_page.batch, page.writer, page.result
            )
    if page.capped:
        # The pause recorded the change that hit the ceiling; this rewrites
        # that row with the rest of the page the trigger would have fired.
        await _record(records, schedule.id, FIRE_CAP, page.capped, page.result)
    return page.result


async def _fire_batch(
    uow: SqlAlchemyUnitOfWork,
    records: TriggerRecords,
    schedule: ScheduleEntity,
    batch: Sequence[TriggerChange],
    writer: WorkWriter,
    result: PageResult,
) -> None:
    # A replayed page can be longer than the one first planned (changes that
    # became readable since), never different before its end. The planned
    # window is fired as it was cut; what follows it is planned as the next
    # batch, so nothing past a planned ``last`` is dropped.
    remaining = list(batch)
    while remaining:
        first, last = remaining[0].position, remaining[-1].position
        planned = await records.plan_batch(
            schedule.id, first=str(first), last=str(last), count=len(remaining)
        )
        window = [c for c in remaining if _at_or_before(c.position, planned.last)]
        remaining = [
            c for c in remaining if not _at_or_before(c.position, planned.last)
        ]
        outcome = await fire_trigger(
            uow,
            schedule,
            TriggerEvent(
                source_event_id=f"batch:{schedule.id}:{first}",
                payload={
                    "changes": [
                        {
                            "operation": c.operation.value,
                            "record_id": c.record_id,
                            "row": dict(c.row),
                        }
                        for c in window
                    ]
                },
                metadata={
                    "batch_first": str(first),
                    "batch_last": planned.last,
                    "count": len(window),
                    **_outside_marks(window),
                },
                source_occurred_at=window[-1].occurred_at if window else None,
            ),
            work=writer,
            cap_checked=True,
        )
        if outcome in (FireOutcome.STARTED, FireOutcome.FILTERING):
            result.batches += 1


def _outside_marks(changes: Sequence[TriggerChange]) -> dict[str, JsonValue]:
    """A batch holding any row from outside the pod is labelled as that row
    is: one stranger's row among a member's is still a stranger's words."""
    for change in changes:
        if change.from_outside:
            return {
                key: change.metadata[key]
                for key in ("row_origin", "untrusted_row", "row_notice")
                if key in change.metadata
            }
    return {}


def _at_or_before(position: ChangePosition, last: str) -> bool:
    xid, _, seq = last.partition(":")
    return position <= ChangePosition(int(xid), int(seq))


async def _record(
    records: TriggerRecords,
    schedule_id: UUID,
    reason: str,
    changes: Sequence[TriggerChange],
    result: PageResult,
) -> None:
    await records.record_skips(
        schedule_id,
        reason=reason,
        first=str(changes[0].position),
        last=str(changes[-1].position),
        count=len(changes),
    )
    result.skipped[reason] = result.skipped.get(reason, 0) + len(changes)


def _event(change: TriggerChange) -> TriggerEvent:
    return TriggerEvent(
        source_event_id=change.source_event_id,
        payload=dict(change.row),
        metadata={
            **dict(change.metadata),
            "record_id": change.record_id,
            "operation": change.operation.value,
            "changed": list(change.changed or []),
            "previous": dict(change.previous or {}),
        },
        row_owner_user_id=change.owner_user_id,
        source_occurred_at=change.occurred_at,
    )


__all__ = [
    "BULK_WRITE",
    "CONDITION_NOT_MET",
    "IMPORT_WRITE",
    "LAG_EXCEEDED",
    "OUTSIDE_ROW",
    "ChangePosition",
    "PageResult",
    "TriggerChange",
    "WriteIntent",
    "deliver_page",
    "HiddenColumns",
    "RowView",
    "owner_can_see",
    "skip_reason",
    "write_mode",
]
