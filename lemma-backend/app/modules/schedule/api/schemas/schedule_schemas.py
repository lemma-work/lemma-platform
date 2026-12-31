"""Schedule API schemas."""

from datetime import datetime, timezone
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import AliasChoices, BaseModel, Field, computed_field, model_validator

from app.modules.schedule.config import schedule_settings
from app.modules.schedule.domain.cron import resolve_zone
from app.core.authorization.delegation import POD_DEFAULT_AGENT_SELECTOR
from app.modules.schedule.domain.schedule import (
    MCP_EVENT_SOURCE,
    ScheduleRunStatus,
    ScheduleFireStatus,
    ScheduleType,
    normalize_datastore_schedule_config,
    schedule_run_cap,
)

_CONFIG = (
    "Settings for the schedule's type: `cron`/`scheduled_at`/`timezone` for "
    "TIME, `source` for WEBHOOK, `table_name`/`operations`/`when` for "
    "DATASTORE. A TIME schedule's `cron` (5 fields) and a `scheduled_at` "
    "without an offset are read in `timezone`, an IANA name such as "
    "`Europe/Berlin`; **without `timezone` they are UTC**. The response's "
    "`next_fire_at` says when it will next fire. A TIME schedule may set "
    "`repository` to a GitHub repository as `owner/name`: its agent runs "
    "then start in a checkout of it on the default branch, as a "
    "webhook-triggered run does. It is cloned with the account the pod's "
    "`github` connector resolves to for the person the run is for: their own, "
    "or an account shared with the pod whose owner allows its use inside "
    "workspaces, in which case GitHub checks that owner's access, not the "
    "person's. A clone that "
    "fails (that account cannot reach the repository, say) does not stop the "
    "run: it starts in an empty directory and the agent is told why. "
    "Any type may set `max_concurrent_runs`: at most that many of "
    "the schedule's runs in flight at once, from 1 to 1000; a fire that finds "
    "it full is skipped and recorded as skipped, not queued. DATASTORE may set "
    "`bulk_writes` and `import_writes` to `skip`, `each` or `batch`: what a bulk "
    "write or an import does to the trigger. Both default to `skip` (the "
    "changes are recorded as skipped, aggregated); the pod setting "
    "`triggers.bulk_writes_default` changes the default for `bulk_writes`. "
    "DATASTORE `rows: OWNER_READABLE` hands the trigger only rows its owner "
    "can read (their own on a per-person table, every row on a shared one), "
    "each run as the owner; making it needs only to read the table's rows, "
    "where the default `rows: ALL` needs `datastore.table.update`."
)

_INCLUDE_OUTSIDE_ROWS = (
    "DATASTORE schedules only: also fire on rows people outside the pod added "
    "to an open table. Off by default. When it fires, the run is told the row's "
    "content came from outside and is untrusted."
)


