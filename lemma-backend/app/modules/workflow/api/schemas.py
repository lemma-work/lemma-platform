from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

from app.core.authorization.context import ResourceVisibility
from app.modules.workflow.domain.workflow import (
    WorkflowEntity,
    WorkflowMode,
)
from app.modules.workflow.domain.graph import WorkflowEdge
from app.modules.workflow.domain.run_title import (
    render_run_title,
    validate_run_title,
)
from app.modules.workflow.domain.run import (
    WorkflowRunEntity,
    WorkflowRunStatus,
    StepStatus,
)
from app.modules.workflow.domain.wait import (
    WorkflowRunWaitEntity,
    WorkflowRunWaitStatus,
    WorkflowRunWaitType,
)
from app.modules.workflow.api.start_schemas import (
    WorkflowStartInput,
    WorkflowStartOutput,
    workflow_start_output_from_domain,
)
from app.modules.workflow.domain.nodes import (
    AgentNode,
    DecisionNode,
    EndNode,
    FormNode,
    FunctionNode,
    LoopNode,
    WaitUntilNode,
    WorkflowNode,
)


RUN_TITLE_DESCRIPTION = (
    "What each run is about, as up to four JMESPath expressions over the run "
    "context, joined with ' · '. Example: "
    '`["collect.candidate_name", "collect.role"]`. Evaluated whenever a run is '
    "read, so a part filled in by a later form appears once that form is "
    "answered; parts that resolve to nothing are skipped. Empty means runs "
    "carry no title."
)

MAX_CONCURRENT_RUNS_DESCRIPTION = (
    "How many runs of this workflow may be in progress at once. A run started "
    "past the limit is not refused: it waits, with a `QUEUED` active wait, and "
    "starts when an earlier run finishes. Null means no limit."
)


def _checked_run_title(value: list[str] | None) -> list[str] | None:
    return None if value is None else validate_run_title(value)


class WorkflowCreateRequest(BaseModel):
    name: str = Field(..., description="Workflow name.")
    description: str | None = Field(
        default=None,
        description="Optional workflow description.",
    )
    icon_url: str | None = Field(
        default=None,
        description="Optional public icon URL for the workflow.",
    )
    start: WorkflowStartInput | None = Field(
        default=None,
        description=(
            "Start configuration. If omitted, the workflow can be started manually via `workflow.start`."
        ),
    )
    mode: WorkflowMode = Field(
        default=WorkflowMode.GLOBAL,
        description=(
            "Workflow schedule ownership mode. `GLOBAL` means one pod-level workflow "
            "schedule is allowed; `USER` is reserved for per-user schedule ownership."
        ),
    )
    visibility: ResourceVisibility = ResourceVisibility.POD
    nodes: list[WorkflowNode] = Field(
        default_factory=list,
        description=(
            "Optional initial graph nodes. When provided, the graph is stored at "
            "creation time so a separate `workflow.graph.update` call is not "
            "required. Omit (or pass an empty list) to create a shell and upload "
            "the graph later. Node `input_mapping` entries must use explicit typed "
            'bindings like `{"type": "expression", "value": "start.payload.x"}`.'
        ),
    )
    edges: list[WorkflowEdge] = Field(
        default_factory=list,
        description="Optional initial graph edges connecting the provided nodes.",
    )
    run_title: list[str] = Field(
        default_factory=list, description=RUN_TITLE_DESCRIPTION
    )
    max_concurrent_runs: int | None = Field(
        default=None, ge=1, le=1000, description=MAX_CONCURRENT_RUNS_DESCRIPTION
    )

    _run_title = field_validator("run_title")(_checked_run_title)


class WorkflowRunAbout(BaseModel):
    """One record a run is about: a row of a table in the workflow's pod."""

    model_config = ConfigDict(extra="forbid")

    table: str = Field(min_length=1, max_length=255, description="The table's name.")
    record_id: str = Field(
        min_length=1, max_length=255, description="The record's primary key."
    )


