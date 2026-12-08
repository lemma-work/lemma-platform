"""Where a pod's function runtime reaches the backend.

On the Mac it is a process beside the backend and reaches it on loopback; in
a sandbox, by whatever name the fabric gives the host. Chosen by the one
setting that says where functions run (``FUNCTION_RUNTIME_TARGET``).
"""

from __future__ import annotations

import pytest

from app.core.config import settings
from app.modules.function.application import function_runtime_invoker
from app.modules.function.config import function_settings
from app.modules.workspace.config import workspace_settings


def test_a_runtime_on_the_mac_reaches_the_backend_on_loopback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        function_settings,
        "function_host_runtime_gateway_url",
        "http://127.0.0.1:8711/",
    )
    monkeypatch.setattr(
        function_settings,
        "function_runtime_gateway_url",
        "http://host.lemma.internal:8711",
    )

    monkeypatch.setattr(workspace_settings, "function_runtime_target", "host")
    assert function_runtime_invoker.runtime_gateway_url() == "http://127.0.0.1:8711"
    monkeypatch.setattr(workspace_settings, "function_runtime_target", "sandbox")
    assert (
        function_runtime_invoker.runtime_gateway_url()
        == "http://host.lemma.internal:8711"
    )
    monkeypatch.setattr(function_settings, "function_runtime_gateway_url", None)
    assert function_runtime_invoker.runtime_gateway_url() == settings.api_url.rstrip(
        "/"
    )
