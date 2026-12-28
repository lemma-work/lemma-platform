"""Where a pod's function runtime runs: the one place that decides.

Everything that differs between the two -- which sandbox row a pod's runtime
is, the profile its lease carries, which platform its dependencies are built
for, the address it reaches the backend at -- reads ``function_runtime_target``
and nothing else, so the Linux-sandbox switch on Desktop has exactly one
setting to write (``FUNCTION_RUNTIME_TARGET``).

Read per call rather than cached: a setting object is cheap to read, and a
test that flips it must not be defeated by a value captured at import.
"""

from __future__ import annotations

import sys
from enum import StrEnum

from sandbox_runtime.protocol import SandboxProfileRef

from app.modules.identity.contracts.installation import is_desktop_installation
from app.modules.workspace.config import workspace_settings


class FunctionRuntimeTarget(StrEnum):
    #: The configured provider's FUNCTION sandbox: a container or E2B, or on
    #: Desktop the Linux VM.
    SANDBOX = "sandbox"
    #: A process on this Mac under its own Seatbelt profile.
    HOST = "host"


#: Suffix on the function profile when the runtime is on the host. The lease
#: and the endpoint cache key on the profile, so an endpoint leased from one
#: fabric is never served for the other after the switch moves.
_HOST_PROFILE_SUFFIX = "-host"


def function_runtime_target(*, platform: str | None = None) -> FunctionRuntimeTarget:
    """``platform`` is this machine's (``sys.platform``) unless a test names one."""
    configured = workspace_settings.function_runtime_target
    if configured == "host":
        return FunctionRuntimeTarget.HOST
    if configured == "sandbox":
        return FunctionRuntimeTarget.SANDBOX
    if is_desktop_installation() and (platform or sys.platform) == "darwin":
        return FunctionRuntimeTarget.HOST
    return FunctionRuntimeTarget.SANDBOX


def functions_run_on_host() -> bool:
    return function_runtime_target() is FunctionRuntimeTarget.HOST


def function_runtime_profile() -> SandboxProfileRef:
    """The profile a pod's function runtime lease must carry, for this target."""
    name = workspace_settings.function_profile_name
    if functions_run_on_host():
        name = f"{name}{_HOST_PROFILE_SUFFIX}"
    return SandboxProfileRef(
        name=name,
        digest=workspace_settings.function_profile_digest,
    )
