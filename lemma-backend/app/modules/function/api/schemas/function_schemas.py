from datetime import datetime
from uuid import UUID

from app.core.api.schemas import WaitingTableGrantResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.authorization.context import ResourceType, ResourceVisibility
from app.core.authorization.grants import ensure_grant_uses_resource_name
from app.modules.function.domain.entities import (
    FunctionRunStatus,
    FunctionStatus,
    FunctionType,
)
from app.modules.function.domain.types import JsonObject


class FunctionResourcePermissionRequest(BaseModel):
    resource_type: ResourceType
    resource_name: str
    permission_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _require_resource_name(cls, data: object) -> object:
        return ensure_grant_uses_resource_name(data)


class FunctionPermissionsReplaceRequest(BaseModel):
    grants: list[FunctionResourcePermissionRequest] = Field(default_factory=list)
    hold_missing_tables: bool = Field(
        default=False,
        description=(
            "Hold each grant on a table the pod does not have yet, instead of "
            "refusing the request: it is granted when a pod-wide table of that "
            "name is created. Held grants are replaced like the rest, so a "
            "replace that no longer names the table stops waiting for it. "
            "Without it, a grant on an unknown table is a 400."
        ),
    )


class CreateFunctionRequest(BaseModel):
    """Request to create a function.

    Input and output schemas are derived from the submitted code and returned
    on the function response. They are not accepted in create requests.
    """

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str | None = None
    icon_url: str | None = None
    config: JsonObject | None = None
    code: str | None = Field(
        default=None,
        description=(
            "Python source for the function. When provided, the platform analyzes "
            "the code and populates input_schema, output_schema, and config_schema "
            "on the returned function."
        ),
    )
    type: FunctionType = FunctionType.API
    visibility: ResourceVisibility = ResourceVisibility.POD
    assistant_invoke: bool = Field(
        default=True,
        description=(
            "Offer this function to the Lemma's assistant. False keeps it for "
            "the flows that call it -- apps, workflows, schedules and other "
            "functions: the assistant is not shown it and is refused if it "
            "runs it by name."
        ),
    )
    permissions: FunctionPermissionsReplaceRequest | None = Field(
        default=None,
        description=(
            "Optional resource grants to REPLACE on this function, in the same "
            "request. Equivalent to calling the permissions-replace endpoint "
            "right after this call — grants are keyed by resource_name. Omit "
            "the key to leave existing grants alone; an empty grant list "
            "revokes them."
        ),
    )


class UpdateFunctionRequest(BaseModel):
    """Request to update a function."""

    model_config = ConfigDict(extra="forbid")

    description: str | None = None
    icon_url: str | None = None
    config: JsonObject | None = None
    code: str | None = Field(
        default=None,
        description=(
            "Updated Python source for the function. When provided, the platform "
            "re-analyzes the code and refreshes input_schema, output_schema, and "
            "config_schema on the returned function."
        ),
    )
    type: FunctionType | None = None
    visibility: ResourceVisibility | None = None
    assistant_invoke: bool | None = Field(
        default=None,
        description=(
            "Offer this function to the Lemma's assistant, or stop. Omit to "
            "leave it as it is."
        ),
    )
    expected_revision_hash: str | None = Field(
        default=None,
        pattern=r"^sha256:[0-9a-f]{64}$",
        description=(
            "The revision_hash this edit was made against. When given and the "
            "function's live revision is different -- someone else saved in the "
            "meantime -- the update is refused with 409 and nothing changes. "
            "Omit to save unconditionally."
        ),
    )
    permissions: FunctionPermissionsReplaceRequest | None = Field(
        default=None,
        description=(
            "Optional resource grants to REPLACE on this function, in the same "
            "request. Equivalent to calling the permissions-replace endpoint "
            "right after this call — grants are keyed by resource_name. Omit "
            "the key to leave existing grants alone; an empty grant list "
            "revokes them."
        ),
    )


