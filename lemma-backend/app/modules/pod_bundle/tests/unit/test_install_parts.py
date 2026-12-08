"""Ownership decisions: what an upgrade rewrites and an uninstall removes."""

from uuid import uuid4

from app.modules.pod_bundle.domain.install_parts import (
    PartOrigin,
    RecordedPart,
    RemovalAction,
    UpgradeDisposition,
    content_hash,
    plan_removal,
    removal_order,
    still_as_recorded,
    upgrade_disposition,
)
from app.modules.pod_bundle.domain.state import StepKind

HASH = content_hash({"code": "v1"})
EDITED = content_hash({"code": "v2"})


def _part(kind=StepKind.FUNCTION, name="triage", origin=PartOrigin.CREATED):
    return RecordedPart(kind=kind, name=name, origin=origin, content_hash=HASH)


def _remove(part, *, current=HASH, present=True, held_by=(), drop_data=False):
    return plan_removal(
        part,
        current_hash=current,
        present=present,
        held_by=list(held_by),
        drop_data=drop_data,
    )


def test_a_part_the_bundle_made_and_nobody_changed_is_deleted() -> None:
    assert _remove(_part()).action is RemovalAction.DELETE


def test_a_part_changed_since_install_is_kept() -> None:
    removal = _remove(_part(), current=EDITED)
    assert removal.action is RemovalAction.KEEP
    assert "changed" in removal.reason


def test_a_part_the_pod_already_had_is_kept() -> None:
    removal = _remove(_part(origin=PartOrigin.ADOPTED))
    assert removal.action is RemovalAction.KEEP


def test_a_part_another_install_records_is_kept() -> None:
    removal = _remove(_part(), held_by=["crm"])
    assert removal.action is RemovalAction.KEEP
    assert "'crm'" in removal.reason


def test_a_table_is_detached_unless_its_data_may_go() -> None:
    table = _part(kind=StepKind.TABLE, name="leads")
    assert _remove(table).action is RemovalAction.DETACH
    assert _remove(table, drop_data=True).action is RemovalAction.DELETE


def test_a_kind_uninstall_does_not_remove_is_kept() -> None:
    removal = _remove(_part(kind=StepKind.SCHEDULE, name="nightly"))
    assert removal.action is RemovalAction.KEEP


def test_a_part_already_gone_is_only_forgotten() -> None:
    removal = _remove(_part(), current=None, present=False)
    assert removal.action is RemovalAction.KEEP


def test_what_refers_to_a_part_is_removed_before_it() -> None:
    ordered = removal_order(
        [
            _remove(_part(kind=StepKind.TABLE, name="leads"), drop_data=True),
            _remove(_part(kind=StepKind.FUNCTION, name="score")),
            _remove(_part(kind=StepKind.WORKFLOW, name="intake")),
            _remove(_part(kind=StepKind.AGENT, name="triage")),
        ]
    )
    assert [item.kind for item in ordered] == [
        StepKind.WORKFLOW,
        StepKind.AGENT,
        StepKind.FUNCTION,
        StepKind.TABLE,
    ]


def test_an_upgrade_rewrites_only_an_owned_unchanged_function_or_agent() -> None:
    assert upgrade_disposition(_part(), HASH) is UpgradeDisposition.UPDATE
    assert upgrade_disposition(_part(), EDITED) is UpgradeDisposition.KEEP_EDITED
    adopted = _part(origin=PartOrigin.ADOPTED)
    assert upgrade_disposition(adopted, HASH) is UpgradeDisposition.KEEP
    assert upgrade_disposition(None, HASH) is UpgradeDisposition.KEEP
    workflow = _part(kind=StepKind.WORKFLOW)
    assert upgrade_disposition(workflow, HASH) is UpgradeDisposition.KEEP


def test_an_owned_unchanged_app_is_redeployed_only_when_its_source_changed() -> None:
    app = _part(kind=StepKind.APP, name="board")
    assert upgrade_disposition(app, HASH) is UpgradeDisposition.UPDATE
    current = upgrade_disposition(app, HASH, bundle_current=True)
    assert current is UpgradeDisposition.CURRENT
    # Deployed again by somebody since the install: kept, new source or not.
    edited = upgrade_disposition(app, EDITED, bundle_current=False)
    assert edited is UpgradeDisposition.KEEP_EDITED
    adopted = _part(kind=StepKind.APP, name="board", origin=PartOrigin.ADOPTED)
    assert upgrade_disposition(adopted, HASH) is UpgradeDisposition.KEEP


def test_a_fingerprint_ignores_identity_and_timestamps() -> None:
    first = {"id": "a", "updated_at": "1", "instruction": "x", "nested": [{"id": 1}]}
    second = {"id": "b", "updated_at": "2", "instruction": "x", "nested": [{"id": 2}]}
    assert content_hash(first) == content_hash(second)
    assert content_hash(first) != content_hash({**first, "instruction": "y"})


def test_a_part_made_again_under_the_same_name_is_not_the_bundles() -> None:
    """Same name, even the same columns, is not the same table: a user's
    recreated one is kept, and never rewritten by an upgrade."""
    installed, remade = uuid4(), uuid4()
    part = RecordedPart(
        kind=StepKind.TABLE,
        name="leads",
        origin=PartOrigin.CREATED,
        content_hash=HASH,
        resource_id=installed,
    )

    same = plan_removal(
        part,
        current_hash=HASH,
        present=True,
        held_by=[],
        drop_data=True,
        current_resource_id=installed,
    )
    other = plan_removal(
        part,
        current_hash=HASH,
        present=True,
        held_by=[],
        drop_data=True,
        current_resource_id=remade,
    )

    assert same.action is RemovalAction.DELETE
    assert (same.content_hash, same.resource_id) == (HASH, installed)
    assert other.action is RemovalAction.KEEP
    assert "made again" in other.reason
    function = RecordedPart(
        StepKind.FUNCTION, "triage", PartOrigin.CREATED, HASH, installed
    )
    assert upgrade_disposition(function, HASH, remade) is UpgradeDisposition.KEEP


def test_a_removal_runs_only_on_the_part_it_was_planned_for() -> None:
    planned_id = uuid4()

    def check(current_hash, current_id, *, recorded=HASH):
        return still_as_recorded(
            content_hash=recorded,
            resource_id=planned_id,
            current_hash=current_hash,
            current_resource_id=current_id,
        )

    assert check(HASH, planned_id)
    assert not check(EDITED, planned_id)
    assert not check(HASH, uuid4())
    assert not check(HASH, planned_id, recorded=None)
