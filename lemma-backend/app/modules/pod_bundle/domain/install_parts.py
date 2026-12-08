"""What an installed bundle owns, and what an upgrade or uninstall does with it.

An install records each part its bundle brought (``pod_bundle_installs`` and
its parts): ``created`` when the import made the part or wrote its content,
``adopted`` when the part was already there and was left as it was. With each
it keeps the part's fingerprint (:func:`content_hash`) at that moment.

That record is what makes removal safe. A part is removed only when this
bundle made it, it is still the very part recorded (same id: one deleted and
made again under the same name is somebody else's), nobody has changed it
since (its fingerprint still matches), and no other installed bundle records
it too. The callers check the id and fingerprint once more right before they
remove (:func:`still_as_recorded`), so a part edited after the plan is kept. Anything else is kept, and the
plan says why. A table holds rows people wrote, so removing one drops it only
when the person asks for its data to go too; otherwise it is detached: kept,
and no longer the bundle's.

Pure: the callers fetch fingerprints and holders; this decides.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from uuid import UUID

from app.modules.pod_bundle.domain.state import StepKind


class PartOrigin(str, Enum):
    CREATED = "created"
    ADOPTED = "adopted"


#: The kinds an install records (``lemma_pod_bundle.installs.OWNED_PART_KINDS``).
OWNED_KINDS: tuple[StepKind, ...] = (
    StepKind.TABLE,
    StepKind.FUNCTION,
    StepKind.AGENT,
    StepKind.WORKFLOW,
    StepKind.SCHEDULE,
    StepKind.APP,
    StepKind.SURFACE,
)

#: The kinds an upgrade or uninstall removes. A schedule, an app and a surface
#: are kept: each holds state outside its row (a provider subscription, a
#: deployed build, a connected bot) that its own page knows how to take down.
REMOVABLE_KINDS = frozenset(
    {StepKind.TABLE, StepKind.FUNCTION, StepKind.AGENT, StepKind.WORKFLOW}
)

#: The kinds an upgrade rewrites when this install owns them, unchanged. An
#: app is redeployed only when the bundle's source differs from what it serves
#: (``bundle_current``): a rebuild takes minutes, and gains nothing.
UPDATABLE_KINDS = frozenset({StepKind.FUNCTION, StepKind.AGENT, StepKind.APP})

#: Removal order: what refers to a part goes before the part.
_REMOVAL_ORDER = (
    StepKind.SCHEDULE,
    StepKind.SURFACE,
    StepKind.APP,
    StepKind.WORKFLOW,
    StepKind.AGENT,
    StepKind.FUNCTION,
    StepKind.TABLE,
)

#: Keys whose values change without anybody editing the part: identity,
#: bookkeeping and run state. Left out of a fingerprint.
_VOLATILE_KEYS = frozenset(
    {
        "id",
        "pod_id",
        "user_id",
        "organization_id",
        "created_by",
        "updated_by",
        "allowed_actions",
        "status",
        "pending_artifact",
        "grant_generation",
        "revision_number",
        "row_count",
    }
)


@dataclass(frozen=True)
class RecordedPart:
    """One part an install recorded."""

    kind: StepKind
    name: str
    origin: PartOrigin
    content_hash: str | None
    resource_id: UUID | None = None

    @property
    def key(self) -> tuple[StepKind, str]:
        return (self.kind, self.name)


class RemovalAction(str, Enum):
    #: Removed from the pod.
    DELETE = "DELETE"
    #: A table kept with its rows, no longer the bundle's.
    DETACH = "DETACH"
    #: Left as it is; the reason says why.
    KEEP = "KEEP"


@dataclass(frozen=True)
class PlannedRemoval:
    kind: StepKind
    name: str
    action: RemovalAction
    reason: str
    #: What the install recorded: checked again right before a DELETE runs.
    content_hash: str | None = None
    resource_id: UUID | None = None


class UpgradeDisposition(str, Enum):
    """What an upgrade does with a part its new bundle still names."""

    #: This install made it and it is unchanged: rewritten from the bundle.
    UPDATE = "UPDATE"
    #: This install made it, and somebody has changed it since: kept.
    KEEP_EDITED = "KEEP_EDITED"
    #: Not this install's to rewrite (adopted, or not recorded): kept.
    KEEP = "KEEP"
    #: This install made it, it is unchanged, and it is already what the new
    #: bundle brings: nothing to do.
    CURRENT = "CURRENT"


def _stable(value: object) -> object:
    """``value`` with volatile keys dropped, recursively."""
    if isinstance(value, Mapping):
        return {
            str(key): _stable(item)
            for key, item in value.items()
            if str(key) not in _VOLATILE_KEYS and not str(key).endswith("_at")
        }
    if isinstance(value, list | tuple):
        return [_stable(item) for item in value]
    return value


def content_hash(value: object) -> str:
    """A part's fingerprint: sha256 of its JSON form, volatile keys left out.

    ``value`` is already JSON-shaped (a ``model_dump(mode="json")``); a value
    that is not is written by ``str``, which is stable for what reaches here.
    """
    encoded = json.dumps(
        _stable(value), sort_keys=True, separators=(",", ":"), default=str
    )
    return "sha256:" + hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def unchanged(part: RecordedPart, current_hash: str | None) -> bool:
    """Whether the part is as the install recorded it."""
    return part.content_hash is not None and part.content_hash == current_hash


def same_resource(recorded_id: UUID | None, current_id: UUID | None) -> bool:
    """Whether the pod's part of this name is the one recorded. A record with
    no id (or a part read without one) cannot tell, and does not refuse."""
    return recorded_id is None or current_id is None or recorded_id == current_id


def still_as_recorded(
    *,
    content_hash: str | None,
    resource_id: UUID | None,
    current_hash: str | None,
    current_resource_id: UUID | None,
) -> bool:
    """Whether a part is, right now, the one a removal was planned for:
    the same resource, with the fingerprint it was recorded with."""
    return (
        content_hash is not None
        and content_hash == current_hash
        and same_resource(resource_id, current_resource_id)
    )


def upgrade_disposition(
    part: RecordedPart | None,
    current_hash: str | None,
    current_resource_id: UUID | None = None,
    *,
    bundle_current: bool = False,
) -> UpgradeDisposition:
    """What an upgrade does with a part the pod has and the new bundle names.

    ``bundle_current``: the new bundle's part is what the pod's already is --
    an app whose bundled source is the one it serves. Only an unchanged part
    of the install's own asks; the caller need not work it out for others."""
    if part is None or part.origin is not PartOrigin.CREATED:
        return UpgradeDisposition.KEEP
    if not same_resource(part.resource_id, current_resource_id):
        return UpgradeDisposition.KEEP
    if part.kind not in UPDATABLE_KINDS:
        return UpgradeDisposition.KEEP
    if not unchanged(part, current_hash):
        return UpgradeDisposition.KEEP_EDITED
    if bundle_current:
        return UpgradeDisposition.CURRENT
    return UpgradeDisposition.UPDATE


