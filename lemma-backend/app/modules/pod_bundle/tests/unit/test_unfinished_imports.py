"""A new import takes over what the bundle's last, part-way import made."""

from uuid import uuid4

from app.modules.pod_bundle.domain.install_parts import (
    PartOrigin,
    RecordedPart,
    content_hash,
)
from app.modules.pod_bundle.domain.state import (
    BundleSource,
    BundleSourceKind,
    ImportPlan,
    ImportState,
    ImportStatus,
    PlanStep,
    StepAction,
    StepKind,
)
from app.modules.pod_bundle.infrastructure.part_fingerprints import Fingerprint
from app.modules.pod_bundle.infrastructure.unfinished_imports import (
    finishing_note,
    parts_to_finish,
)

V1 = content_hash({"v": 1})
ORDERS = uuid4()
HELPER = uuid4()
SURFACE = uuid4()


class Fingerprints:
    def __init__(self, ids):
        self._ids = ids

    async def current(self, kind, name):
        found = self._ids.get((kind, name))
        return None if found is None else Fingerprint(found, V1)


def _prior(created, steps=()):
    return ImportState(
        pod_id=uuid4(),
        user_id=uuid4(),
        import_id=uuid4(),
        source=BundleSource(kind=BundleSourceKind.URL, url="https://x/b.zip"),
        status=ImportStatus.FAILED,
        plan=ImportPlan(format_version=2, steps=list(steps), bundle_key="shop"),
        created=list(created),
    )


async def test_it_takes_what_the_install_holds_as_made_and_unchanged_in_identity():
    prior = _prior(
        [
            "TABLE:orders",
            "TABLE_DATA:orders",
            "AGENT:helper",
            "AGENT:remade",
            "AGENT:adopted",
            "FUNCTION:gone",
        ]
    )
    recorded = [
        RecordedPart(StepKind.TABLE, "orders", PartOrigin.CREATED, V1, ORDERS),
        RecordedPart(StepKind.AGENT, "helper", PartOrigin.CREATED, V1, HELPER),
        RecordedPart(StepKind.AGENT, "remade", PartOrigin.CREATED, V1, uuid4()),
        RecordedPart(StepKind.AGENT, "adopted", PartOrigin.ADOPTED, V1, uuid4()),
        RecordedPart(StepKind.FUNCTION, "gone", PartOrigin.CREATED, V1, uuid4()),
    ]
    fingerprints = Fingerprints(
        {
            (StepKind.TABLE, "orders"): ORDERS,
            (StepKind.AGENT, "helper"): HELPER,
            # Deleted and made again by somebody since: theirs now.
            (StepKind.AGENT, "remade"): uuid4(),
            (StepKind.AGENT, "adopted"): uuid4(),
        }
    )

    taken = await parts_to_finish(prior, recorded, fingerprints)

    assert taken == ["TABLE:orders", "AGENT:helper", "TABLE_DATA:orders"]


async def test_rows_go_with_their_table_only():
    prior = _prior(["TABLE_DATA:orders"])
    assert await parts_to_finish(prior, [], Fingerprints({})) == []


async def test_a_surface_is_matched_by_the_name_it_was_recorded_under():
    step = PlanStep(
        index=0,
        kind=StepKind.SURFACE,
        name="inbox",
        action=StepAction.CREATE,
        detail={"surface_name": "support"},
    )
    prior = _prior(["SURFACE:inbox"], steps=[step])
    recorded = [
        RecordedPart(StepKind.SURFACE, "support", PartOrigin.CREATED, V1, SURFACE)
    ]

    taken = await parts_to_finish(
        prior, recorded, Fingerprints({(StepKind.SURFACE, "support"): SURFACE})
    )

    assert taken == ["SURFACE:inbox"]


def test_the_note_says_how_the_last_import_stopped():
    prior = _prior([])
    assert "failed part-way" in finishing_note(prior)
    prior.status = ImportStatus.PARTIALLY_CANCELLED
    assert "was cancelled part-way" in finishing_note(prior)