class WorkflowRunCreateRequest(BaseModel):
    """What a person may give a run they start: at most the record it is about.

    Not free-form input, which a run never takes (inputs arrive through FORM
    nodes): the record is read by the platform, as the person starting the
    run, and handed to the run as ``start.payload`` -- the shape a table
    change gives it -- so one workflow serves both a table trigger and a
    button about one row.
    """

    model_config = ConfigDict(extra="forbid")

    about: WorkflowRunAbout | None = Field(
        default=None,
        description=(
            "The record this run is about. It is read as you: a record you "
            "cannot read is a 404. Its fields become `start.payload`, and "
            "`start.metadata` carries `table_name` and `record_id`."
        ),
    )


class WorkflowUpdateRequest(BaseModel):
    description: str | None = Field(
        default=None,
        description="Updated workflow description.",
    )
    icon_url: str | None = Field(
        default=None,
        description="Updated public icon URL for the workflow.",
    )
    mode: WorkflowMode | None = Field(
        default=None,
        description="Updated workflow schedule ownership mode.",
    )
    start: WorkflowStartInput | None = Field(
        default=None,
        description="Updated start trigger configuration.",
    )
    run_title: list[str] | None = Field(
        default=None,
        description=RUN_TITLE_DESCRIPTION + " Send `[]` to remove the title.",
    )
    visibility: ResourceVisibility | None = None
    max_concurrent_runs: int | None = Field(
        default=None,
        ge=1,
        le=1000,
        description=MAX_CONCURRENT_RUNS_DESCRIPTION + " Send null to remove it.",
    )

    _run_title = field_validator("run_title")(_checked_run_title)


class WorkflowGraphUpdateRequest(BaseModel):
    """Named request body for replacing a workflow graph."""

    nodes: list[WorkflowNode] = Field(
        ...,
        description=(
            "Complete node list for the workflow graph. Agent/function `input_mapping` "
            "entries must use explicit typed bindings like "
            '`{"type": "expression", "value": "start.payload.issue.key"}` or '
            '`{"type": "literal", "value": "finance"}`.'
        ),
    )
    edges: list[WorkflowEdge] = Field(
        ...,
        description="Complete edge list connecting the provided nodes.",
    )
    start: WorkflowStartInput | None = Field(
        default=None,
        description="Optional replacement start configuration stored with the graph.",
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "nodes": [
                    {
                        "id": "collect_context",
                        "type": "FUNCTION",
                        "config": {
                            "function_name": "summarize-ticket",
                            "input_mapping": {
                                "ticket_key": {
                                    "type": "expression",
                                    "value": "start.payload.ticket.key",
                                },
                                "channel": {"type": "literal", "value": "support"},
                            },
                        },
                    }
                ],
                "edges": [],
                "start": {
                    "type": "DATASTORE_EVENT",
                    "config": {
                        "table_name": "expenses",
                        "operations": ["INSERT", "UPDATE", "DELETE"],
                    },
                },
            }
        }
    }


class FormNodeResponse(FormNode):
    model_config = ConfigDict(from_attributes=True, title="FormNodeResponse")


class AgentNodeResponse(AgentNode):
    model_config = ConfigDict(from_attributes=True, title="AgentNodeResponse")


class FunctionNodeResponse(FunctionNode):
    model_config = ConfigDict(from_attributes=True, title="FunctionNodeResponse")


class DecisionNodeResponse(DecisionNode):
    model_config = ConfigDict(from_attributes=True, title="DecisionNodeResponse")


class LoopNodeResponse(LoopNode):
    model_config = ConfigDict(from_attributes=True, title="LoopNodeResponse")


class WaitUntilNodeResponse(WaitUntilNode):
    model_config = ConfigDict(from_attributes=True, title="WaitUntilNodeResponse")


class EndNodeResponse(EndNode):
    model_config = ConfigDict(from_attributes=True, title="EndNodeResponse")


