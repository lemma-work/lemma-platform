"""The per-process bounds the host function provider asks the runtime for.

In a subprocess: lowering a limit is one-way, and this test's own process
must keep its own.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys

_PROBE = """
import json, resource
from sandbox_runtime.function.runner import apply_resource_limits
{before}
apply_resource_limits()
print(json.dumps({
    "core": resource.getrlimit(resource.RLIMIT_CORE),
    "nofile": resource.getrlimit(resource.RLIMIT_NOFILE),
    "fsize": resource.getrlimit(resource.RLIMIT_FSIZE),
}))
"""


def _limits(env: dict[str, str], *, before: str = "") -> dict[str, list[int]]:
    completed = subprocess.run(
        [sys.executable, "-c", _PROBE.replace("{before}", before)],
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return json.loads(completed.stdout)


def _lowered(inherited: tuple[int, int], wanted: int) -> list[int]:
    """What lowering ``inherited`` to ``wanted`` leaves: never raised, so a
    limit this test inherits below ``wanted`` is the one kept."""
    import resource

    def bound(value: int) -> float:
        return math.inf if value == resource.RLIM_INFINITY else value

    soft, hard = inherited
    ceiling = min(bound(hard), wanted)
    return [int(min(bound(soft), ceiling)), int(ceiling)]


def test_the_runtime_lowers_what_the_host_asks_for() -> None:
    import resource

    limits = _limits(
        {
            **os.environ,
            "LEMMA_FUNCTION_RLIMIT_NOFILE": "256",
            "LEMMA_FUNCTION_RLIMIT_FSIZE": "4096",
        }
    )

    assert limits["core"] == [0, 0]
    assert limits["nofile"] == _lowered(resource.getrlimit(resource.RLIMIT_NOFILE), 256)
    assert limits["fsize"] == _lowered(resource.getrlimit(resource.RLIMIT_FSIZE), 4096)


def test_a_limit_already_lower_than_asked_is_kept() -> None:
    """A soft limit inherited below the one asked for stays where it was."""
    import resource

    _, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    # 128 unless the inherited hard limit is lower; setrlimit refuses a soft
    # limit above it.
    soft = 128 if hard == resource.RLIM_INFINITY else min(128, hard)
    limits = _limits(
        {**os.environ, "LEMMA_FUNCTION_RLIMIT_NOFILE": "256"},
        before=(
            f"resource.setrlimit(resource.RLIMIT_NOFILE, "
            f"({soft}, resource.getrlimit(resource.RLIMIT_NOFILE)[1]))"
        ),
    )

    assert limits["nofile"] == _lowered((soft, hard), 256)
    assert limits["nofile"][0] == soft


def test_a_sandbox_that_asks_for_nothing_keeps_its_limits() -> None:
    """A container or E2B sandbox is bounded by its fabric and sets none."""
    import resource

    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("LEMMA_FUNCTION_RLIMIT_")
    }
    limits = _limits(env)

    assert limits["nofile"] == list(resource.getrlimit(resource.RLIMIT_NOFILE))
    assert limits["fsize"] == list(resource.getrlimit(resource.RLIMIT_FSIZE))