class ExecuteFunctionRequest(BaseModel):
    """Request to execute a function."""

    model_config = ConfigDict(extra="forbid")

    input_data: JsonObject = Field(default_factory=dict)
    revision: str | None = Field(
        default=None,
        description=(
            "Run a specific revision instead of the live one -- a revision "
            "number ('r12') or a hash prefix. Requires function.update: running "
            "a superseded build is an authoring action, not an execution one."
        ),
    )
    wait: bool = Field(
        default=True,
        description=(
            "Wait for the run to finish and answer with it (200). False queues "
            "the run and answers at once with it still pending (202): read it "
            "back with the run endpoint until its status is final. A JOB "
            "function is always queued, whatever this says."
        ),
    )
    run_at: datetime | None = Field(
        default=None,
        description=(
            "Start the run later, once, at this time (with a timezone): it is "
            "queued now, PENDING until then, and the call answers 202 at once "
            "whatever `wait` says. Its start window counts from `run_at`. It "
            "must be at least a few seconds away (RUN_AT_TOO_SOON) and within "
            "the pod's horizon, 7 days by default (RUN_AT_TOO_FAR); a pod has "
            "at most so many delayed runs waiting (TOO_MANY_DELAYED_RUNS). "
            "Cancel it before then with the run's cancel endpoint. Needs "
            "function.execute, like any run."
        ),
    )

    @model_validator(mode="after")
    def _run_at_has_a_zone(self) -> "ExecuteFunctionRequest":
        if self.run_at is not None and self.run_at.utcoffset() is None:
            raise ValueError("run_at needs a timezone, e.g. 2026-12-03T09:00:00Z")
        return self


class FunctionResourcePermissionResponse(BaseModel):
    resource_type: ResourceType
    resource_name: str
    permission_ids: list[str] = Field(default_factory=list)


class FunctionPermissionsResponse(BaseModel):
    function_id: UUID
    function_name: str
    grants: list[FunctionResourcePermissionResponse] = Field(default_factory=list)
    waiting: list[WaitingTableGrantResponse] = Field(
        default_factory=list,
        description=(
            "Grants held for tables the pod does not have yet. Filled in on a "
            "replace with hold_missing_tables; empty otherwise."
        ),
    )


class FunctionResponse(BaseModel):
    """Function response."""

    id: UUID
    pod_id: UUID
    user_id: UUID
    name: str
    description: str | None = None
    icon_url: str | None = None
    input_schema: JsonObject = Field(
        description="Input JSON schema derived from the function code."
    )
    output_schema: JsonObject = Field(
        description="Output JSON schema derived from the function code."
    )
    config_schema: JsonObject | None = Field(
        default=None,
        description="Optional configuration schema derived from the function code.",
    )
    config: JsonObject | None = None
    type: FunctionType
    status: FunctionStatus
    visibility: str = "POD"
    contacts_invoke: bool = Field(
        default=False, description="Callable from a contact's conversation."
    )
    assistant_invoke: bool = Field(
        default=True,
        description="Offered to the Lemma's assistant and runnable by it.",
    )
    code_path: str | None = None
    revision_hash: str | None = None
    code: str | None = (
        None  # Include code content if requested? Controller usually handles this.
    )
    created_at: datetime | None
    updated_at: datetime | None

    model_config = {"from_attributes": True}


class FunctionActionResponse(FunctionResponse):
    allowed_actions: list[str] = Field(default_factory=list)


class FunctionDetailResponse(FunctionActionResponse):
    permissions: FunctionPermissionsResponse


class FunctionSummaryResponse(BaseModel):
    """Lean function shape for list responses.

    Omits the heavy `input_schema` / `output_schema` / `config_schema` (full JSON
    schemas derived from the function code) and `code` — fetch those from
    `function.get`.
    """

    model_config = {"from_attributes": True}

    id: UUID
    pod_id: UUID
    user_id: UUID
    name: str
    description: str | None = None
    icon_url: str | None = None
    config: JsonObject | None = None
    type: FunctionType
    status: FunctionStatus
    visibility: str = "POD"
    contacts_invoke: bool = Field(
        default=False, description="Callable from a contact's conversation."
    )
    assistant_invoke: bool = Field(
        default=True,
        description="Offered to the Lemma's assistant and runnable by it.",
    )
    code_path: str | None = None
    revision_hash: str | None = None
    created_at: datetime | None
    updated_at: datetime | None
    allowed_actions: list[str] = Field(default_factory=list)
    # Populated only for `?include=permissions`. None means "not requested"; an
    # empty list means "holds no grants" — a zero-grant workload is the most
    # common reason a fresh pod 403s, so those must be distinguishable. Costs
    # ONE extra query for the whole page, not one per function.
    grants: list[FunctionResourcePermissionResponse] | None = None


