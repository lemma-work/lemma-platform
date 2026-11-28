"""Planning an upgrade against a fake install record."""

import json
from pathlib import Path

from app.modules.pod_bundle.domain.install_parts import (
    PartOrigin,
    RecordedPart,
    content_hash,
)
from app.modules.pod_bundle.domain.state import (
    PlanStep,
    StepAction,
    StepKind,
    StepStatus,
)
from app.modules.pod_bundle.infrastructure.install_planning import (
    EDITED_KEPT,
    plan_upgrade,
)
from app.modules.pod_bundle.infrastructure.part_fingerprints import Fingerprint
from app.modules.pod_bundle.infrastructure.plan_builder import PlanBuilder
from app.modules.pod_bundle.tests.unit.test_plan_builder import FakeExisting

V1 = content_hash({"v": 1})
V2 = content_hash({"v": 2})


class FakeInstalls:
    def __init__(self, parts, *, current, held=None):
        self._parts = parts
        self._current = current
        self._held = held or {}

    async def recorded(self, bundle_key):
        return self._parts if bundle_key == "shop" else None

    async def current(self, kind, name):
        found = self._current.get((kind, name))
        return Fingerprint(resource_id=None, content_hash=found) if found else None

    async def held_elsewhere(self, bundle_key, kind, name):
        return self._held.get((kind, name), [])


def _created(kind, name, hash_=V1):
    return RecordedPart(kind, name, PartOrigin.CREATED, hash_)


def _kept(kind, name):
    return PlanStep(
        index=0, kind=kind, name=name, action=StepAction.SKIP, status=StepStatus.SKIPPED
    )


async def test_an_owned_unchanged_function_is_rewritten_and_an_edited_one_kept():
    steps = [_kept(StepKind.FUNCTION, "score"), _kept(StepKind.FUNCTION, "tidy")]
    installs = FakeInstalls(
        [_created(StepKind.FUNCTION, "score"), _created(StepKind.FUNCTION, "tidy")],
        current={(StepKind.FUNCTION, "score"): V1, (StepKind.FUNCTION, "tidy"): V2},
    )

    upgrade = await plan_upgrade("shop", steps, installs)

    assert upgrade.upgrade
    assert steps[0].action is StepAction.UPDATE
    assert steps[0].status is StepStatus.PENDING
    assert steps[1].action is StepAction.SKIP
    assert steps[1].error == EDITED_KEPT
    assert any("'tidy'" in warning for warning in upgrade.warnings)


async def test_a_dropped_part_is_deleted_only_when_owned_unchanged_and_unshared():
    installs = FakeInstalls(
        [
            _created(StepKind.FUNCTION, "gone"),
            _created(StepKind.AGENT, "edited"),
            _created(StepKind.WORKFLOW, "shared"),
            RecordedPart(StepKind.TABLE, "theirs", PartOrigin.ADOPTED, V1),
            _created(StepKind.TABLE, "orders"),
        ],
        current={
            (StepKind.FUNCTION, "gone"): V1,
            (StepKind.AGENT, "edited"): V2,
            (StepKind.WORKFLOW, "shared"): V1,
            (StepKind.TABLE, "theirs"): V1,
            (StepKind.TABLE, "orders"): V1,
        },
        held={(StepKind.WORKFLOW, "shared"): ["crm"]},
    )

    upgrade = await plan_upgrade("shop", [], installs)

    assert [(s.kind, s.name, s.action) for s in upgrade.removals] == [
        (StepKind.FUNCTION, "gone", StepAction.DELETE),
        (StepKind.TABLE, "orders", StepAction.DELETE),
    ]
    assert upgrade.removals[1].detail["drops_rows_only_if_confirmed"] is True
    assert sorted(upgrade.released) == [
        "AGENT:edited",
        "TABLE:theirs",
        "WORKFLOW:shared",
    ]


async def test_an_import_of_a_bundle_not_installed_is_not_an_upgrade():
    steps = [_kept(StepKind.FUNCTION, "score")]
    upgrade = await plan_upgrade("other", steps, FakeInstalls([], current={}))
    assert not upgrade.upgrade
    assert steps[0].action is StepAction.SKIP


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


async def test_the_plan_rewrites_an_owned_function_with_its_grants(tmp_path):
    root = tmp_path / "bundle"
    _write(root / "pod.json", {"name": "Shop", "format_version": 2, "version": "2"})
    _write(
        root / "functions" / "score" / "score.json",
        {
            "name": "score",
            "code": "def run(): pass",
            "permissions": {"grants": []},
        },
    )
    installs = FakeInstalls(
        [_created(StepKind.FUNCTION, "score"), _created(StepKind.FUNCTION, "old")],
        current={(StepKind.FUNCTION, "score"): V1, (StepKind.FUNCTION, "old"): V1},
    )

    plan = await PlanBuilder(
        FakeExisting(functions={"score", "old"}), installs=installs
    ).build_plan(bundle_root=root)

    actions = {(s.kind, s.name): s.action for s in plan.steps}
    assert plan.bundle_key == "shop" and plan.upgrade
    assert plan.bundle_version == "2"
    assert actions[(StepKind.FUNCTION, "score")] is StepAction.UPDATE
    assert actions[(StepKind.FUNCTION_GRANTS, "score")] is StepAction.CREATE
    assert actions[(StepKind.FUNCTION, "old")] is StepAction.DELETE
    assert plan.not_updated == []
