from __future__ import annotations

from datetime import datetime

from ..openapi_client.api.organizations import (
    org_apps_list,
    org_create,
    org_get,
    org_home,
    org_home_seen_get,
    org_home_seen_set,
    org_invitation_accept,
    org_invitation_get,
    org_invitation_invite,
    org_invitation_list,
    org_invitation_list_mine,
    org_invitation_revoke,
    org_join_auto_join,
    org_list,
    org_member_list,
    org_member_remove,
    org_member_update_role,
    org_navigation,
    org_needs_you_list,
    org_permissions_me,
    org_recents_get,
)
from ..openapi_client.models.home_seen_request import HomeSeenRequest
from ..openapi_client.models.home_seen_response import HomeSeenResponse
from ..openapi_client.models.navigation_response import NavigationResponse
from ..openapi_client.models.needs_you_response import NeedsYouResponse
from ..openapi_client.models.organization_app_list_response import (
    OrganizationAppListResponse,
)
from ..openapi_client.models.organization_create_request import (
    OrganizationCreateRequest,
)
from ..openapi_client.models.organization_effective_permissions_response import (
    OrganizationEffectivePermissionsResponse,
)
from ..openapi_client.models.organization_home_response import OrganizationHomeResponse
from ..openapi_client.models.organization_invitation_list_response import (
    OrganizationInvitationListResponse,
)
from ..openapi_client.models.organization_invitation_request import (
    OrganizationInvitationRequest,
)
from ..openapi_client.models.organization_invitation_response import (
    OrganizationInvitationResponse,
)
from ..openapi_client.models.organization_invitation_status import (
    OrganizationInvitationStatus,
)
from ..openapi_client.models.organization_list_response import OrganizationListResponse
from ..openapi_client.models.organization_member_response import (
    OrganizationMemberResponse,
)
from ..openapi_client.models.organization_message_response import (
    OrganizationMessageResponse,
)
from ..openapi_client.models.organization_member_list_response import (
    OrganizationMemberListResponse,
)
from ..openapi_client.models.organization_recents_response import (
    OrganizationRecentsResponse,
)
from ..openapi_client.models.organization_response import OrganizationResponse
from ..openapi_client.models.update_member_role_request import UpdateMemberRoleRequest
from ..openapi_client.types import UNSET, Unset
from .base import BoundResource, Resource, as_uuid


def _invitation_status(
    status: OrganizationInvitationStatus | str | None,
) -> OrganizationInvitationStatus | Unset:
    if status is None:
        return UNSET
    return OrganizationInvitationStatus(str(status).upper())


