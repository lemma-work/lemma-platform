from __future__ import annotations

from typing import Any
from uuid import UUID

from ..openapi_client.api.pod_join_requests import (
    pod_join_request_approve,
    pod_join_request_create,
    pod_join_request_list,
    pod_join_request_me,
    pod_join_request_reject,
    pod_join_request_withdraw,
)
from ..openapi_client.api.pod_members import (
    pod_member_add,
    pod_member_get,
    pod_member_hand_over,
    pod_member_list,
    pod_member_lookup_by_email,
    pod_member_lookup_by_user_id,
    pod_member_remove,
    pod_member_update_roles,
    pod_member_work,
)
from ..openapi_client.api.pod_roles import (
    pod_role_permissions_get,
    pod_role_permissions_replace,
    pod_roles_create,
    pod_roles_delete,
    pod_roles_list,
    pod_roles_update,
)
from ..openapi_client.api.pods import pod_join
from ..openapi_client.models.handover_request import HandoverRequest
from ..openapi_client.models.handover_response import HandoverResponse
from ..openapi_client.models.member_work_response import MemberWorkResponse
from ..openapi_client.models.pod_join_request_approve_request import (
    PodJoinRequestApproveRequest,
)
from ..openapi_client.models.pod_join_request_create_response import (
    PodJoinRequestCreateResponse,
)
from ..openapi_client.models.pod_join_request_list_response import (
    PodJoinRequestListResponse,
)
from ..openapi_client.models.pod_join_request_status import PodJoinRequestStatus
from ..openapi_client.models.pod_member_add_request import PodMemberAddRequest
from ..openapi_client.models.pod_member_detail_response import (
    PodMemberDetailResponse,
)
from ..openapi_client.models.pod_member_list_response import PodMemberListResponse
from ..openapi_client.models.pod_member_response import PodMemberResponse
from ..openapi_client.models.pod_member_update_role_request import (
    PodMemberUpdateRoleRequest,
)
from ..openapi_client.models.pod_role_create_request import PodRoleCreateRequest
from ..openapi_client.models.pod_role_list_response import PodRoleListResponse
from ..openapi_client.models.pod_role_permissions_replace_request import (
    PodRolePermissionsReplaceRequest,
)
from ..openapi_client.models.pod_role_permissions_response import (
    PodRolePermissionsResponse,
)
from ..openapi_client.models.pod_role_response import PodRoleResponse
from ..openapi_client.types import UNSET
from .base import BoundResource, as_uuid


class PodMembers(BoundResource):
    """The people in a pod, and the roles each holds.

    Adding, re-roling and removing take ``pod.member.manage``, and nobody may
    hand out or take away more than they hold themselves: an editor manages
    people up to editor. The server enforces both and answers 403 otherwise.
    """

    def list(
        self,
        *,
        limit: int = 100,
        page_token: str | None = None,
    ) -> PodMemberListResponse:
        return self._call(
            pod_member_list,
            self._pod_uuid(),
            limit=limit,
            page_token=page_token if page_token is not None else UNSET,
        )

    def get(self, pod_member_id: str | UUID) -> PodMemberDetailResponse:
        """One member, by pod-member id."""
        return self._call(pod_member_get, self._pod_uuid(), as_uuid(pod_member_id))

    def lookup_by_email(self, email: str) -> PodMemberDetailResponse:
        """The member signed in with ``email``; 404 when nobody is."""
        return self._call(pod_member_lookup_by_email, self._pod_uuid(), email=email)

    def lookup_by_user_id(self, user_id: str | UUID) -> PodMemberDetailResponse:
        """The member who is user ``user_id``; 404 when they are not in the pod."""
        return self._call(
            pod_member_lookup_by_user_id, self._pod_uuid(), as_uuid(user_id)
        )

    def add(
        self, organization_member_id: str | UUID, *, roles: list[str]
    ) -> PodMemberResponse:
        """Add an organization member to the pod with ``roles`` (at least one).

        Roles are system names (``POD_ADMIN``, ``POD_EDITOR``, ``POD_USER``,
        ``POD_VIEWER``) or a custom role's name.
        """
        return self._call(
            pod_member_add,
            self._pod_uuid(),
            body={
                "organization_member_id": str(as_uuid(organization_member_id)),
                "roles": list(roles),
            },
            body_model=PodMemberAddRequest,
        )

    def update_roles(
        self, pod_member_id: str | UUID, *, roles: list[str]
    ) -> PodMemberResponse:
        """Replace a member's roles with ``roles`` (at least one)."""
        return self._call(
            pod_member_update_roles,
            self._pod_uuid(),
            as_uuid(pod_member_id),
            body={"roles": list(roles)},
            body_model=PodMemberUpdateRoleRequest,
        )

    def remove(self, pod_member_id: str | UUID) -> None:
        """Remove a member from the pod. The last admin cannot be removed."""
        self._call(pod_member_remove, self._pod_uuid(), as_uuid(pod_member_id))

    def work(self, user_id: str | UUID) -> MemberWorkResponse:
        """What user ``user_id`` owns in the pod, by kind, and which of it you
        may hand over. Works for someone who has left."""
        return self._call(pod_member_work, self._pod_uuid(), as_uuid(user_id))

    def hand_over(
        self,
        from_user_id: str | UUID,
        to_user_id: str | UUID,
        *,
        include_personal: bool = False,
    ) -> HandoverResponse:
        """Make ``to_user_id`` responsible for what ``from_user_id`` owned.

        ``include_personal`` also moves what only that person could see, and is
        refused while they are still in the pod.
        """
        return self._call(
            pod_member_hand_over,
            self._pod_uuid(),
            body={
                "from_user_id": str(as_uuid(from_user_id)),
                "to_user_id": str(as_uuid(to_user_id)),
                "include_personal": include_personal,
            },
            body_model=HandoverRequest,
        )

    def join(self) -> PodMemberResponse:
        """Join the pod yourself, where its join policy lets organization
        members in without asking. Otherwise request access with
        ``pod.join_requests.create()``."""
        return self._call(pod_join, self._pod_uuid())