class CreateScheduleRequest(BaseModel):
    """Request to create a pod schedule."""

    name: str = Field(
        min_length=1,
        max_length=255,
        description=(
            "What it is addressed by, unique in the pod. Stored lowercase with "
            "underscores for spaces; it cannot contain `/` or look like an id."
        ),
    )
    schedule_type: ScheduleType
    agent_name: str | None = Field(
        default=None,
        description=(
            f"Pod agent to wake, by name. Pass '{POD_DEFAULT_AGENT_SELECTOR}' "
            "(or 'pod_default') to wake the pod's default assistant, which has "
            "no name of its own."
        ),
    )
    workflow_name: str | None = None
    config: dict = Field(default_factory=dict, description=_CONFIG)
    instruction: str | None = Field(
        default=None,
        max_length=8000,
        description=(
            "What the target should do when this fires, in your own words. "
            "Reaches an agent as the run's conversation instructions, layered "
            "after the agent's own. Required when targeting the default "
            "assistant, which has no standing instruction to fall back on. "
            "Distinct from filter_instruction, which decides whether to fire."
        ),
    )
    pod_connector: str | None = Field(
        default=None,
        description=(
            "The pod connector, by slug, a WEBHOOK schedule listens through -- "
            "for a connector trigger or an MCP server's event. The account it "
            "means is the connector's decision: your own for a per-member "
            "connector, the shared one for a shared connector. It is resolved "
            "again on every fire and renewal, as the schedule's owner."
        ),
    )
    # Still accepted until the account-addressing sunset, as the pod connector
    # serving that account to the caller. The description says plainly not to
    # send it: agents reading the schema took it for a field to fill.
    account_id: UUID | None = Field(
        default=None,
        deprecated=True,
        description=(
            "Deprecated -- do not send; name `pod_connector` instead. Still "
            "accepted, as the pod connector that serves this account to you."
        ),
    )
    connector_trigger_id: str | None = Field(
        default=None,
        description=(
            "Connector trigger id for agent WEBHOOK schedules. Do not provide this "
            "for workflow schedules; workflow WEBHOOK schedules derive it from the "
            "workflow start configuration."
        ),
    )
    filter_instruction: str | None = Field(
        default=None,
        description=(
            "Optional schedule-level LLM filter instruction. Filters belong to the "
            "schedule, not the workflow start."
        ),
    )
    filter_output_schema: dict | None = Field(
        default=None,
        description=(
            "Optional schema for the schedule-level filter output. Filters belong to "
            "the schedule, not the workflow start."
        ),
    )
    include_outside_rows: bool = Field(default=False, description=_INCLUDE_OUTSIDE_ROWS)
    visibility: str | None = None
    kind: Literal["PERSONAL", "TEAM", "PER_MEMBER"] | None = Field(
        default=None,
        description=(
            "PERSONAL: yours; it runs as you and only you change what it does. "
            "TEAM: the pod's; it runs as whoever last changed what it does. "
            "PER_MEMBER: a definition each member turns on for themselves, and "
            "it runs as them: a TIME one once for each at every fire, a WEBHOOK "
            "one for the events on each member's own account. "
            "Default: TEAM when its visibility is not PERSONAL and you may "
            "change the pod's schedules, otherwise PERSONAL."
        ),
    )

    @model_validator(mode="after")
    def require_one_target_name(self) -> "CreateScheduleRequest":
        if bool(self.agent_name) == bool(self.workflow_name):
            raise ValueError("Exactly one of agent_name or workflow_name is required")
        if self.connector_trigger_id and self.schedule_type != ScheduleType.WEBHOOK:
            raise ValueError("connector_trigger_id is only valid for WEBHOOK schedules")
        if (
            self.agent_name
            and self.schedule_type == ScheduleType.WEBHOOK
            and not self.connector_trigger_id
            and self.config.get("source") != MCP_EVENT_SOURCE
        ):
            raise ValueError(
                "Agent webhook schedules require connector_trigger_id, or a "
                "connected MCP server's event (config.source 'mcp')"
            )
        # "A target with no standing instruction must be told what to do" is
        # enforced in the service, not here: it is a question about the resolved
        # agent, and a validator cannot look one up. The cost is that it comes
        # back as a 400 rather than a field-scoped 422.
        if self.workflow_name and self.connector_trigger_id:
            raise ValueError(
                "connector_trigger_id is only valid for agent webhook schedules; "
                "workflow schedules derive it from the workflow start config"
            )
        schedule_run_cap(self.config)
        if self.schedule_type == ScheduleType.DATASTORE:
            self.config = normalize_datastore_schedule_config(self.config)
        return self


class UpdateScheduleRequest(BaseModel):
    """Request to update a schedule."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    config: dict | None = Field(
        default=None, description=f"Replaces the whole config. {_CONFIG}"
    )
    agent_name: str | None = None
    workflow_name: str | None = None
    instruction: str | None = Field(default=None, max_length=8000)
    filter_instruction: str | None = None
    filter_output_schema: dict | None = None
    include_outside_rows: bool | None = Field(
        default=None, description=_INCLUDE_OUTSIDE_ROWS
    )
    is_active: bool | None = None
    visibility: str | None = None
    kind: Literal["PERSONAL", "TEAM"] | None = Field(
        default=None,
        description=(
            "Make a schedule yours (PERSONAL) or the pod's (TEAM). A "
            "PER_MEMBER schedule stays one."
        ),
    )

    @model_validator(mode="after")
    def allow_at_most_one_target_name(self) -> "UpdateScheduleRequest":
        if self.agent_name and self.workflow_name:
            raise ValueError("Only one of agent_name or workflow_name can be provided")
        # schedule_type is unknown here; the service enforces the DATASTORE
        # rules. Normalize eagerly when the config is recognizably datastore
        # so users get a field-scoped 422 instead of a service-level 400.
        if self.config is not None:
            schedule_run_cap(self.config)
        if self.config is not None and "operations" in self.config:
            self.config = normalize_datastore_schedule_config(self.config)
        return self


class ListeningResponse(BaseModel):
    """How a schedule on a connected MCP server's event is hearing from it."""

    state: Literal["listening", "retrying", "lapsed", "pending"] = Field(
        description=(
            "listening: the server holds the subscription. retrying: renewing "
            "it failed and is being retried. lapsed: the server no longer tells "
            "us anything. pending: the server has not answered yet."
        )
    )
    last_error: str | None = None
    last_event_at: datetime | None = None
    refresh_before: datetime | None = None
    server: str | None = Field(
        default=None, description="The connected server it listens to, by name."
    )


