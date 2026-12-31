from collections.abc import Mapping
from datetime import datetime
from enum import Enum
from typing import Any, ClassVar, Literal
from uuid import UUID

from typing import Annotated

from pydantic import (
    BeforeValidator,
    BaseModel,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from app.core.authorization.context import ResourceType
from app.core.domain.entity import Entity
from app.core.domain.record_conditions import (
    ColumnCondition,
    parse_match_conditions,
)
from app.modules.schedule.domain.value_objects import (
    DatastoreOperation,
    normalize_datastore_operations,
)


class ScheduleType(str, Enum):
    """Type of schedule source."""

    TIME = "TIME"  # Cron-based scheduling
    WEBHOOK = "WEBHOOK"  # External webhooks (Slack, Email, JIRA, custom)
    DATASTORE = "DATASTORE"  # Datastore row events


#: Said by the request schemas (as a field-scoped 422) and by the service (as a
#: 400, for bundle import, which never sees the schemas). One string, because a
#: person hitting this rule through the API and through a bundle should be told
#: the same thing.
INSTRUCTION_REQUIRED = (
    "This agent has no standing instruction of its own, so a schedule that "
    "wakes it must say what it should do when it fires. Set the schedule's "
    "`instruction` field (CLI: --instruction). No other field carries it: a "
    "payload under a different key is dropped, not used."
)


#: The most runs any one schedule may hold in flight; a workflow's own cap has
#: the same ceiling.
MAX_SCHEDULE_CONCURRENT_RUNS = 1000


class ScheduleRunCapConfig(BaseModel):
    """The run cap every schedule type's config may carry.

    In ``config`` rather than a column of its own: it is an author's setting
    like the rest of the config, and travels with it through export and import.
    """

    max_concurrent_runs: int | None = Field(
        default=None,
        ge=1,
        le=MAX_SCHEDULE_CONCURRENT_RUNS,
        strict=True,
        description=(
            "At most this many of the schedule's runs in flight at once. A fire "
            "that finds the schedule full is skipped and recorded as skipped, "
            "not queued. Omit for no cap."
        ),
    )


def schedule_run_cap(config: Mapping[str, object] | None) -> int | None:
    """The cap a schedule's config sets, or None. Raises ValueError if invalid.

    A plain ValueError rather than pydantic's, so a request validator raising
    it reports one field-scoped message.
    """
    try:
        parsed = ScheduleRunCapConfig.model_validate(dict(config or {}))
    except ValidationError as exc:
        raise ValueError(
            "config.max_concurrent_runs must be a whole number from 1 to "
            f"{MAX_SCHEDULE_CONCURRENT_RUNS}, or omitted"
        ) from exc
    return parsed.max_concurrent_runs


class TimeScheduleConfig(ScheduleRunCapConfig):
    """Configuration for time-based schedules."""

    cron: str | None = Field(None, description="Cron expression for scheduling")
    scheduled_at: str | None = Field(
        None, description="ISO format date for one-time schedule"
    )
    # Absent means UTC, and stays absent: a stored "UTC" and a missing key
    # behave identically, so no existing config needs rewriting to gain the
    # field and no exported pod bundle grows a diff for it.
    timezone: str | None = Field(
        None,
        description=(
            "IANA zone the cron expression (or a scheduled_at without an "
            "offset) is read in, e.g. 'Europe/Berlin'. Omitted means UTC."
        ),
    )


#: The webhook source a connected MCP server's events arrive as. A WEBHOOK
#: schedule naming it carries the event and its arguments in its config and is
#: subscribed on its author's account, like a connector trigger.
MCP_EVENT_SOURCE = "mcp"

#: Config keys only provisioning writes, never an author. Each is a routing key
#: an inbound webhook is matched on by containment across every tenant's
#: schedules: a Composio trigger or MCP subscription id, a GitHub App
#: installation. A schedule that could carry one it typed would receive the
#: events of whoever owns it, so they are dropped from whatever an author sends
#: and are written back only from the schedule's own account.
PROVISIONED_CONFIG_KEYS = frozenset({"provider_trigger_id", "installation_id"})


#: Whose authority a table change's run uses. ``ROW_OWNER`` -- the default --
#: is the person who owns the changed row: the run sees what they would see,
#: bounded by what the target may do, as if they had asked the agent
#: themselves. ``SCHEDULE_OWNER`` runs every change as the schedule's owner.
#: Rows with no person behind them (shared tables, changes from outside the
#: pod, batched fires) always run as the schedule's owner.
DatastoreRunAs = Literal["ROW_OWNER", "SCHEDULE_OWNER"]

#: Which of a table's changes reach a DATASTORE trigger. ``ALL`` -- the default
#: -- is every change, and making such a trigger takes ``datastore.table.update``.
#: ``OWNER_READABLE`` is only the changes to rows the schedule's owner can read
#: -- on a table where each person has their own rows, the owner's; on a shared
#: table, every row -- each run as the owner, and making one takes no more than
#: reading the table's rows: it can observe nothing its owner could not read
#: and act with no authority but theirs.
DatastoreRows = Literal["ALL", "OWNER_READABLE"]


def watches_owner_readable_rows(
    schedule: "ScheduleEntity | ScheduleCreateEntity",
) -> bool:
    """Whether a DATASTORE trigger sees only the rows its owner can read."""
    if schedule.schedule_type != ScheduleType.DATASTORE:
        return False
    return (schedule.config or {}).get("rows", "ALL") == "OWNER_READABLE"


def runs_as_row_owner(schedule: "ScheduleEntity | ScheduleCreateEntity") -> bool:
    """Whether a table change fires this schedule as the changed row's owner.

    Never for a trigger that sees only its owner's rows: the only row owner
    it ever meets is its own owner, so every run is theirs.
    """
    if schedule.schedule_type != ScheduleType.DATASTORE:
        return False
    if watches_owner_readable_rows(schedule):
        return False
    return (schedule.config or {}).get("run_as", "ROW_OWNER") == "ROW_OWNER"


def authored_config(config: Mapping[str, object] | None) -> dict[str, object]:
    """`config` without the keys only provisioning may write."""
    return {
        key: value
        for key, value in (config or {}).items()
        if key not in PROVISIONED_CONFIG_KEYS
    }


class WebhookScheduleConfig(ScheduleRunCapConfig):
    """Configuration for webhook-based schedules."""

    source: str = Field(
        ..., description="Source of the webhook (e.g., slack, composio)"
    )
    # Additional dynamic fields can be stored in the config dict,
    # but source is required.


class TriggerWriteMode(str, Enum):
    """What a DATASTORE trigger does with a bulk or import write's changes.

    ``skip`` records them as skipped, aggregated; ``each`` fires once per
    matching change like a single write; ``batch`` fires once per planned batch
    with the changes as a list.
    """

    SKIP = "skip"
    EACH = "each"
    BATCH = "batch"


class DatastoreScheduleConfig(ScheduleRunCapConfig):
    """Configuration for datastore-based schedules."""

    table_name: str = Field(..., min_length=1, description="Table name to watch")
    operations: list[DatastoreOperation] | None = Field(
        default=None,
        description="Operations to watch. One or more of INSERT, UPDATE, DELETE.",
    )
    when: dict[str, ColumnCondition] | None = Field(
        default=None,
        description=(
            "Optional match conditions keyed by column name. Every condition "
            "must hold for the trigger to fire. Omit to fire on every row."
        ),
    )

    bulk_writes: TriggerWriteMode | None = Field(
        default=None,
        description=(
            "What a bulk write (bulk create, update or delete) does to this "
            "trigger: skip (recorded as skipped), each (fire per matching row) "
            "or batch (one fire with the rows as a list). Omitted means the "
            "pod's `triggers.bulk_writes_default`, else skip."
        ),
    )
    import_writes: TriggerWriteMode | None = Field(
        default=None,
        description=(
            "What an import or sync does to this trigger: skip, each or batch. "
            "Omitted means skip."
        ),
    )
    run_as: DatastoreRunAs = Field(
        default="ROW_OWNER",
        description=(
            "Whose access a change's run uses. ROW_OWNER (the default): the "
            "person who owns the changed row, bounded by what the target may "
            "do -- creating or changing such a schedule takes edit access to "
            "the target. SCHEDULE_OWNER: the schedule's owner, for every "
            "change. Rows nobody in the pod owns always run as the owner."
        ),
    )
    rows: DatastoreRows = Field(
        default="ALL",
        description=(
            "Which changes reach the trigger. ALL (the default): every change "
            "to the table; making the trigger takes `datastore.table.update`. "
            "OWNER_READABLE: only changes to rows the schedule's owner can "
            "read -- their own rows on a table where each person has their "
            "own, every row on a shared table -- each run as the owner; "
            "making it takes only reading the table's rows, so a member with "
            "the default role can make one."
        ),
    )

    @field_validator("table_name")
    @classmethod
    def normalize_table_name(cls, value: str) -> str:
        table_name = value.strip()
        if not table_name:
            raise ValueError("table_name must not be blank")
        return table_name

    @field_validator("operations", mode="before")
    @classmethod
    def normalize_operations(cls, value):
        if value is None:
            return None
        if not isinstance(value, list):
            raise ValueError("operations must be a list")
        return normalize_datastore_operations(value)

    @field_validator("when", mode="before")
    @classmethod
    def normalize_when(cls, value):
        if value is None:
            return None
        return parse_match_conditions(value)

    @model_validator(mode="after")
    def _reject_undecidable_conditions(self) -> "DatastoreScheduleConfig":
        """Refuse a condition no declared operation could ever satisfy.

        A trigger that can never fire is the exact failure this feature exists
        to prevent, so it is rejected at save time rather than discovered by
        waiting for a run that does not come.
        """
        if not self.when or not self.operations:
            return self

        declared = set(self.operations)
        if DatastoreOperation.UPDATE not in declared:
            needs_update = sorted(
                column
                for column, condition in self.when.items()
                if condition.needs_prior_image
            )
            if needs_update:
                raise ValueError(
                    f"Conditions on {', '.join(needs_update)} use `changed`, "
                    "`written` or `from`, which only an UPDATE can satisfy. "
                    "Add UPDATE to operations, or match on the value instead."
                )

        if not declared & {DatastoreOperation.INSERT, DatastoreOperation.UPDATE}:
            needs_write = sorted(
                column
                for column, condition in self.when.items()
                if condition.needs_a_written_row
            )
            if needs_write:
                raise ValueError(
                    f"Conditions on {', '.join(needs_write)} use `to`, which "
                    "only an INSERT or UPDATE can satisfy. Add one of those to "
                    "operations, or match on the value instead."
                )
        return self


def normalize_datastore_schedule_config(
    config: dict[str, Any],
) -> dict[str, Any]:
    """Normalize a DATASTORE schedule config for storage.

    Operations are required and explicit: workflows are often not built to
    handle every operation's payload shape, so the author must declare which
    operations the schedule reacts to. Raises ValueError when operations are
    missing, empty, or invalid.
    """
    cfg = DatastoreScheduleConfig(**config)
    if not cfg.operations:
        raise ValueError(
            "DATASTORE schedules must declare operations explicitly. "
            "Valid values: INSERT, UPDATE, DELETE."
        )
    normalized = {
        **config,
        "table_name": cfg.table_name,
        "operations": [op.value for op in cfg.operations],
    }
    for key, mode in (
        ("bulk_writes", cfg.bulk_writes),
        ("import_writes", cfg.import_writes),
    ):
        if mode is not None:
            normalized[key] = mode.value
    if cfg.when is not None:
        # Store the expanded form so the saved config reads the same whether
        # the author wrote the `{"status": "approved"}` shorthand or spelled
        # the operator out, and `exclude_unset` keeps the operators nobody
        # supplied out of the blob.
        normalized["when"] = {
            column: condition.model_dump(by_alias=True, exclude_unset=True)
            for column, condition in cfg.when.items()
        }
    return normalized


class ScheduleFireStatus(str, Enum):
    """Outcome of the most recent fire attempt, recorded for debuggability."""

    TRIGGERED = "TRIGGERED"
    FILTERED = "FILTERED"
    ERROR = "ERROR"


#: ``last_skipped_because`` of an event the filter turned down. Every other reason
#: is the code the skip itself was recorded under.
SKIPPED_BY_FILTER = "filter"


class ScheduleRunStatus(str, Enum):
    RECEIVED = "RECEIVED"
    #: An LLM filter claimed this event and is asking the model. Written before
    #: the call, so a replay finds it and does not ask -- and bill -- twice.
    FILTERING = "FILTERING"
    PROCESSING = "PROCESSING"
    DISPATCHED = "DISPATCHED"
    COMPLETED = "COMPLETED"
    TARGET_FAILED = "TARGET_FAILED"
    CANCELLED = "CANCELLED"
    FILTERED = "FILTERED"
    FAILED = "FAILED"
    DEAD_LETTERED = "DEAD_LETTERED"


class ScheduleRunEntity(Entity):
    schedule_id: UUID
    user_id: UUID | None
    source_event_id: str
    status: ScheduleRunStatus
    attempts: int = 0
    target_kind: str
    target_run_id: str | None
    redrive_of_run_id: UUID | None = None
    redriven_by_user_id: UUID | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
    llm_output: dict[str, Any] = Field(default_factory=dict)
    error_type: str | None = None
    error_code: str | None = None
    source_occurred_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class ScheduleEntity(Entity):
    """Schedule entity for time and event-driven activation."""

    resource_type: ClassVar[ResourceType] = ResourceType.SCHEDULE

    user_id: UUID = Field(..., description="User ID owning the schedule")
    pod_id: UUID | None = None
    name: str | None = None
    schedule_type: ScheduleType
    agent_id: UUID | None = None
    workflow_id: UUID | None = None
    agent_name: str | None = None
    workflow_name: str | None = None
    # Type-specific config
    config: dict[str, Any] = Field(default_factory=dict)

    # What the target should do when this fires, in the author's own words.
    # Distinct from `filter_instruction`, which decides *whether* to fire:
    # this one directs the work once the firing is settled. It reaches an
    # agent target as the run's conversation instructions.
    instruction: str | None = None

    # LLM-based event filtering
    filter_instruction: str | None = None
    filter_output_schema: dict[str, Any] | None = None

    # For WEBHOOK schedules that listen through a connector -- a provider
    # trigger, or an MCP server's event: the pod connector, by slug. Which
    # account that means is resolved on every use, as the schedule's owner.
    pod_connector_slug: str | None = None
    # On a PER_MEMBER connector: which of the owner's accounts it listens
    # through (bot B, not their default bot A), while it is still theirs.
    pod_account_id: UUID | None = None
    connector_trigger_id: str | None = None

    # DATASTORE only. A row added from outside the pod -- an open table's form
    # -- is a stranger's words, and by default it starts nothing; a schedule
    # that should react to it says so, and its run is told the row is untrusted.
    include_outside_rows: bool = False

    visibility: str = "POD"
    #: ``ScheduleKind``: PERSONAL, TEAM or PER_MEMBER (``domain/kinds.py``).
    #: An unresolved create (``None``) reads as the column default.
    kind: Annotated[str, BeforeValidator(lambda v: v or "PERSONAL")] = "PERSONAL"
    is_active: bool = True
    is_internal: bool = (
        False  # Internal schedules are created by flow execution for waits/timeouts.
    )
    allowed_actions: list[str] = Field(default_factory=list)

    # Fire telemetry — written on every fire attempt so "why didn't my
    # schedule fire" is answerable without DB access.
    last_fired_at: datetime | None = None
    last_run_id: str | None = None
    last_fire_status: ScheduleFireStatus | None = None
    #: Why the last event started nothing; ``None`` when it started something.
    last_skipped_because: str | None = None
    last_error: str | None = None
    consecutive_failures: int = 0
    #: Why the platform paused it (``fire_cap``, ``consecutive_failures``, ...);
    #: ``None`` when it is running or a person paused it.
    paused_reason: str | None = None
    #: Who paused it, when a person did.
    paused_by_user_id: UUID | None = None
    #: The next instant a TIME schedule is due, in UTC; ``None`` otherwise.
    next_fire_at: datetime | None = None
    #: When a person last reactivated it; the failure streak stops there.
    failures_reset_at: datetime | None = None
    #: The agent that created it (the pod's id for its default assistant);
    #: ``None`` when a person did.
    created_by_workload_id: UUID | None = None
    #: Not stored: the member whose own instance of a PER_MEMBER schedule this
    #: is (``domain/enrolment.as_member``); ``None`` for the schedule itself.
    member_id: UUID | None = None

    @property
    def time_config(self) -> TimeScheduleConfig | None:
        if self.schedule_type == ScheduleType.TIME:
            return TimeScheduleConfig(**self.config)
        return None

    @property
    def webhook_config(self) -> WebhookScheduleConfig | None:
        if self.schedule_type == ScheduleType.WEBHOOK:
            return WebhookScheduleConfig(**self.config)
        return None

    @property
    def datastore_config(self) -> DatastoreScheduleConfig | None:
        if self.schedule_type == ScheduleType.DATASTORE:
            return DatastoreScheduleConfig(**self.config)
        return None

    @property
    def listens_to_mcp(self) -> bool:
        """A WEBHOOK schedule on a connected MCP server's event."""
        return (
            self.schedule_type == ScheduleType.WEBHOOK
            and not self.connector_trigger_id
            and self.config.get("source") == MCP_EVENT_SOURCE
        )

    @property
    def listens_through_connector(self) -> bool:
        """Whether its subscription is made through a pod connector -- a
        connector trigger, or an MCP server's event -- and so is created,
        swapped and dropped with the schedule."""
        return (
            self.schedule_type == ScheduleType.WEBHOOK
            and self.pod_connector_slug is not None
            and (bool(self.connector_trigger_id) or self.listens_to_mcp)
        )

    @property
    def has_target(self) -> bool:
        """Whether anything is wired to this schedule's firing."""
        return self.agent_id is not None or self.workflow_id is not None


class ScheduleCreateEntity(BaseModel):
    """Entity for creating a schedule."""

    user_id: UUID
    pod_id: UUID | None = None
    name: str | None = None
    schedule_type: ScheduleType
    agent_id: UUID | None = None
    workflow_id: UUID | None = None
    agent_name: str | None = None
    workflow_name: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    instruction: str | None = None
    filter_instruction: str | None = None
    filter_output_schema: dict[str, Any] | None = None
    pod_connector_slug: str | None = None
    pod_account_id: UUID | None = None
    connector_trigger_id: str | None = None
    include_outside_rows: bool = False
    # None means "caller did not specify": DATASTORE and GLOBAL-workflow
    # schedules default to POD; other schedules default to PERSONAL.
    visibility: str | None = None
    #: None means "caller did not specify": derived from the visibility and
    #: the target (``schedule_kinds.resolve_create_kind``).
    kind: str | None = None
    is_internal: bool = False
    created_by_workload_id: UUID | None = None
    # Not on the HTTP create request: a person turns a schedule off after
    # making it. A pod bundle carries a schedule its source had turned off,
    # and creating it off means it is never live, not live until paused.
    is_active: bool = True

    @model_validator(mode="after")
    def _require_explicit_datastore_operations(self) -> "ScheduleCreateEntity":
        schedule_run_cap(self.config)
        if self.schedule_type == ScheduleType.DATASTORE:
            self.config = normalize_datastore_schedule_config(self.config)
        return self


class ScheduleUpdateEntity(BaseModel):
    """Entity for updating a schedule."""

    config: dict[str, Any] | None = None
    name: str | None = None
    agent_id: UUID | None = None
    workflow_id: UUID | None = None
    agent_name: str | None = None
    workflow_name: str | None = None
    instruction: str | None = None
    filter_instruction: str | None = None
    filter_output_schema: dict[str, Any] | None = None
    include_outside_rows: bool | None = None
    is_active: bool | None = None
    visibility: str | None = None
    kind: str | None = None

    @model_validator(mode="after")
    def _validate_run_cap(self) -> "ScheduleUpdateEntity":
        if self.config is not None:
            schedule_run_cap(self.config)
        return self
