"""Every field the API returns, exported, is one the import accepts.

The normalizers strip what a definition is not; the import refuses a key no
request takes. When the API grew a field neither side knew -- a schedule's
`next_fire_at`, a function's `contacts_invoke` -- export wrote it and import
refused it by name, so a bundle this CLI made could not be imported by it.
These feed each normalizer every property of the response model the SDK reads
the GET into, so the next such field fails here rather than in someone's pod.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from lemma_sdk.openapi_client.models.agent_detail_response import AgentDetailResponse
from lemma_sdk.openapi_client.models.app_detail_response import AppDetailResponse
from lemma_sdk.openapi_client.models.function_detail_response import (
    FunctionDetailResponse,
)
from lemma_sdk.openapi_client.models.schedule_detail_response import (
    ScheduleDetailResponse,
)
from lemma_sdk.openapi_client.models.table_detail_response import TableDetailResponse
from lemma_sdk.openapi_client.models.workflow_detail_response import (
    WorkflowDetailResponse,
)
from lemma_pod_bundle.normalize import (
    _normalize_agent_payload,
    _normalize_app_payload,
    _normalize_function_payload,
    _normalize_schedule_payload,
    _normalize_table_payload,
    _normalize_workflow_payload,
)

from lemma_cli.cli_app.pod_bundle import _validate_payload_fields
from lemma_cli.cli_core.payload import accepted_field_names

CASES: dict[str, tuple[Any, Callable[[dict[str, Any]], dict[str, Any]]]] = {
    "tables": (TableDetailResponse, _normalize_table_payload),
    "functions": (FunctionDetailResponse, _normalize_function_payload),
    "agents": (
        AgentDetailResponse,
        lambda payload: _normalize_agent_payload(payload, pod_id="p1"),
    ),
    "workflows": (WorkflowDetailResponse, _normalize_workflow_payload),
    "schedules": (ScheduleDetailResponse, _normalize_schedule_payload),
    "apps": (AppDetailResponse, _normalize_app_payload),
}

#: Values the API gives these fields, where a placeholder would mean something
#: else: the deprecated account is always null, and the two opt-ins are on.
_REAL_VALUES = {"account_id": None, "contacts_invoke": True, "assistant_invoke": False}


def _every_field(response_model: Any) -> dict[str, Any]:
    names = accepted_field_names(response_model)
    assert names, response_model
    return {name: _REAL_VALUES.get(name, f"value-of-{name}") for name in names}


@pytest.mark.parametrize("resource_type", sorted(CASES))
def test_an_exported_resource_imports_without_unrecognized_fields(resource_type):
    response_model, normalize = CASES[resource_type]

    exported = normalize(_every_field(response_model))
    issues = _validate_payload_fields(resource_type, "thing", exported, "bundle")

    assert [issue.message for issue in issues] == []


def test_an_exported_schedule_is_not_mistaken_for_one_naming_an_account():
    from lemma_cli.cli_app.pod_bundle import _deprecated_schedule_account

    exported = _normalize_schedule_payload(_every_field(ScheduleDetailResponse))

    payload, warning = _deprecated_schedule_account(exported, exported, "thing")

    assert payload is not None and warning is None
