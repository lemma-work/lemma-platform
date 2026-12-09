"""A never-started run's error is recognisable as a capacity failure, and nothing else is."""

from __future__ import annotations

import pytest

from app.modules.function.application.dispatch_failures import (
    RUNTIME_NEVER_STARTED_ERROR,
    runtime_error_message,
)
from app.modules.function.contracts.failure_types import (
    CAPACITY_FAILURE,
    failure_type_of,
)
from app.modules.workflow.domain.run import summarize_error

pytestmark = pytest.mark.unit


def test_the_never_started_message_reads_back_as_capacity():
    message = runtime_error_message(RUNTIME_NEVER_STARTED_ERROR, "")

    assert failure_type_of(message) == CAPACITY_FAILURE
    # As a workflow stores it: whitespace collapsed.
    assert failure_type_of(summarize_error(message)) == CAPACITY_FAILURE


@pytest.mark.parametrize(
    "error",
    [
        None,
        "",
        "Function execution timed out (deadline exceeded)",
        runtime_error_message("ValueError", "Function never started: lies"),
    ],
)
def test_other_failures_have_no_type(error):
    assert failure_type_of(error) is None
