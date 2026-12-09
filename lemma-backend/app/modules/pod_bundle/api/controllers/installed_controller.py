"""The bundles a pod has installed, and what each brought.

Read with ``GET``; the CLI records a client-side import with ``PUT …/parts``
(a server-side import records itself); ``POST …/claim`` says a part the
install kept as the pod's own is the bundle's; ``POST …/uninstall`` removes
what a bundle made and nobody has changed since, and keeps the rest.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, status

from app.core.api.actor_policy import refuse_named_workloads
from app.core.api.dependencies import CurrentUser, get_uow_factory
from app.core.infrastructure.db.uow_factory import UnitOfWorkFactory
from app.modules.pod_bundle.api.dependencies import PodEditorDep, PodViewerDep
from app.modules.pod_bundle.api.installed_schemas import (
    ClaimInstallPartsRequest,
    InstalledBundleListResponse,
    InstalledBundleResponse,
    RecordInstallPartsRequest,
    UninstallBundleRequest,
    UninstallBundleResponse,
)
from app.modules.pod_bundle.application.installed_use_cases import (
    InstalledBundleUseCases,
)

# As every bundle route: run as the person, not a workload.
router = APIRouter(
    prefix="/pods",
    tags=["Pod Bundle"],
    redirect_slashes=False,
    dependencies=[refuse_named_workloads("export, import or publish a pod")],
)


def _use_cases(
    uow_factory: UnitOfWorkFactory = Depends(get_uow_factory),
) -> InstalledBundleUseCases:
    return InstalledBundleUseCases(uow_factory)


UseCasesDep = Annotated[InstalledBundleUseCases, Depends(_use_cases)]
BundleKey = Annotated[
    str, Path(min_length=1, max_length=100, pattern=r"^[a-z0-9][a-z0-9-]*$")
]


@router.get(
    "/{pod_id}/bundle/installed",
    response_model=InstalledBundleListResponse,
    operation_id="pod.bundle.installed.list",
    summary="List Installed Bundles",
    description="The bundles installed in this pod, each with how many parts it brought.",
    dependencies=[PodViewerDep],
)
async def list_installed(
    pod_id: UUID, user: CurrentUser, use_cases: UseCasesDep
) -> InstalledBundleListResponse:
    installs = await use_cases.list_installs(pod_id=pod_id, user_id=user.id)
    return InstalledBundleListResponse(
        items=[InstalledBundleResponse.from_rows(install) for install in installs]
    )


@router.get(
    "/{pod_id}/bundle/installed/{bundle_key}",
    response_model=InstalledBundleResponse,
    operation_id="pod.bundle.installed.get",
    summary="Get Installed Bundle",
    description=(
        "One installed bundle and every part it brought: created by it, or "
        "adopted because the pod already had it, with each part's fingerprint "
        "when it was recorded, whether the pod still has it, and whether it was "
        "edited since (its fingerprint now differs)."
    ),
    dependencies=[PodViewerDep],
)
async def get_installed(
    pod_id: UUID, bundle_key: BundleKey, user: CurrentUser, use_cases: UseCasesDep
) -> InstalledBundleResponse:
    install, parts = await use_cases.get_install(
        pod_id=pod_id, user_id=user.id, bundle_key=bundle_key
    )
    return InstalledBundleResponse.from_rows(install, parts)


@router.put(
    "/{pod_id}/bundle/installed/{bundle_key}/parts",
    response_model=InstalledBundleResponse,
    status_code=status.HTTP_200_OK,
    operation_id="pod.bundle.installed.parts.record",
    summary="Record Installed Bundle Parts",
    description=(
        "Record parts a bundle brought into this pod, for an import done "
        "outside the server's import job. Idempotent and additive: a part "
        "already recorded is never removed. origin=created (the import made or "
        "wrote the part) records it with its fingerprint now; origin=adopted "
        "records it only when it is not recorded yet. The server resolves each "
        "part by name and fingerprints it; 400 names any part the pod lacks. "
        "`forget` drops the records of parts no longer the bundle's (removed or "
        "detached by an upgrade); only forgetting on a bundle not installed is "
        "404."
    ),
    dependencies=[PodEditorDep],
)
async def record_installed_parts(
    pod_id: UUID,
    bundle_key: BundleKey,
    data: RecordInstallPartsRequest,
    user: CurrentUser,
    use_cases: UseCasesDep,
) -> InstalledBundleResponse:
    install, parts = await use_cases.record_parts(
        pod_id=pod_id,
        user_id=user.id,
        bundle_key=bundle_key,
        version=data.version,
        digest=data.digest,
        parts=[part.to_domain() for part in data.parts],
        forget=[part.to_domain() for part in data.forget],
    )
    return InstalledBundleResponse.from_rows(install, parts)


@router.post(
    "/{pod_id}/bundle/installed/{bundle_key}/claim",
    response_model=InstalledBundleResponse,
    status_code=status.HTTP_200_OK,
    operation_id="pod.bundle.installed.parts.claim",
    summary="Claim Installed Bundle Parts",
    description=(
        "Record parts as made by this bundle (origin=created), fingerprinted "
        "now, whatever they were recorded as. The repair for a part an import "
        "kept as the pod's own when it was the bundle's -- one a failed import "
        "made, found already there by the next import of the bundle. Once "
        "claimed, an upgrade rewrites the part and sets its access, and an "
        "uninstall removes it. Name the parts, or set all_adopted to claim "
        "every part the install records as adopted. 400 names any part the "
        "pod lacks; 409 any another installed bundle made; all_adopted on a "
        "bundle not installed is 404. Writes nothing when it refuses."
    ),
    dependencies=[PodEditorDep],
)
async def claim_installed_parts(
    pod_id: UUID,
    bundle_key: BundleKey,
    data: ClaimInstallPartsRequest,
    user: CurrentUser,
    use_cases: UseCasesDep,
) -> InstalledBundleResponse:
    install, parts = await use_cases.claim_parts(
        pod_id=pod_id,
        user_id=user.id,
        bundle_key=bundle_key,
        parts=[part.to_domain() for part in data.parts],
        every_adopted=data.all_adopted,
    )
    return InstalledBundleResponse.from_rows(install, parts)


@router.post(
    "/{pod_id}/bundle/installed/{bundle_key}/uninstall",
    response_model=UninstallBundleResponse,
    status_code=status.HTTP_200_OK,
    operation_id="pod.bundle.installed.uninstall",
    summary="Uninstall Bundle",
    description=(
        "Remove what this bundle made and nobody has changed since: workflows, "
        "agents, functions, and tables (with drop_data; otherwise a table is "
        "kept with its rows and detached). Kept, with the reason: parts the pod "
        "already had, parts changed since, parts another installed bundle also "
        "holds, and schedules, apps and surfaces. dry_run=true only plans. "
        "Stops at the first failure; asking again continues."
    ),
    dependencies=[PodEditorDep],
)
async def uninstall_bundle(
    pod_id: UUID,
    bundle_key: BundleKey,
    data: UninstallBundleRequest,
    user: CurrentUser,
    use_cases: UseCasesDep,
) -> UninstallBundleResponse:
    outcome = await use_cases.uninstall(
        pod_id=pod_id,
        user_id=user.id,
        bundle_key=bundle_key,
        drop_data=data.drop_data,
        dry_run=data.dry_run,
    )
    return UninstallBundleResponse.from_outcome(outcome)
