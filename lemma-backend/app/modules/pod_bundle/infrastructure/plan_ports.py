"""The production plan: :class:`PlanBuilder` wired to the pod as the importer.

Every port the plan asks -- the pod's resources, connectors, grants, accounts,
outcome, installs -- built on one short unit of work and the importer's
context, so the plan job only opens the scope and calls this.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from app.core.authorization.context import Context
from app.core.concurrency.offload import run_blocking
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.pod_bundle.domain.state import ImportPlan, ImportState
from app.modules.pod_bundle.infrastructure import app_source, bundle_outcome
from app.modules.pod_bundle.infrastructure.account_checks import (
    ServiceAccountUsability,
)
from app.modules.pod_bundle.infrastructure.connector_grants import (
    ServiceConnectorDirectory,
)
from app.modules.pod_bundle.infrastructure.connector_planning import (
    ServiceConnectorLookup,
)
from app.modules.pod_bundle.infrastructure.grant_planning import (
    ServiceGrantConferral,
    ServiceHeldGrants,
)
from app.modules.pod_bundle.infrastructure.grant_targets import ServiceGrantTargets
from app.modules.pod_bundle.infrastructure.install_planning import (
    ServiceInstallLookup,
)
from app.modules.pod_bundle.infrastructure.part_fingerprints import (
    ServicePartFingerprints,
)
from app.modules.pod_bundle.infrastructure.plan_builder import (
    PlanBuilder,
    ServiceExistingResources,
)
from app.modules.pod_bundle.infrastructure.unfinished_imports import (
    finish_unfinished_import,
    finishing_note,
)


async def build_service_plan(
    uow: SqlAlchemyUnitOfWork,
    ctx: Context,
    state: ImportState,
    bundle_root: Path,
    app_digests: Mapping[str, str | None] | None = None,
) -> ImportPlan:
    """Plan ``state``'s staged bundle against its pod, as its importer.

    The bundle's last import, when it stopped part-way, is finished by this
    one (``unfinished_imports``): what it made joins ``state.created``."""
    scope = {"uow": uow, "ctx": ctx, "pod_id": state.pod_id}
    finishing = await finish_unfinished_import(
        uow.session,
        state,
        bundle_root,
        ServicePartFingerprints(**scope, user_id=state.user_id),
    )
    plan = await PlanBuilder(
        ServiceExistingResources(**scope, user_id=state.user_id),
        ServiceConnectorDirectory(
            uow=uow, pod_id=state.pod_id, organization_id=ctx.organization_id
        ),
        connectors=ServiceConnectorLookup(**scope, user_id=state.user_id),
        grants=ServiceGrantConferral(**scope),
        held=ServiceHeldGrants(**scope),
        accounts=ServiceAccountUsability(**scope),
        outcome=bundle_outcome.owned_for_plan(state, uow.session),
        created=state.created,  # a replan's: what it made, it finishes
        installs=ServiceInstallLookup(**scope, user_id=state.user_id),
        targets=ServiceGrantTargets(session=uow.session, pod_id=state.pod_id),
    ).build_plan(bundle_root=bundle_root, app_digests=app_digests)
    if finishing is not None:
        plan.warnings.append(finishing_note(finishing))
    return plan


async def bundle_app_digests(bundle_root: Path) -> dict[str, str | None]:
    """Each bundled app's source digest, for ``build_service_plan``.

    Zipping an app to digest it holds no database connection, so it runs
    before the planning session opens, off the event loop."""
    return await run_blocking(
        app_source.bundle_source_digests, bundle_root, limiter="cpu_bound"
    )


__all__ = ["bundle_app_digests", "build_service_plan"]
