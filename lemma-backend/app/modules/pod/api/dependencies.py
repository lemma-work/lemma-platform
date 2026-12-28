"""Pod module dependencies."""

from typing import Annotated
from fastapi import Depends

from app.core.api.dependencies import UoWDep
from app.core.authorization.dependencies import pod_from_path, require_action
from app.core.plan_limits import build_plan_limits
from app.core.ports.outcome_measures import OutcomeMeasures
from app.modules.pod.services.pod_outcome_service import PodOutcomeService
from app.modules.pod.services.pod_service import PodService
from app.modules.pod.services.pod_member_service import PodMemberService
from app.modules.pod.services.pod_join_request_service import PodJoinRequestService
from app.modules.icon.contracts.provisioning import create_icon_service
from app.modules.schedule.contracts.pod_teardown import (
    create_pod_schedule_teardown,
)
from app.modules.pod.infrastructure.named_pods import NamedPods
from app.modules.pod.infrastructure.open_pods import OpenPods
from app.modules.pod.infrastructure.owned_pods import OwnedPods
from app.modules.pod.services.pod_address_service import PodAddressService
from app.modules.pod.infrastructure.pod_join_request_repository import (
    PodJoinRequestRepository,
)
from app.modules.pod.infrastructure.pod_repositories import (
    PodRepository,
    PodMemberRepository,
)
from app.modules.identity.contracts.organizations import (
    OrganizationsByHandle,
    build_organization_membership,
)
from app.core.authorization.permissions import Permissions

from app.modules.pod.domain.pod_entities import PodRole
from app.modules.pod.services.pod_role_service import PodRoleService
from app.core.authorization.factory import create_authorization_data_service


def get_pod_service(
    uow: UoWDep,
) -> PodService:
    """Provide PodService with UoW-backed repositories."""
    plan_limits = build_plan_limits(uow)
    return PodService(
        pod_repository=PodRepository(uow),
        pod_member_repository=PodMemberRepository(uow),
        organization_repository=build_organization_membership(uow),
        pod_role_service=PodRoleService(uow),
        authorization_service=create_authorization_data_service(uow),
        icon_service=create_icon_service(),
        schedule_teardown=create_pod_schedule_teardown(uow),
        uow=uow,
        plan_limits=plan_limits,
        owned_pods=OwnedPods(uow) if plan_limits is not None else None,
        open_pods=OpenPods(uow),
    )


def get_pod_member_service(
    uow: UoWDep,
) -> PodMemberService:
    """Provide PodMemberService."""
    return PodMemberService(
        pod_member_repository=PodMemberRepository(uow),
        pod_repository=PodRepository(uow),
        organization_repository=build_organization_membership(uow),
        pod_role_service=PodRoleService(uow),
    )


PodServiceDep = Annotated[PodService, Depends(get_pod_service)]
PodMemberServiceDep = Annotated[PodMemberService, Depends(get_pod_member_service)]


def get_pod_outcome_service(uow: UoWDep) -> PodOutcomeService:
    return PodOutcomeService(PodRepository(uow), uow)


def get_outcome_measures(uow: UoWDep) -> OutcomeMeasures:
    """Bind the port `pod` checks a measure through to the module that reads one.

    `pod` names `OutcomeMeasures` and nothing about `datastore`; `datastore`
    publishes a factory and nothing about `pod`. Imported here, at the one
    place the two meet, and late, so importing `pod`'s API does not import
    the datastore's services.
    """
    from app.modules.datastore.contracts.outcome_measures import (
        build_outcome_measures,
    )

    return build_outcome_measures(uow)


PodOutcomeServiceDep = Annotated[PodOutcomeService, Depends(get_pod_outcome_service)]
OutcomeMeasuresDep = Annotated[OutcomeMeasures, Depends(get_outcome_measures)]


def get_pod_role_service(uow: UoWDep) -> PodRoleService:
    return PodRoleService(uow)


PodRoleServiceDep = Annotated[PodRoleService, Depends(get_pod_role_service)]


def get_pod_join_request_service(
    uow: UoWDep,
) -> PodJoinRequestService:
    return PodJoinRequestService(
        pod_join_request_repository=PodJoinRequestRepository(uow),
        pod_member_repository=PodMemberRepository(uow),
        pod_repository=PodRepository(uow),
        organization_repository=build_organization_membership(uow),
        pod_role_service=PodRoleService(uow),
        open_pods=OpenPods(uow),
    )


PodJoinRequestServiceDep = Annotated[
    PodJoinRequestService, Depends(get_pod_join_request_service)
]


def get_pod_address_service(uow: UoWDep) -> PodAddressService:
    return PodAddressService(
        organizations=OrganizationsByHandle(uow),
        named_pods=NamedPods(uow),
    )


PodAddressServiceDep = Annotated[PodAddressService, Depends(get_pod_address_service)]


def require_pod_role(required_role: PodRole):
    """Dependency factory for pod role checks backed by authz actions."""
    if required_role == PodRole.VIEWER:
        return require_action(Permissions.POD_READ, pod_from_path)
    if required_role == PodRole.EDITOR:
        return require_action(Permissions.POD_UPDATE, pod_from_path)
    return require_action(Permissions.POD_DELETE, pod_from_path)


# Pre-created dependencies for common roles
PodViewerDep = require_pod_role(PodRole.VIEWER)
PodEditorDep = require_pod_role(PodRole.EDITOR)
PodAdminDep = require_pod_role(PodRole.ADMIN)