class FunctionListResponse(BaseModel):
    """List of functions."""

    items: list[FunctionSummaryResponse]
    limit: int
    next_page_token: str | None = None


class FunctionRevisionResponse(BaseModel):
    """One entry in a function's revision history."""

    id: UUID
    function_id: UUID
    revision_number: int
    revision_hash: str
    label: str | None = None
    created_by: UUID | None = None
    created_at: datetime | None
    is_live: bool = Field(description="True for the revision this function runs.")
    pruned_at: datetime | None = Field(
        default=None,
        description=(
            "Set when retention removed this revision's artifact. The entry "
            "stays in the history, but it can no longer be run or promoted."
        ),
    )
    # Only on the single-revision read: listing never pays the storage round trip.
    code: str | None = None
    input_schema: JsonObject | None = None
    output_schema: JsonObject | None = None
    config_schema: JsonObject | None = None

    model_config = {"from_attributes": True}


#: The largest page this endpoint will serve. `PS-DATA-011` says publish a
#: maximum and refuse a request for more rather than quietly returning fewer.
MAX_REVISION_PAGE_SIZE = 200


class FunctionRevisionListResponse(BaseModel):
    items: list[FunctionRevisionResponse]
    next_page_token: str | None = None


class FunctionRevisionPromoteResponse(BaseModel):
    revision: FunctionRevisionResponse
    schema_changed: bool = Field(
        description=(
            "True when this revision's input/output/config schemas differ from "
            "the ones that were live. The schemas move with the revision, so "
            "agents and workflows bound to the old contract may need updating."
        )
    )


class FunctionRunResponse(BaseModel):
    """Function run response."""

    id: UUID
    function_id: UUID
    revision_hash: str | None = None
    user_id: UUID | None = None
    contact_id: UUID | None = None
    # Optional in the schema, though the server always sends it: an SDK built
    # from this spec must still read runs from a server that predates it.
    actor: str | None = Field(
        default=None,
        description=(
            "Who the run acted for: `user:{id}` for a member, `contact:{id}` "
            "for a contact's call (which runs as the function itself, with no "
            "member), or `anonymous`."
        ),
    )
    input_data: JsonObject | None = None
    output_data: JsonObject | None = None
    status: FunctionRunStatus
    user_email: str | None = None
    job_id: str | None = None
    scheduled_for: datetime | None = Field(
        default=None,
        description="When a delayed run was asked to start (`run_at`).",
    )
    error: str | None = None
    logs: str | None = None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime | None

    model_config = {"from_attributes": True}


class FunctionRunSummaryResponse(BaseModel):
    """Function run summary for list responses."""

    id: UUID
    function_id: UUID
    user_id: UUID | None = None
    contact_id: UUID | None = None
    # Optional in the schema, though the server always sends it: an SDK built
    # from this spec must still read runs from a server that predates it.
    actor: str | None = Field(
        default=None,
        description=(
            "Who the run acted for: `user:{id}` for a member, `contact:{id}` "
            "for a contact's call (which runs as the function itself, with no "
            "member), or `anonymous`."
        ),
    )
    status: FunctionRunStatus
    scheduled_for: datetime | None = Field(
        default=None,
        description="When a delayed run was asked to start (`run_at`).",
    )
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime | None

    model_config = {"from_attributes": True}


class FunctionRunListResponse(BaseModel):
    """List of function runs."""

    items: list[FunctionRunSummaryResponse]
    limit: int
    next_page_token: str | None = None


class FunctionMessageResponse(BaseModel):
    """Simple function action response."""

    message: str


class FunctionContactAccessRequest(BaseModel):
    """Open a function to contacts, or close it."""

    contacts_invoke: bool = Field(
        description=(
            "Let a contact's conversation call this function. It runs as the "
            "function itself, with no member behind it: its own grants, its own "
            "pod, and only the asking contact's rows of contact-owned tables. "
            "The platform puts the contact's `contact_id` in its input, so the "
            "input schema must declare `contact_id`."
        )
    )