class PodRoles(BoundResource):
    """A pod's roles: the four system roles and any custom ones.

    A custom role is a name and a set of permission ids; ``replace_permissions``
    sets which resources it reaches and how. Managing roles takes a pod admin.
    """

    def list(self) -> PodRoleListResponse:
        return self._call(pod_roles_list, self._pod_uuid())

    def create(
        self,
        name: str,
        *,
        description: str | None = None,
        permission_ids: list[str] | None = None,
    ) -> PodRoleResponse:
        return self._call(
            pod_roles_create,
            self._pod_uuid(),
            body=_role_body(name, description, permission_ids),
            body_model=PodRoleCreateRequest,
        )

    def update(
        self,
        role_name: str,
        *,
        description: str | None = None,
        permission_ids: list[str] | None = None,
    ) -> PodRoleResponse:
        """Replace a custom role's description and permission ids.

        A replace, not a merge: the server sets both from this call, so a
        description or permission left out is cleared. Read the role from
        :meth:`list` first to keep what should stay. Roles cannot be renamed.
        """
        return self._call(
            pod_roles_update,
            self._pod_uuid(),
            role_name,
            body=_role_body(role_name, description, list(permission_ids or [])),
            body_model=PodRoleCreateRequest,
        )

    def delete(self, role_name: str) -> None:
        """Delete a custom role. System roles cannot be deleted."""
        self._call(pod_roles_delete, self._pod_uuid(), role_name)

    def permissions(self, role_name: str) -> PodRolePermissionsResponse:
        """The per-resource permissions a role holds."""
        return self._call(pod_role_permissions_get, self._pod_uuid(), role_name)

    def replace_permissions(
        self, role_name: str, grants: list[dict[str, Any]]
    ) -> PodRolePermissionsResponse:
        """Replace a role's per-resource permissions.

        Each grant is ``{"resource_type": ..., "resource_name": ...,
        "permission_ids": [...]}``; what is not listed is taken away.
        """
        return self._call(
            pod_role_permissions_replace,
            self._pod_uuid(),
            role_name,
            body={"grants": list(grants)},
            body_model=PodRolePermissionsReplaceRequest,
        )


def _role_body(
    name: str, description: str | None, permission_ids: list[str] | None
) -> dict[str, Any]:
    body: dict[str, Any] = {"name": name}
    if description is not None:
        body["description"] = description
    if permission_ids is not None:
        body["permission_ids"] = list(permission_ids)
    return body


class PodJoinRequests(BoundResource):
    """Asking to join a pod, and answering those who ask.

    ``create``, ``mine`` and ``withdraw`` are the asker's own request;
    ``list``, ``approve`` and ``reject`` take ``pod.member.manage``.
    """

    def list(
        self,
        *,
        status: PodJoinRequestStatus | str = PodJoinRequestStatus.PENDING,
        limit: int = 100,
        page_token: str | None = None,
    ) -> PodJoinRequestListResponse:
        """Requests in ``status``: ``PENDING`` (the default), ``APPROVED``,
        ``REJECTED`` or ``WITHDRAWN``."""
        return self._call(
            pod_join_request_list,
            self._pod_uuid(),
            status_filter=PodJoinRequestStatus(str(status).upper()),
            limit=limit,
            page_token=page_token if page_token is not None else UNSET,
        )

    def approve(
        self,
        join_request_id: str | UUID,
        *,
        pod_role: str | None = None,
        org_role: str | None = None,
    ) -> PodJoinRequestCreateResponse:
        """Let the asker in, as ``pod_role`` (``POD_USER`` by default); one who
        is not yet in the organization joins it as ``org_role``
        (``ORG_MEMBER`` by default)."""
        body: dict[str, Any] = {}
        if pod_role is not None:
            body["pod_role"] = pod_role
        if org_role is not None:
            body["org_role"] = org_role
        return self._call(
            pod_join_request_approve,
            self._pod_uuid(),
            as_uuid(join_request_id),
            body=body,
            body_model=PodJoinRequestApproveRequest,
        )

    def reject(self, join_request_id: str | UUID) -> PodJoinRequestCreateResponse:
        return self._call(
            pod_join_request_reject, self._pod_uuid(), as_uuid(join_request_id)
        )

    def create(self) -> PodJoinRequestCreateResponse:
        """Ask to join the pod."""
        return self._call(pod_join_request_create, self._pod_uuid())

    def mine(self) -> PodJoinRequestCreateResponse | None:
        """Your own request to join, or None when you have not asked."""
        return self._call(pod_join_request_me, self._pod_uuid())

    def withdraw(self) -> PodJoinRequestCreateResponse:
        """Withdraw your own pending request."""
        return self._call(pod_join_request_withdraw, self._pod_uuid())
