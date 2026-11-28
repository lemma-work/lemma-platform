"""A bundled grant on a resource neither the bundle nor the pod has."""

import json
from pathlib import Path

import pytest

from app.core.authorization.context import ResourceType
from app.modules.pod_bundle.domain.errors import BundleGrantTargetsMissingError
from app.modules.pod_bundle.domain.state import (
    ImportPlan,
    PlanStep,
    StepAction,
    StepKind,
)
from app.modules.pod_bundle.infrastructure.grant_targets import (
    plan_grant_targets,
    refuse_unresolved_grants,
    split_waiting_grants,
)
from app.modules.pod_bundle.infrastructure.grants import GrantInput


class FakeTargets:
    def __init__(self, present):
        self._present = set(present)

    async def exists(self, resource_type, name):
        return (resource_type, name) in self._present


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _grant(resource_type: str, name: str) -> dict[str, object]:
    return {
        "resource_type": resource_type,
        "resource_name": name,
        "permission_ids": ["datastore.table.read"],
    }


async def test_missing_tables_wait_and_missing_functions_refuse(tmp_path):
    root = tmp_path / "bundle"
    _write(
        root / "functions" / "score" / "score.json",
        {
            "name": "score",
            "permissions": {
                "grants": [
                    _grant("datastore_table", "elsewhere"),
                    _grant("datastore_table", "here"),
                    _grant("datastore_table", "bundled"),
                    _grant("function", "nowhere"),
                ]
            },
        },
    )
    steps = [
        PlanStep(
            index=0, kind=StepKind.TABLE, name="bundled", action=StepAction.CREATE
        ),
        PlanStep(
            index=1,
            kind=StepKind.FUNCTION_GRANTS,
            name="score",
            action=StepAction.CREATE,
        ),
    ]
    targets = FakeTargets({(ResourceType.DATASTORE_TABLE, "here")})

    warnings = await plan_grant_targets(root, steps, targets)

    assert steps[1].detail["waiting"] == ["datastore_table 'elsewhere'"]
    assert steps[1].detail["unresolved"] == ["function 'nowhere'"]
    assert len(warnings) == 2
    with pytest.raises(BundleGrantTargetsMissingError) as refused:
        refuse_unresolved_grants(ImportPlan(format_version=2, steps=steps))
    assert "function 'nowhere'" in refused.value.message


async def test_only_grants_on_absent_tables_are_held():
    ready, waiting = await split_waiting_grants(
        FakeTargets({(ResourceType.DATASTORE_TABLE, "here")}),
        [
            GrantInput(ResourceType.DATASTORE_TABLE, "here", ["datastore.table.read"]),
            GrantInput(ResourceType.DATASTORE_TABLE, "later", ["datastore.table.read"]),
            GrantInput(ResourceType.FUNCTION, "score", ["function.execute"]),
        ],
    )
    assert [g.resource_name for g in ready] == ["here", "score"]
    assert [g.resource_name for g in waiting] == ["later"]