class Orgs(Resource):
    def list(
        self, *, limit: int = 100, page_token: str | None = None
    ) -> OrganizationListResponse:
        """One page of the organizations you belong to.

        ``next_page_token`` is the only way past ``limit``; a caller resolving a
        name against this list sees a prefix without it, and reports "not found"
        for something that is there.
        """
        return self._call(
            org_list,
            limit=limit,
            page_token=page_token if page_token is not None else UNSET,
        )

    def create(self, *, name: str) -> OrganizationResponse:
        return self._call(
            org_create,
            body={"name": name},
            body_model=OrganizationCreateRequest,
        )

    def get(self, org_id: str) -> OrganizationResponse:
        return self._call(org_get, as_uuid(org_id))

    def navigation(self) -> NavigationResponse:
        """Every organization you belong to, each with the pods you can see.

        One call instead of listing organizations and then a pod list per
        organization. Names and ids only; use :meth:`home` for one
        organization's apps, agents and roles.
        """
        return self._call(org_navigation)

    def home(self, org_id: str) -> OrganizationHomeResponse:
        """One organization's pods, with their apps, agents and your roles."""
        return self._call(org_home, as_uuid(org_id))

    def needs_you(self, org_id: str, *, limit: int = 100) -> NeedsYouResponse:
        """Everything waiting on you in every pod you may open, oldest first.

        Questions, approvals and permission requests in your conversations,
        workflow forms and decisions assigned to you, and contacts waiting on a
        person where you look after contacts -- one call, not one per pod.
        """
        return self._call(org_needs_you_list, as_uuid(org_id), limit=limit)

    def recents(
        self,
        org_id: str,
        *,
        days: int = 14,
        chats: int = 10,
        timezone: str = "UTC",
    ) -> OrganizationRecentsResponse:
        """Each pod's latest chats, the automations that ran, and your
        conversations per day in ``timezone`` (an IANA name)."""
        return self._call(
            org_recents_get,
            as_uuid(org_id),
            days=days,
            chats=chats,
            timezone=timezone,
        )

    def apps(self, org_id: str) -> OrganizationAppListResponse:
        """Every app you may open across the organization's pods, newest first."""
        return self._call(org_apps_list, as_uuid(org_id))

    def home_seen(self, org_id: str) -> HomeSeenResponse:
        """When you last marked the organization's Home seen."""
        return self._call(org_home_seen_get, as_uuid(org_id))

    def mark_home_seen(
        self, org_id: str, *, seen_at: datetime | None = None
    ) -> HomeSeenResponse:
        """Mark Home seen as of ``seen_at`` (aware), or now. It never moves back."""
        if seen_at is None:
            return self._call(org_home_seen_set, as_uuid(org_id))
        return self._call(
            org_home_seen_set,
            as_uuid(org_id),
            body={"seen_at": seen_at.isoformat()},
            body_model=HomeSeenRequest,
        )

    def permissions(self, org_id: str) -> OrganizationEffectivePermissionsResponse:
        """The organization-level permission ids you hold in ``org_id``."""
        return self._call(org_permissions_me, as_uuid(org_id))

    # -- members and invitations ---------------------------------------------
    #
    # Managing members and invitations takes an organization owner or editor;
    # nobody may grant or take away a role above their own. The server
    # enforces both and answers 403 otherwise.

    def members(
        self, org_id: str, *, limit: int = 100, page_token: str | None = None
    ) -> OrganizationMemberListResponse:
        """One page of the organization's members."""
        return self._call(
            org_member_list,
            as_uuid(org_id),
            limit=limit,
            page_token=page_token if page_token is not None else UNSET,
        )

    def update_member_role(
        self, org_id: str, member_id: str, *, role: str
    ) -> OrganizationMemberResponse:
        """Set an organization member's role: ``ORG_OWNER``, ``ORG_EDITOR``
        or ``ORG_MEMBER``. ``member_id`` is the membership id, not the user's."""
        return self._call(
            org_member_update_role,
            as_uuid(org_id),
            as_uuid(member_id),
            body={"role": role},
            body_model=UpdateMemberRoleRequest,
        )

    def remove_member(self, org_id: str, member_id: str) -> None:
        """Remove a member from the organization, and so from its pods."""
        self._call(org_member_remove, as_uuid(org_id), as_uuid(member_id))

    def invite(
        self,
        org_id: str,
        *,
        email: str,
        role: str = "ORG_MEMBER",
        pod_id: str | None = None,
        pod_role: str | None = None,
        note: str | None = None,
        redirect_uri: str | None = None,
    ) -> OrganizationInvitationResponse:
        """Invite ``email`` into the organization as ``role``.

        With ``pod_id`` they also join that pod as ``pod_role`` on accepting.
        ``note`` is quoted in the invitation email. When the response says
        ``emailed`` is false, nobody was sent it: hand over ``accept_url``.
        """
        body: dict[str, object] = {"email": email, "role": role}
        for key, value in (
            ("pod_id", pod_id),
            ("pod_role", pod_role),
            ("note", note),
            ("redirect_uri", redirect_uri),
        ):
            if value is not None:
                body[key] = value
        return self._call(
            org_invitation_invite,
            as_uuid(org_id),
            body=body,
            body_model=OrganizationInvitationRequest,
        )

    def invitations(
        self,
        org_id: str,
        *,
        status: OrganizationInvitationStatus | str | None = None,
        limit: int = 100,
        page_token: str | None = None,
    ) -> OrganizationInvitationListResponse:
        """The organization's invitations, optionally only those in ``status``."""
        return self._call(
            org_invitation_list,
            as_uuid(org_id),
            status=_invitation_status(status),
            limit=limit,
            page_token=page_token if page_token is not None else UNSET,
        )

    def my_invitations(
        self,
        *,
        status: OrganizationInvitationStatus | str | None = None,
        limit: int = 100,
        page_token: str | None = None,
    ) -> OrganizationInvitationListResponse:
        """Invitations addressed to you, from any organization."""
        return self._call(
            org_invitation_list_mine,
            status=_invitation_status(status),
            limit=limit,
            page_token=page_token if page_token is not None else UNSET,
        )

    def get_invitation(self, invitation_id: str) -> OrganizationInvitationResponse:
        return self._call(org_invitation_get, as_uuid(invitation_id))

    def revoke_invitation(self, invitation_id: str) -> None:
        """Revoke a pending invitation so its link no longer lets anyone in."""
        self._call(org_invitation_revoke, as_uuid(invitation_id))

    def accept_invitation(self, invitation_id: str) -> OrganizationMessageResponse:
        """Accept an invitation addressed to you."""
        return self._call(org_invitation_accept, as_uuid(invitation_id))

    def join(self, org_id: str) -> OrganizationResponse:
        """Join an organization your email domain may join without an invitation."""
        return self._call(org_join_auto_join, as_uuid(org_id))


class BoundOrg(BoundResource):
    def get(self) -> OrganizationResponse:
        return self._call(org_get, self._org_uuid())

    def members(
        self, *, limit: int = 100, page_token: str | None = None
    ) -> OrganizationMemberListResponse:
        return self._call(
            org_member_list,
            self._org_uuid(),
            limit=limit,
            page_token=page_token if page_token is not None else UNSET,
        )

    def home(self) -> OrganizationHomeResponse:
        """This organization's pods, with their apps, agents and your roles."""
        return self._call(org_home, self._org_uuid())

    def permissions(self) -> OrganizationEffectivePermissionsResponse:
        """The organization-level permission ids you hold here, such as
        ``org.installation.manage``."""
        return self._call(org_permissions_me, self._org_uuid())
