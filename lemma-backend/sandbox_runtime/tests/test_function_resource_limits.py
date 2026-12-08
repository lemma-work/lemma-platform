"""The per-process bounds the host function provider asks the runtime for.

In a subprocess: lowering a limit is one-way, and this test's own process
must keep its own.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

_PROBE = """
import json, resource
from sandbox_runtime.function.runner import apply_resource_limits
apply_resource_limits()
print(json.dumps({
    "core": resource.getrlimit(resource.RLIMIT_CORE),
    "nofile": resource.getrlimit(resource.RLIMIT_NOFILE),
    "fsize": resource.getrlimit(resource.RLIMIT_FSIZE),
}))
"""


def _limits(env: dict[str, str]) -> dict[str, list[int]]:
    completed = subprocess.run(
        [sys.executable, "-c", _PROBE],
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return json.loads(completed.stdout)


def test_the_runtime_lowers_what_the_host_asks_for() -> None:
    limits = _limits(
        {
            **os.environ,
            "LEMMA_FUNCTION_RLIMIT_NOFILE": "256",
            "LEMMA_FUNCTION_RLIMIT_FSIZE": "4096",
        }
    )

    assert limits["core"] == [0, 0]
    assert limits["nofile"] == [256, 256]
    assert limits["fsize"] == [4096, 4096]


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
