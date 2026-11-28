"""A workflow failure's type reaches the schedule run, so the breaker can pass over it."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.modules.function.contracts.failure_types import CAPACITY_FAILURE
from app.modules.schedule.work.outcome import workflow_outcome
from app.modules.workflow.contracts.run_work import WorkflowRunFinished

pytestmark = pytest.mark.unit


def _finished(status: str, error_type: str | None = None) -> WorkflowRunFinished:
    return WorkflowRunFinished(
        run_id=uuid4(),
        pod_id=uuid4(),
        flow_id=uuid4(),
        status=status,
        error_type=error_type,
    )


def test_a_schedule_records_the_workflow_failure_type():
    assert (
        workflow_outcome(_finished("FAILED", CAPACITY_FAILURE)).error_type
        == CAPACITY_FAILURE
    )
    assert workflow_outcome(_finished("FAILED")).error_type == "WorkflowRunFailed"


def test_a_completed_run_records_no_failure_type():
    outcome = workflow_outcome(_finished("COMPLETED", CAPACITY_FAILURE))
    assert outcome.error_type is None
    assert outcome.target_kind == "WORKFLOW"