WorkflowNodeResponse = Annotated[
    (
        FormNodeResponse
        | AgentNodeResponse
        | FunctionNodeResponse
        | DecisionNodeResponse
        | LoopNodeResponse
        | WaitUntilNodeResponse
        | EndNodeResponse
    ),
    Field(discriminator="type"),
]


class WorkflowResponse(BaseModel):
    id: UUID
    created_at: datetime | None = None
    updated_at: datetime | None = None
    name: str
    description: str | None = None
    icon_url: str | None = None
    pod_id: UUID
    nodes: list[WorkflowNodeResponse] = Field(default_factory=list)
    edges: list[WorkflowEdge] = Field(default_factory=list)
    start: WorkflowStartOutput | None = None
    run_title: list[str] = Field(
        default_factory=list, description=RUN_TITLE_DESCRIPTION
    )
    is_active: bool = True
    mode: WorkflowMode = WorkflowMode.GLOBAL
    visibility: str = "POD"
    max_concurrent_runs: int | None = Field(
        default=None, description=MAX_CONCURRENT_RUNS_DESCRIPTION
    )

    model_config = ConfigDict(from_attributes=True, title="WorkflowResponse")


class WorkflowDetailResponse(WorkflowResponse):
    allowed_actions: list[str] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True, title="WorkflowDetailResponse")


class WorkflowSummaryResponse(BaseModel):
    """Lean workflow shape for list responses.

    Omits the full graph (`nodes`/`edges`/`start`) — fetch those from
    `workflow.get`. Carries cheap derived `node_count`/`node_types` so list
    views can show step counts and participant badges without the graph.
    """

    id: UUID
    created_at: datetime | None = None
    updated_at: datetime | None = None
    name: str
    description: str | None = None
    icon_url: str | None = None
    pod_id: UUID
    is_active: bool = True
    mode: WorkflowMode = WorkflowMode.GLOBAL
    visibility: str = "POD"
    node_count: int = 0
    node_types: list[str] = Field(default_factory=list)
    # "agent:<name>" / "function:<name>" per targeting node — what a wiring
    # check needs, without shipping (or re-fetching) the whole graph.
    node_targets: list[str] = Field(default_factory=list)
    allowed_actions: list[str] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True, title="WorkflowSummaryResponse")


class WorkflowListResponse(BaseModel):
    items: list[WorkflowSummaryResponse]
    limit: int
    next_page_token: str | None = None

    model_config = ConfigDict(from_attributes=True)


class WorkflowRunWaitingOn(BaseModel):
    """Where a suspended run is parked and on whom -- the active wait, cut
    down to what a list needs. The full wait (form schema included) is on
    `workflow.run.get` as `active_wait`."""

    node_id: str
    wait_type: WorkflowRunWaitType
    assigned_pod_member_id: UUID | None = Field(
        default=None,
        description="The pod member a FORM wait is assigned to, when it is.",
    )
    assigned_role: str | None = Field(
        default=None,
        description="Instead of a member, the pod role a FORM wait is put to: "
        "any one of its holders may submit it.",
    )
    since: datetime | None = Field(
        default=None,
        description="When the run started waiting here.",
    )


class WorkflowRunSummaryResponse(BaseModel):
    id: UUID
    workflow_id: UUID = Field(validation_alias=AliasChoices("workflow_id", "flow_id"))
    pod_id: UUID
    user_id: UUID
    start_type: str = "MANUAL"
    schedule_event_id: str | None = None
    status: WorkflowRunStatus = WorkflowRunStatus.PENDING
    current_node_id: str | None = None
    error: str | None = None
    failed_node_id: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    title: str | None = Field(
        default=None,
        description=(
            "What this run is about, from the workflow's `run_title`. Null when "
            "the workflow sets none or nothing it names is filled in yet."
        ),
    )
    waiting_on: WorkflowRunWaitingOn | None = Field(
        default=None,
        description="The run's active wait, while it has one.",
    )

    model_config = ConfigDict(from_attributes=True)


