"""A new import of a bundle finishes the one before it that stopped part-way.

An apply that fails or is cancelled part-way leaves what it made in the pod,
recorded as the bundle's (``install_record.record_stopped_apply``). Retrying
that same import resumes it. But a person may as well start a fresh import of
the bundle -- a fixed version, or the same one from the start page -- and that
import used to find every part the first one made already there, keep each as
the pod's own, and never give it its grants or its rows.

So the plan of a new import looks for the pod's latest import of the same
bundle. When that one stopped part-way and no import of the bundle has
completed since, the parts it made are this import's to finish: added to its
``created``, they are planned CREATE again, the apply finds each its own
(``kept_parts.CreatedParts.claim``), and their grants and seed rows run. Only
parts the install still records as made by the bundle, and that are still the
very resource recorded, are taken: one somebody deleted and made again since
is theirs.
"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from lemma_pod_bundle.installs import bundle_key
from lemma_pod_bundle.jsonc import loads_jsonc
from lemma_pod_bundle.layout import POD_MANIFEST_FILE
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.pod_bundle.domain.install_parts import (
    PartOrigin,
    RecordedPart,
    same_resource,
)
from app.modules.pod_bundle.domain.state import (
    BundleJobKind,
    ImportState,
    ImportStatus,
    StepKind,
    part_key,
    record_name,
)
from app.modules.pod_bundle.infrastructure.install_store import InstallStore
from app.modules.pod_bundle.infrastructure.models import PodBundleJob
from app.modules.pod_bundle.infrastructure.part_fingerprints import PartFingerprints

#: How far back the pod's import history is read for the bundle's latest
#: import. A pod imports a handful of bundles; the bound is per plan.
_HISTORY_LIMIT = 50

#: An import that stopped with the pod changed.
_STOPPED_PART_WAY = frozenset(
    {ImportStatus.FAILED.value, ImportStatus.PARTIALLY_CANCELLED.value}
)


def bundle_key_of(bundle_root: Path) -> str | None:
    """The key the staged bundle installs under, read from its ``pod.json``."""
    path = bundle_root / POD_MANIFEST_FILE
    if not path.is_file():
        return None
    try:
        manifest = loads_jsonc(path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    return bundle_key(manifest) if isinstance(manifest, dict) else None


async def latest_unfinished_import(
    session: AsyncSession, *, pod_id: UUID, key: str, after_all_but: UUID
) -> ImportState | None:
    """The pod's latest import of bundle ``key`` other than ``after_all_but``,
    when it stopped part-way; ``None`` when there is none, or one of the
    bundle has completed since."""
    rows = await session.execute(
        select(PodBundleJob.status, PodBundleJob.snapshot)
        .where(
            PodBundleJob.pod_id == pod_id,
            PodBundleJob.job_kind == BundleJobKind.IMPORT.value,
            PodBundleJob.id != after_all_but,
            PodBundleJob.snapshot["plan"]["bundle_key"].astext == key,
        )
        .order_by(PodBundleJob.created_at.desc(), PodBundleJob.id.desc())
        .limit(_HISTORY_LIMIT)
    )
    for status, snapshot in rows.tuples():
        if status == ImportStatus.COMPLETED.value:
            return None
        if status in _STOPPED_PART_WAY:
            return ImportState.model_validate(snapshot)
    return None


async def parts_to_finish(
    prior: ImportState,
    recorded: list[RecordedPart],
    fingerprints: PartFingerprints,
) -> list[str]:
    """The ``created`` keys of ``prior`` this import takes over: each part the
    install records as the bundle's, still the resource recorded, and the
    rows loaded into each such table."""
    made = {part.key: part for part in recorded if part.origin is PartOrigin.CREATED}
    steps = {
        part_key(step.kind, step.name): step
        for step in (prior.plan.steps if prior.plan else [])
    }
    taken: list[str] = []
    for key in prior.created:
        kind_value, _, name = key.partition(":")
        try:
            kind = StepKind(kind_value)
        except ValueError:
            continue
        if kind is StepKind.TABLE_DATA:
            continue
        step = steps.get(key)
        part = made.get((kind, record_name(step) if step else name))
        if part is None:
            continue
        current = await fingerprints.current(kind, part.name)
        if current is None or not same_resource(part.resource_id, current.resource_id):
            continue
        taken.append(key)
    tables = {key.partition(":")[2] for key in taken if key.startswith("TABLE:")}
    taken += [
        key
        for key in prior.created
        if key.startswith("TABLE_DATA:") and key.partition(":")[2] in tables
    ]
    return taken


async def finish_unfinished_import(
    session: AsyncSession,
    state: ImportState,
    bundle_root: Path,
    fingerprints: PartFingerprints,
) -> ImportState | None:
    """Add what the bundle's last, part-way import made to ``state.created``;
    that import, when there is one to finish."""
    key = bundle_key_of(bundle_root)
    if key is None:
        return None
    prior = await latest_unfinished_import(
        session, pod_id=state.pod_id, key=key, after_all_but=state.import_id
    )
    if prior is None:
        return None
    recorded = await InstallStore(session, state.pod_id).recorded(key)
    taken = await parts_to_finish(prior, recorded or [], fingerprints)
    if not taken:
        return None
    state.created = list(dict.fromkeys([*state.created, *taken]))
    return prior


def finishing_note(prior: ImportState) -> str:
    """The plan's note that it finishes ``prior``."""
    stopped = (
        "was cancelled"
        if prior.status is ImportStatus.PARTIALLY_CANCELLED
        else "failed"
    )
    return (
        f"An earlier import of this bundle {stopped} part-way. This import "
        "finishes it: the parts it made are the bundle's, so they are planned "
        "again and get the bundle's access and rows."
    )


__all__ = [
    "bundle_key_of",
    "finish_unfinished_import",
    "finishing_note",
    "latest_unfinished_import",
    "parts_to_finish",
]
