"""Carrying out an upgrade's DELETE step, and recording what an import did."""

from uuid import uuid4

import pytest

from app.core.domain.errors import DomainError
from app.modules.pod_bundle.domain.errors import PartKeptError
from app.modules.pod_bundle.domain.install_parts import (
    PartOrigin,
    RecordedPart,
    content_hash,
)
from app.modules.pod_bundle.domain.state import (
    ImportPlan,
    PlanStep,
    StepAction,
    StepKind,
    StepStatus,
)
from app.modules.pod_bundle.infrastructure.install_planning import (
    EDITED_SINCE_INSTALL,
)
from app.modules.pod_bundle.infrastructure.install_record import (
    CHANGED_SINCE_PLAN,
    TABLE_DETACHED,
    apply_removal,
    record_plan,
)
from app.modules.pod_bundle.infrastructure.part_fingerprints import Fingerprint

V1 = content_hash({"v": 1})
V2 = content_hash({"v": 2})
PART_ID = uuid4()


class FakeRemover:
    def __init__(self, error=None, *, current=V1, resource_id=PART_ID):
        self.removed = []
        self._error = error
        self._current = current
        self._resource_id = resource_id

    async def current(self, kind, name):
        if self._current is None:
            return None
        return Fingerprint(resource_id=self._resource_id, content_hash=self._current)

    async def remove(self, kind, name):
        if self._error is not None:
            raise self._error
        self.removed.append((kind, name))


def _delete(kind, name, *, hash_=V1, resource_id=PART_ID):
    return PlanStep(
        index=0,
        kind=kind,
        name=name,
        action=StepAction.DELETE,
        detail={"content_hash": hash_, "resource_id": str(resource_id)},
    )


async def test_a_table_is_detached_unless_the_apply_confirmed_losing_its_rows():
    remover = FakeRemover()
    step = _delete(StepKind.TABLE, "orders")
    with pytest.raises(PartKeptError, match=TABLE_DETACHED):
        await apply_removal(step, remover=remover, drop_data=False)
    assert remover.removed == []
    assert step.detail["detached"] is True

    await apply_removal(
        _delete(StepKind.TABLE, "orders"), remover=remover, drop_data=True
    )
    assert remover.removed == [(StepKind.TABLE, "orders")]


async def test_a_part_already_gone_counts_as_removed():
    gone = FakeRemover(current=None)
    await apply_removal(_delete(StepKind.FUNCTION, "f"), remover=gone, drop_data=False)
    assert gone.removed == []

    missing = FakeRemover(DomainError("not found", code="X", status_code=404))
    await apply_removal(
        _delete(StepKind.FUNCTION, "f"), remover=missing, drop_data=False
    )

    refused = FakeRemover(DomainError("no", code="Y", status_code=403))
    with pytest.raises(DomainError):
        await apply_removal(
            _delete(StepKind.FUNCTION, "f"), remover=refused, drop_data=False
        )


async def test_a_part_changed_after_the_plan_is_kept_not_removed():
    """The plan was made on the part as it was; an edit since, or another part
    made under the same name, is nobody's to delete unseen."""
    edited = FakeRemover(current=V2)
    with pytest.raises(PartKeptError, match=CHANGED_SINCE_PLAN):
        await apply_removal(
            _delete(StepKind.FUNCTION, "f"), remover=edited, drop_data=True
        )
    assert edited.removed == []

    remade = FakeRemover(resource_id=uuid4())
    with pytest.raises(PartKeptError, match=CHANGED_SINCE_PLAN):
        await apply_removal(
            _delete(StepKind.TABLE, "orders"), remover=remade, drop_data=True
        )
    assert remade.removed == []

    # A plan without a recorded fingerprint (made before it carried one)
    # cannot show the part is unchanged, so it removes nothing.
    unknown = FakeRemover()
    with pytest.raises(PartKeptError):
        await apply_removal(
            PlanStep(index=0, kind=StepKind.AGENT, name="a", action=StepAction.DELETE),
            remover=unknown,
            drop_data=True,
        )
    assert unknown.removed == []