class EnrolmentResponse(BaseModel):
    """One member's own instance of a PER_MEMBER schedule."""

    schedule_id: UUID
    user_id: UUID
    is_active: bool
    paused_reason: str | None = Field(
        default=None,
        description=(
            "Why the platform paused it for this member, e.g. "
            "`consecutive_failures` or `NEEDS_YOUR_SETUP`. Absent when they "
            "turned it off themselves."
        ),
    )
    consecutive_failures: int = 0
    pod_account_id: UUID | None = Field(
        default=None,
        description=(
            "Your own account it listens through, when it listens for an event. "
            "Shown only to you."
        ),
    )
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class EnrolmentListResponse(BaseModel):
    items: list[EnrolmentResponse]


class ScheduleResponse(BaseModel):
    """Schedule response."""

    id: UUID
    user_id: UUID
    pod_id: UUID | None
    name: str | None
    schedule_type: ScheduleType
    agent_id: UUID | None
    workflow_id: UUID | None
    # `POD_DEFAULT` when the target is the pod's own assistant. That is the
    # selector the API takes rather than the row's internal name, so a client
    # reads back exactly what it wrote.
    agent_name: str | None = None
    workflow_name: str | None = None
    config: dict
    instruction: str | None = None
    pod_connector: str | None = Field(
        default=None,
        validation_alias=AliasChoices("pod_connector", "pod_connector_slug"),
        description="The pod connector it listens through, by slug.",
    )
    # Deprecated, and always null: a schedule names a pod connector now. Kept
    # because clients generated before that read it as a required key.
    account_id: UUID | None = Field(
        default=None,
        deprecated=True,
        description="Deprecated and always null; see `pod_connector`.",
    )
    connector_trigger_id: str | None
    filter_instruction: str | None
    filter_output_schema: dict | None
    include_outside_rows: bool = False
    visibility: str
    is_active: bool
    is_internal: bool
    last_fired_at: datetime | None = None
    last_run_id: str | None = None
    last_fire_status: ScheduleFireStatus | None = None
    last_skipped_because: str | None = Field(
        default=None,
        description=(
            "Why the last event started nothing, when `last_fire_status` is "
            "`FILTERED`: `filter` (the schedule's filter said no, or could not "
            "tell), `condition_not_met`, `max_concurrent_runs`, `fire_cap`, "
            "`run_person_account_inactive`, or another of the reasons a run's "
            "`metadata.skipped_because` and a skip's `reason` give. Absent when "
            "the event started something, or no reason was kept."
        ),
    )
    last_error: str | None = None
    consecutive_failures: int = 0
    next_fire_at: datetime | None = Field(
        default=None,
        description=(
            "TIME schedules: the next instant it fires, in UTC. Absent while "
            "paused, after a one-time schedule has fired, and for other types."
        ),
    )
    # A plain optional field filled from the two above, not a computed one: a
    # computed field is required in the published schema, and a client
    # generated from it would refuse every response from an older server.
    next_fire_at_local: str | None = Field(
        default=None,
        description=(
            "`next_fire_at` read in the schedule's `config.timezone` (UTC when "
            "it sets none), as an ISO 8601 time with its offset."
        ),
    )
    paused_reason: str | None = Field(
        default=None,
        description=(
            "Why the platform paused this schedule: `fire_cap` (it fired more "
            "than its daily ceiling), `consecutive_failures`, `fire_failed` "
            "(a scheduled run could not be started), `SCHEDULE_OWNER_LEFT_POD`, "
            "`SCHEDULE_OWNER_INACTIVE` (that person's account is closed), "
            "`STEWARD_LEFT` (a team schedule's runner left), "
            "`MCP_AUTHOR_LEFT_POD`, `MCP_SUBSCRIPTION_LAPSED`, "
            "`MCP_CONNECTOR_UNRESOLVED`, `SOURCE_GONE`, `ORG_STOOD_DOWN`, or "
            "another system reason. Absent while it runs, or when a person "
            "paused it (see `paused_by_user_id`). Reactivating clears it."
        ),
    )
    kind: Literal["PERSONAL", "TEAM", "PER_MEMBER"] = "PERSONAL"
    paused_by_user_id: UUID | None = Field(
        default=None,
        description="Who paused it, when a person did. Absent for a platform pause.",
    )
    my_enrolment: EnrolmentResponse | None = Field(
        default=None,
        description="PER_MEMBER: whether it runs for you, and why not if paused.",
    )
    enrolled_count: int | None = Field(
        default=None, description="PER_MEMBER: how many members have it on."
    )
    created_at: datetime
    updated_at: datetime
    listening: ListeningResponse | None = Field(
        default=None,
        description="For a schedule on an MCP server's event: whether it is "
        "still hearing from the server. Absent for every other schedule.",
    )

    model_config = {"from_attributes": True}

    @model_validator(mode="after")
    def _read_next_fire_in_its_zone(self) -> "ScheduleResponse":
        if self.next_fire_at is None:
            self.next_fire_at_local = None
            return self
        zone = (self.config or {}).get("timezone")
        try:
            local = resolve_zone(zone if isinstance(zone, str) else None)
        except ValueError:
            local = timezone.utc
        self.next_fire_at_local = self.next_fire_at.astimezone(local).isoformat()
        return self

    # A breaker pause and a deliberate one were indistinguishable on the wire:
    # ``is_active`` goes false either way, and the pod overview drops inactive
    # schedules entirely. "The user never sees why their schedules stopped" was
    # that, not a missing signal — the failures have been recorded, emailed and
    # served all along, with nothing tying them to the pause.
    #
    # Derived rather than stored so it cannot drift from the breaker's own rule,
    # and so it needs no migration: both halves are already persisted.
    @computed_field(  # type: ignore[prop-decorator]
        description=(
            "True when the failure breaker paused this schedule, as opposed to "
            "a person pausing it. Reactivating resets the failure count."
        )
    )
    @property
    def paused_by_failures(self) -> bool:
        threshold = schedule_settings.schedule_max_consecutive_failures
        return (
            not self.is_active
            and threshold > 0
            and self.consecutive_failures >= threshold
        )