def plan_removal(
    part: RecordedPart,
    *,
    current_hash: str | None,
    present: bool,
    held_by: Sequence[str],
    drop_data: bool,
    current_resource_id: UUID | None = None,
) -> PlannedRemoval:
    """What removing one recorded part does.

    ``present``: whether the pod still has it. ``held_by``: the other installs
    that record it, whose parts it still is. ``current_resource_id``: the id of
    the pod's part of that name now.

    A table holds rows people wrote, the bundle's seed rows or not, so it is
    deleted only with ``drop_data``; otherwise it is detached."""

    def planned(action: RemovalAction, reason: str) -> PlannedRemoval:
        return PlannedRemoval(
            part.kind,
            part.name,
            action,
            reason,
            content_hash=part.content_hash,
            resource_id=part.resource_id,
        )

    label = part.kind.value.lower()
    if not present:
        return planned(RemovalAction.KEEP, "no longer in the pod")
    if part.origin is PartOrigin.ADOPTED:
        return planned(
            RemovalAction.KEEP,
            "was already in the pod when the bundle was installed",
        )
    if not same_resource(part.resource_id, current_resource_id):
        return planned(
            RemovalAction.KEEP,
            f"the {label} of that name in the pod now is not the one the bundle "
            "installed (it was deleted and made again since)",
        )
    if held_by:
        others = ", ".join(f"'{key}'" for key in sorted(held_by))
        return planned(RemovalAction.KEEP, f"still part of bundle {others}")
    if part.kind not in REMOVABLE_KINDS:
        return planned(
            RemovalAction.KEEP,
            f"a {label} is not removed with its bundle; remove it from its "
            "page if it is no longer needed",
        )
    if not unchanged(part, current_hash):
        return planned(
            RemovalAction.KEEP,
            f"the {label} was changed after the bundle installed it, so it is "
            "kept as it is",
        )
    if part.kind is StepKind.TABLE and not drop_data:
        return planned(
            RemovalAction.DETACH,
            "kept with its rows and no longer part of the bundle; remove it "
            "with drop_data to delete the table and its rows",
        )
    return planned(RemovalAction.DELETE, "created by this bundle and unchanged since")


def removal_order(removals: Iterable[PlannedRemoval]) -> list[PlannedRemoval]:
    """Removals in an order that removes what refers to a part first."""
    rank = {kind: index for index, kind in enumerate(_REMOVAL_ORDER)}
    return sorted(
        removals, key=lambda item: (rank.get(item.kind, len(rank)), item.name)
    )


__all__ = [
    "OWNED_KINDS",
    "REMOVABLE_KINDS",
    "UPDATABLE_KINDS",
    "PartOrigin",
    "PlannedRemoval",
    "RecordedPart",
    "RemovalAction",
    "UpgradeDisposition",
    "content_hash",
    "plan_removal",
    "removal_order",
    "same_resource",
    "still_as_recorded",
    "unchanged",
    "upgrade_disposition",
]
