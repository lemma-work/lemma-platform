"""Where a pod's function runtime runs, for the function module.

See ``services/function_runtime_target``: the artifact builder, the gateway
address and the runtime lease all follow the same one setting.
"""

from __future__ import annotations

from app.modules.workspace.services.function_runtime_target import (
    FunctionRuntimeTarget,
    function_runtime_profile,
    function_runtime_target,
    functions_run_on_host,
)

__all__ = [
    "FunctionRuntimeTarget",
    "function_runtime_profile",
    "function_runtime_target",
    "functions_run_on_host",
]
