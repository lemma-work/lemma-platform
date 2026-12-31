"""Workflow run waits: the single source of truth for what a run waits on."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.domain.aggregate import AggregateRoot


class WorkflowRunWaitType(str, Enum):
    HUMAN = "HUMAN"
    AGENT = "AGENT"
    FUNCTION = "FUNCTION"
    TIME = "TIME"
    DECISION = "DECISION"
    # Waiting for the workflow's max_concurrent_runs to allow another run in.
    QUEUED = "QUEUED"


def wait_expire_key(wait_id: UUID) -> str:
    """The dedup key of a wait's ``workflow.wait_expire`` item.

    Named here so the item can be written with the wait and dropped when the
    wait resolves, from either side of the execution package.
    """
    return f"workflow-expire:{wait_id}"


class WorkflowRunWaitStatus(str, Enum):
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class WaitRequest(BaseModel):
    """Explicit wait description returned by a suspending executor.

    External refs (agent conversation id, function run id, timer id, the id a
    pending decision is asked under) live here and on the wait row — never in
    the run context.
    """

    wait_type: WorkflowRunWaitType
    external_ref: str | None = None
    assigned_pod_member_id: UUID | None = None
    #: Instead of a member: whoever holds this role in the pod, by name.
    assigned_role: str | None = None
    scheduled_at: datetime | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class WorkflowRunWaitEntity(AggregateRoot):
    """A queryable wait owned by a workflow run."""

    run_id: UUID
    flow_id: UUID
    pod_id: UUID
    node_id: str
    wait_type: WorkflowRunWaitType
    status: WorkflowRunWaitStatus = WorkflowRunWaitStatus.ACTIVE

    assigned_pod_member_id: UUID | None = None
    #: Instead of a member: whoever holds this role in the pod, by name.
    assigned_role: str | None = None
    external_ref: str | None = None
    scheduled_at: datetime | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    completed_at: datetime | None = None

    @property
    def is_assigned(self) -> bool:
        """Whether somebody in particular was asked, rather than anyone."""
        return self.assigned_pod_member_id is not None or self.assigned_role is not None

    def complete(self, payload: dict[str, Any] | None = None) -> None:
        self.status = WorkflowRunWaitStatus.COMPLETED
        self.payload = payload or self.payload
        self.completed_at = datetime.now(timezone.utc)

    def fail(self, payload: dict[str, Any] | None = None) -> None:
        self.status = WorkflowRunWaitStatus.FAILED
        self.payload = payload or self.payload
        self.completed_at = datetime.now(timezone.utc)

    def cancel(self) -> None:
        self.status = WorkflowRunWaitStatus.CANCELLED
        self.completed_at = datetime.now(timezone.utc)