class ScheduleDetailResponse(ScheduleResponse):
    """Schedule detail response."""

    allowed_actions: list[str] = Field(
        default_factory=list,
        description=(
            "What the caller may do with this schedule. `schedule.update` covers "
            "pausing and resuming it as well as changing it. On somebody else's "
            "`PERSONAL` schedule (`user_id` is not the caller) it covers only the "
            "former: changing what the schedule does is its owner's alone, and is "
            "refused with `SCHEDULE_PERSONAL_EDIT_REFUSED`."
        ),
    )


class ScheduleListResponse(BaseModel):
    """Schedule list response."""

    items: list[ScheduleDetailResponse]
    limit: int
    next_page_token: str | None = None


class ScheduleRunResponse(BaseModel):
    id: UUID
    schedule_id: UUID
    user_id: UUID | None
    source_event_id: str
    status: ScheduleRunStatus
    attempts: int
    target_kind: str
    target_run_id: str | None
    redrive_of_run_id: UUID | None = None
    redriven_by_user_id: UUID | None = None
    payload: dict
    metadata: dict
    llm_output: dict
    error_type: str | None = None
    error_code: str | None = None
    source_occurred_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ScheduleRunListResponse(BaseModel):
    items: list[ScheduleRunResponse]
    limit: int


class TriggerSkipReason(StrEnum):
    BULK_WRITE = "bulk_write"
    IMPORT_WRITE = "import_write"
    FIRE_CAP = "fire_cap"
    LAG_EXCEEDED = "lag_exceeded"
    CONDITION_NOT_MET = "condition_not_met"
    OUTSIDE_ROW = "outside_row"


class TriggerSkipResponse(BaseModel):
    """Changes or fires the trigger let pass without firing, aggregated.

    One row stands for every change of one delivered page skipped for one
    reason: a bulk write of thousands of rows is a handful of rows here.
    """

    id: UUID
    reason: TriggerSkipReason = Field(
        description=(
            "`bulk_write` / `import_write`: the trigger's write mode for that "
            "intent is `skip`. `fire_cap`: the trigger reached its daily fire "
            "ceiling and paused. `lag_exceeded`: the trigger fell further "
            "behind its table than the change log waits for a subscriber "
            "(24 hours by default), and these changes were passed over."
        )
    )
    first: str = Field(description="Position of the first skipped change or fire.")
    last: str = Field(description="Position of the last skipped change or fire.")
    count: int = Field(description="How many changes or fires this row stands for.")
    at: datetime


class TriggerSkipListResponse(BaseModel):
    items: list[TriggerSkipResponse]
    limit: int
    next_page_token: str | None = None


class MessageResponse(BaseModel):
    """Generic message response."""

    message: str
