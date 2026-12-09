"""Whether an upgrade's UPDATE step still redeploys its app, decided at apply.

The plan chose UPDATE for an app the install made, unchanged since, whose
bundled source differs from what it serves. By the time the step runs, that
may no longer hold: an earlier attempt may have deployed it already, somebody
may have deployed the app themselves, or removed it. Pure: the runner
(``AppStepRunner``) reads the app and the bundle's digest; this decides.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from app.modules.pod_bundle.domain.errors import PartKeptError
from app.modules.pod_bundle.domain.install_parts import still_as_recorded
from app.modules.pod_bundle.domain.state import PlanStep
from app.modules.pod_bundle.infrastructure.part_fingerprints import app_fingerprint

if TYPE_CHECKING:
    from app.modules.apps.contracts import AppEntity

APP_GONE = "removed after the upgrade was planned, so it is not redeployed"
APP_CHANGED_SINCE_PLAN = (
    "changed after the upgrade was planned, so it is kept as it is and not updated"
)


def redeploy_slug(
    step: PlanStep, app: AppEntity | None, bundled_digest: str | None
) -> str | None:
    """The slug to redeploy ``app`` under; ``None`` when it already serves the
    bundle's source (an apply that deployed it and stopped before its
    checkpoint). Raises :class:`PartKeptError` when it is gone, or is not what
    the plan recorded: a deploy since is somebody's edit, and nobody was shown
    this one."""
    from app.modules.apps.contracts import AppStatus

    current = app_fingerprint(app)
    if app is None or current is None:
        raise PartKeptError(APP_GONE)
    if (
        bundled_digest is not None
        and current.source_digest == bundled_digest
        and app.status == AppStatus.READY
    ):
        return None
    recorded_id = step.detail.get("resource_id")
    recorded_hash = step.detail.get("content_hash")
    if not still_as_recorded(
        content_hash=recorded_hash if isinstance(recorded_hash, str) else None,
        resource_id=UUID(recorded_id) if isinstance(recorded_id, str) else None,
        current_hash=current.content_hash,
        current_resource_id=current.resource_id,
    ):
        raise PartKeptError(APP_CHANGED_SINCE_PLAN)
    return app.public_slug


__all__ = ["APP_CHANGED_SINCE_PLAN", "APP_GONE", "redeploy_slug"]
