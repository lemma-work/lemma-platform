"""``run_at``: the bounds a delayed run is held to before it is written."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.modules.function.api.schemas.function_schemas import ExecuteFunctionRequest
from app.modules.function.config import function_settings
from app.modules.function.domain.errors import FunctionDomainError
from app.modules.function.services.delayed_runs import (
    DelayedStart,
    checked_run_at,
    start_deadline,
)

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)
WEEK = 7 * 86_400


def test_a_run_at_within_the_bounds_is_kept_in_utc() -> None:
    later = datetime(2026, 12, 3, 15, 0, tzinfo=timezone(timedelta(hours=5)))
    assert checked_run_at(later, now=NOW, horizon_seconds=WEEK) == datetime(
        2026, 12, 3, 10, 0, tzinfo=timezone.utc
    )


def test_too_soon_and_too_far_each_say_which(monkeypatch) -> None:
    monkeypatch.setattr(function_settings, "function_delayed_run_min_lead_seconds", 10)
    with pytest.raises(FunctionDomainError) as soon:
        checked_run_at(NOW + timedelta(seconds=9), now=NOW, horizon_seconds=WEEK)
    assert (soon.value.code, soon.value.status_code) == ("RUN_AT_TOO_SOON", 422)
    with pytest.raises(FunctionDomainError) as past:
        checked_run_at(NOW - timedelta(hours=1), now=NOW, horizon_seconds=WEEK)
    assert past.value.code == "RUN_AT_TOO_SOON"
    with pytest.raises(FunctionDomainError) as far:
        checked_run_at(NOW + timedelta(days=8), now=NOW, horizon_seconds=WEEK)
    assert (far.value.code, far.value.status_code) == ("RUN_AT_TOO_FAR", 422)
    assert "7 days" in far.value.message
    assert checked_run_at(NOW + timedelta(days=7), now=NOW, horizon_seconds=WEEK)


def test_the_start_window_counts_from_run_at() -> None:
    later = NOW + timedelta(hours=3)
    delayed = DelayedStart(run_at=later, max_pending=200)
    assert start_deadline(delayed, window_seconds=1800) == later + timedelta(
        seconds=1800
    )
    soon = start_deadline(None, window_seconds=60)
    assert timedelta(0) < soon - datetime.now(timezone.utc) <= timedelta(seconds=60)


def test_a_request_needs_run_at_with_a_timezone() -> None:
    assert ExecuteFunctionRequest.model_validate(
        {"run_at": "2026-12-03T10:00:00Z"}
    ).run_at == datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
    with pytest.raises(ValidationError, match="timezone"):
        ExecuteFunctionRequest.model_validate({"run_at": "2026-12-03T10:00:00"})
