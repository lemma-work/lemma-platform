"""Builds the provider that runs pods' function runtimes on this Mac.

Configuration only: which interpreter, which runtime code, where each pod's
folder goes and whether Seatbelt confines it. The host pack sets all four
(desktop/locald/src/native_host_pack/build.rs); development and tests leave
them unset and get this backend's own interpreter and source.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from app.modules.function.contracts.runtime_gateway import host_runtime_gateway_url
from app.modules.workspace.config import workspace_settings
from app.modules.workspace.providers.host_function import HostFunctionProvider
from app.modules.workspace.providers.host_function_launch import (
    HostFunctionLaunchConfig,
)
from app.modules.workspace.providers.lemma_listeners import (
    agent_browser_ports,
    loopback_port,
)


def host_function_launch_config() -> HostFunctionLaunchConfig:
    settings = workspace_settings
    return HostFunctionLaunchConfig(
        python=Path(settings.host_function_python or sys.executable),
        runtime_path=(
            Path(settings.host_function_runtime_path)
            if settings.host_function_runtime_path
            else None
        ),
        root=Path(
            settings.host_function_root
            or Path(tempfile.gettempdir()) / "lemma-host-functions"
        ),
        confinement=settings.host_function_confinement,
        # A function reaches the backend on this Mac's loopback and nothing
        # else there: not the agent's browser, not locald, not the person's
        # own servers. See host_function_sandbox.sb.
        gateway_ports=tuple(
            port
            for port in (loopback_port(host_runtime_gateway_url()),)
            if port is not None
        ),
        refused_ports=agent_browser_ports,
    )


def build_host_function_provider() -> HostFunctionProvider:
    return HostFunctionProvider(host_function_launch_config())
