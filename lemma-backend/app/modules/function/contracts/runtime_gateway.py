"""Where a pod's function runtime on this Mac reaches the backend."""

from __future__ import annotations

from app.core.config import settings
from app.modules.function.config import function_settings


def host_runtime_gateway_url() -> str:
    """The backend's loopback address, as a runtime on this Mac reaches it:
    the API base URL its SDK calls, where it fetches artifacts and reports
    terminal states. Workspace needs it too, to keep every other loopback
    port out of a function's reach."""
    configured = function_settings.function_host_runtime_gateway_url or settings.api_url
    return configured.rstrip("/")


__all__ = ["host_runtime_gateway_url"]