class FakeStore:
    def __init__(self, recorded):
        self._recorded = recorded
        self.versions = []
        self.writes = {}
        self.forgotten = []

    async def recorded(self, bundle_key):
        return self._recorded

    async def ensure_install(self, bundle_key, *, version, digest, installed_by):
        self.versions.append((version, digest))
        return uuid4()

    async def record_part(self, install_id, write):
        self.writes[(write.kind, write.name)] = write

    async def forget_part(self, install_id, kind, name):
        self.forgotten.append((kind, name))


class FakeFingerprints:
    async def current(self, kind, name):
        return Fingerprint(resource_id=PART_ID, content_hash=V2)


def _step(kind, name, action, status, **detail):
    return PlanStep(
        index=0, kind=kind, name=name, action=action, status=status, detail=detail
    )


def _plan(steps):
    return ImportPlan(
        format_version=1,
        bundle_name="Shop",
        steps=steps,
        bundle_key="shop",
        bundle_version="2.0.0",
        upgrade=True,
    )


async def test_a_rewritten_part_keeps_the_origin_its_install_recorded():
    """A part the pod had stays adopted however much the import rewrote it;
    only one the bundle made, now or earlier, is the bundle's."""
    store = FakeStore(
        [
            RecordedPart(StepKind.FUNCTION, "ours", PartOrigin.CREATED, V1),
            RecordedPart(StepKind.TABLE, "theirs", PartOrigin.ADOPTED, V1),
        ]
    )
    done = StepStatus.DONE
    plan = _plan(
        [
            _step(StepKind.FUNCTION, "ours", StepAction.UPDATE, done),
            _step(StepKind.TABLE, "theirs", StepAction.UPDATE, done),
            _step(StepKind.AGENT, "unrecorded", StepAction.UPDATE, done),
            _step(StepKind.WORKFLOW, "new", StepAction.CREATE, done),
        ]
    )

    await record_plan(store, FakeFingerprints(), plan, user_id=uuid4(), digest="d")

    origins = {key[1]: write.origin for key, write in store.writes.items()}
    assert origins == {
        "ours": PartOrigin.CREATED,
        "theirs": PartOrigin.ADOPTED,
        "unrecorded": PartOrigin.ADOPTED,
        "new": PartOrigin.CREATED,
    }
    assert store.versions == [("2.0.0", "d")]


async def test_an_edited_owned_table_keeps_the_fingerprint_the_bundle_installed():
    store = FakeStore([RecordedPart(StepKind.TABLE, "orders", PartOrigin.CREATED, V1)])
    plan = _plan(
        [
            _step(
                StepKind.TABLE,
                "orders",
                StepAction.UPDATE,
                StepStatus.DONE,
                **{EDITED_SINCE_INSTALL: True},
            )
        ]
    )

    await record_plan(store, FakeFingerprints(), plan, user_id=uuid4(), digest=None)

    assert store.writes == {}, "re-recording would pass the user's column off"


async def test_a_partial_upgrade_keeps_failed_and_unrun_removals_recorded():
    store = FakeStore([])
    plan = _plan(
        [
            _step(StepKind.FUNCTION, "f", StepAction.CREATE, StepStatus.DONE),
            _step(StepKind.FUNCTION, "gone", StepAction.DELETE, StepStatus.DONE),
            _step(StepKind.TABLE, "kept", StepAction.DELETE, StepStatus.SKIPPED),
            _step(StepKind.AGENT, "refused", StepAction.DELETE, StepStatus.FAILED),
            _step(StepKind.WORKFLOW, "later", StepAction.DELETE, StepStatus.PENDING),
        ]
    )

    await record_plan(
        store, FakeFingerprints(), plan, user_id=uuid4(), digest="d", partial=True
    )

    assert set(store.writes) == {(StepKind.FUNCTION, "f")}
    assert store.forgotten == [(StepKind.FUNCTION, "gone"), (StepKind.TABLE, "kept")]
    assert store.versions == [(None, None)], "the install keeps its old version"
