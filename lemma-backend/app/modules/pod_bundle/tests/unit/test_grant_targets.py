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
)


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


async def test_missing_tables_and_functions_refuse(tmp_path):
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

    # "here" is in the pod and "bundled" in the bundle; the rest refuse.
    assert steps[1].detail["unresolved"] == [
        "datastore_table 'elsewhere'",
        "function 'nowhere'",
    ]
    assert "waiting" not in steps[1].detail
    assert len(warnings) == 1
    with pytest.raises(BundleGrantTargetsMissingError) as refused:
        refuse_unresolved_grants(ImportPlan(format_version=2, steps=steps))
    assert "datastore_table 'elsewhere'" in refused.value.message
    assert "function 'nowhere'" in refused.value.message
