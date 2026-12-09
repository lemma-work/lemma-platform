"""A workflow failure's type reaches the schedule run, so the breaker can pass over it."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.modules.function.contracts.failure_types import (
    CAPACITY_FAILURE,
    CAPACITY_FAILURE_MESSAGE,
)
from app.modules.schedule.work.outcome import workflow_outcome
from app.modules.workflow.contracts.run_work import WorkflowRunFinished
from app.modules.workflow.domain.run import WorkflowRunEntity
from app.modules.workflow.execution.run_publication import run_failure_type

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


def _workflow_run(*node_ids: str) -> WorkflowRunEntity:
    """A run that executed ``node_ids`` in order, the last one failing for capacity."""
    run = WorkflowRunEntity.create(
        flow_id=uuid4(), pod_id=uuid4(), user_id=uuid4(), entry_node_id=node_ids[0]
    )
    for node_id in node_ids[:-1]:
        run.complete_step(run.begin_step(node_id), {"sent": True})
    run.begin_step(node_ids[-1])
    run.fail(CAPACITY_FAILURE_MESSAGE, node_id=node_ids[-1])
    return run


def test_an_overloaded_first_step_is_a_capacity_failure():
    assert run_failure_type(_workflow_run("charge")) == CAPACITY_FAILURE


def test_an_overload_after_a_step_ran_is_an_ordinary_failure():
    # Step one sent an email; retrying the whole run would send it again.
    run = _workflow_run("send_email", "charge")
    assert run_failure_type(run) is None
    assert (
        workflow_outcome(_finished("FAILED", run_failure_type(run))).error_type
        == "WorkflowRunFailed"
    )
