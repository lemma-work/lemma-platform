"""Capacity retries back off by doubling, spread out so a burst does not return as one."""

from __future__ import annotations

import random

import pytest

from app.modules.schedule.config import schedule_settings
from app.modules.schedule.services.capacity_retry import (
    CAPACITY_RETRY_JITTER,
    capacity_retry_delay,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("retries", [0, 1, 2])
def test_a_retry_never_comes_back_before_its_doubled_base(retries: int):
    rng = random.Random(7)
    floor = schedule_settings.schedule_capacity_retry_base_seconds * 2**retries
    for _ in range(200):
        seconds = capacity_retry_delay(retries, rng=rng).total_seconds()
        assert floor <= seconds <= floor * (1 + CAPACITY_RETRY_JITTER)


def test_retries_failed_by_one_burst_do_not_all_return_together():
    rng = random.Random(11)
    delays = {capacity_retry_delay(0, rng=rng).total_seconds() for _ in range(20)}
    assert len(delays) == 20