class StepRecordResponse(BaseModel):
    step_index: int
    node_id: str
    status: StepStatus
    started_at: datetime
    completed_at: datetime | None = None
    output_data: Any | None = None
    error: str | None = None
    external_ref: str | None = None

    model_config = ConfigDict(from_attributes=True)


class WorkflowRunWaitResponse(BaseModel):
    id: UUID
    run_id: UUID
    workflow_id: UUID = Field(validation_alias=AliasChoices("workflow_id", "flow_id"))
    pod_id: UUID
    node_id: str
    wait_type: WorkflowRunWaitType
    status: WorkflowRunWaitStatus
    assigned_pod_member_id: UUID | None = None
    assigned_role: str | None = None
    external_ref: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None
    completed_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class WorkflowRunResponse(WorkflowRunSummaryResponse):
    """Full run state. `execution_context` is the same flat view that
    workflow expressions resolve against (`<node_id>.<field>`, `start.*`,
    `loop.*`). `active_wait` is set when the run is suspended, including
    WAITING form waits and RUNNING platform waits."""

    execution_context: dict[str, Any] = Field(default_factory=dict)
    step_history: list[StepRecordResponse] = Field(default_factory=list)
    active_wait: WorkflowRunWaitResponse | None = None


class WorkflowRunFormSubmitRequest(BaseModel):
    """Canonical form submission payload — identical across web, SDKs, CLI."""

    node_id: str = Field(
        ...,
        description=(
            "Id of the FORM node being submitted. Must match the run's active "
            "wait; mismatches return 422."
        ),
    )
    inputs: dict[str, Any] = Field(
        default_factory=dict,
        description="Form field values keyed by field name.",
    )

    model_config = ConfigDict(extra="forbid")


class WorkflowRunListResponse(BaseModel):
    items: list[WorkflowRunSummaryResponse]
    limit: int
    next_page_token: str | None = None


class WorkflowRunWaitAssignment(BaseModel):
    wait: WorkflowRunWaitResponse
    run: WorkflowRunSummaryResponse


class WorkflowRunWaitAssignmentListResponse(BaseModel):
    items: list[WorkflowRunWaitAssignment]
    limit: int
    next_page_token: str | None = None


def workflow_response_from_domain(workflow: WorkflowEntity) -> WorkflowResponse:
    payload = workflow.model_dump(mode="python")
    payload["start"] = workflow_start_output_from_domain(workflow.start)
    return WorkflowResponse.model_validate(payload)


def waiting_on_from_domain(
    wait: WorkflowRunWaitEntity | None,
) -> WorkflowRunWaitingOn | None:
    if wait is None:
        return None
    return WorkflowRunWaitingOn(
        node_id=wait.node_id,
        wait_type=wait.wait_type,
        assigned_pod_member_id=wait.assigned_pod_member_id,
        assigned_role=wait.assigned_role,
        since=wait.created_at,
    )


def run_response_from_domain(
    run: WorkflowRunEntity,
    active_wait: WorkflowRunWaitEntity | None = None,
    run_title: list[str] | None = None,
) -> WorkflowRunResponse:
    view = run.execution_context.to_view()
    return WorkflowRunResponse(
        id=run.id,
        workflow_id=run.flow_id,
        pod_id=run.pod_id,
        user_id=run.user_id,
        start_type=run.start_type,
        schedule_event_id=run.schedule_event_id,
        status=run.status,
        current_node_id=run.current_node_id,
        error=run.error,
        failed_node_id=run.failed_node_id,
        started_at=run.started_at,
        completed_at=run.completed_at,
        created_at=run.created_at,
        updated_at=run.updated_at,
        execution_context=view,
        title=render_run_title(run_title, view) if run_title else None,
        waiting_on=waiting_on_from_domain(active_wait),
        step_history=[
            StepRecordResponse.model_validate(step) for step in run.step_history
        ],
        active_wait=(
            WorkflowRunWaitResponse.model_validate(active_wait)
            if active_wait is not None
            else None
        ),
    )
