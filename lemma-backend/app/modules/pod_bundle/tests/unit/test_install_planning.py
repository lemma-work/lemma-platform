"""Planning an upgrade against a fake install record."""

import json
from pathlib import Path
from uuid import uuid4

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
    EDITED_SINCE_INSTALL,
    plan_upgrade,
)
from app.modules.pod_bundle.infrastructure.part_fingerprints import Fingerprint
from app.modules.pod_bundle.infrastructure.plan_builder import PlanBuilder
from app.modules.pod_bundle.tests.unit.test_plan_builder import FakeExisting

V1 = content_hash({"v": 1})
V2 = content_hash({"v": 2})


class FakeInstalls:
    def __init__(self, parts, *, current, held=None, ids=None):
        self._parts = parts
        self._current = current
        self._held = held or {}
        self._ids = ids or {}

    async def recorded(self, bundle_key):
        return self._parts if bundle_key == "shop" else None

    async def current(self, kind, name):
        found = self._current.get((kind, name))
        if not found:
            return None
        return Fingerprint(resource_id=self._ids.get((kind, name)), content_hash=found)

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


async def test_an_owned_table_edited_since_install_is_marked_on_its_update():
    """The bundle's new columns still land, but the record must not take the
    user's own column in as the bundle's: the step says it was edited."""
    steps = [
        PlanStep(index=0, kind=StepKind.TABLE, name="orders", action=StepAction.UPDATE),
        PlanStep(index=1, kind=StepKind.TABLE, name="items", action=StepAction.UPDATE),
    ]
    installs = FakeInstalls(
        [_created(StepKind.TABLE, "orders"), _created(StepKind.TABLE, "items")],
        current={(StepKind.TABLE, "orders"): V2, (StepKind.TABLE, "items"): V1},
    )

    await plan_upgrade("shop", steps, installs)

    assert steps[0].detail.get(EDITED_SINCE_INSTALL) is True
    assert EDITED_SINCE_INSTALL not in steps[1].detail


async def test_a_delete_step_carries_what_the_install_recorded():
    part_id = uuid4()
    installs = FakeInstalls(
        [RecordedPart(StepKind.FUNCTION, "gone", PartOrigin.CREATED, V1, part_id)],
        current={(StepKind.FUNCTION, "gone"): V1},
        ids={(StepKind.FUNCTION, "gone"): part_id},
    )

    upgrade = await plan_upgrade("shop", [], installs)

    [step] = upgrade.removals
    assert step.detail["content_hash"] == V1
    assert step.detail["resource_id"] == str(part_id)


async def test_a_dropped_part_made_again_under_its_name_is_released_not_deleted():
    installs = FakeInstalls(
        [RecordedPart(StepKind.FUNCTION, "gone", PartOrigin.CREATED, V1, uuid4())],
        current={(StepKind.FUNCTION, "gone"): V1},
        ids={(StepKind.FUNCTION, "gone"): uuid4()},
    )

    upgrade = await plan_upgrade("shop", [], installs)

    assert upgrade.removals == []
    assert upgrade.released == ["FUNCTION:gone"]


async def test_a_surface_recorded_by_its_resolved_name_is_not_dropped():
    """The record names a surface by the name it lives under; its step, by
    its directory. Matched by the former, it is still in the bundle."""
    step = PlanStep(
        index=0,
        kind=StepKind.SURFACE,
        name="inbox",
        action=StepAction.SKIP,
        status=StepStatus.SKIPPED,
        detail={"surface_name": "support"},
    )
    installs = FakeInstalls(
        [_created(StepKind.SURFACE, "support")],
        current={(StepKind.SURFACE, "support"): V1},
    )

    upgrade = await plan_upgrade("shop", [step], installs)

    assert upgrade.removals == [] and upgrade.released == []
