from __future__ import annotations

from typing import Optional, Sequence, Tuple
from uuid import UUID

from app.modules.identity.contracts import (
    OrganizationMemberEntity,
    OrganizationRole,
    can_grant_org_role,
)
from app.modules.pod.domain.errors import (
    PodAccessDeniedError,
    PodConflictError,
    PodJoinRequestNotFoundError,
    PodNotFoundError,
)
from app.modules.pod.domain.pod_entities import (
    PodJoinPolicy,
    PodJoinRequestEntity,
    PodJoinRequestStatus,
    PodMemberEntity,
    PodRole,
)
from app.modules.pod.domain.ports import (
    OpenPodsPort,
    OrganizationMembershipPort,
    PodJoinRequestRepositoryPort,
    PodMemberRepositoryPort,
    PodRepositoryPort,
)
from app.modules.pod.services.pod_join_limits import cap_joins, record_self_join
from app.modules.pod.services.pod_role_service import PodRoleService
from app.modules.pod.domain.visibility import normalize_role_list
from app.core.authorization.permissions import Permissions

#: Default pods read per statement while joining someone to them.
_DEFAULT_POD_PAGE = 100


class PodJoinRequestService:
    def __init__(
        self,
        pod_join_request_repository: PodJoinRequestRepositoryPort,
        pod_member_repository: PodMemberRepositoryPort,
        pod_repository: PodRepositoryPort,
        organization_repository: OrganizationMembershipPort,
        pod_role_service: PodRoleService | None = None,
        open_pods: OpenPodsPort | None = None,
    ):
        self.pod_join_request_repository = pod_join_request_repository
        self.pod_member_repository = pod_member_repository
        self.pod_repository = pod_repository
        self.organization_repository = organization_repository
        self.pod_role_service = pod_role_service
        self._open_pods = open_pods

    async def _require_manage_permission(
        self,
        *,
        pod_id: UUID,
        organization_id: UUID,
        requester_user_id: UUID,
    ) -> OrganizationMemberEntity:
        requester_org_member = await self.organization_repository.get_member(
            requester_user_id, organization_id
        )
        if not requester_org_member:
            raise PodAccessDeniedError("Requester is not a member of the organization")

        if requester_org_member.role == OrganizationRole.ORG_OWNER:
            return requester_org_member

        # By permission, as adding a member is: deciding a request *is* adding
        # a member, and what may add one is ``pod.member.manage``. An
        # organization editor used to pass here on their organization role
        # alone, for a pod they could not open, and then skipped the bound below
        # -- so they could approve their own request as POD_ADMIN.
        requester_pod_member = (
            await self.pod_member_repository.get_by_pod_and_org_member(
                pod_id, requester_org_member.id
            )
        )
        if not requester_pod_member or not (
            await self.pod_member_repository.roles_grant_permission(
                pod_id,
                normalize_role_list(requester_pod_member.roles),
                Permissions.POD_MEMBER_MANAGE,
            )
        ):
            raise PodAccessDeniedError(
                "Only organization owners or people who manage this pod's "
                "members can manage join requests"
            )

        return requester_org_member

    def _policy_allows_self_join(
        self,
        join_policy: PodJoinPolicy,
        org_member: Optional[OrganizationMemberEntity],
    ) -> bool:
        """Whether the pod's join policy already entitles this user to join.

        PUBLIC pods admit anyone; ORG_MEMBERS pods admit existing org members.
        INVITE_ONLY never self-admits.
        """
        if join_policy == PodJoinPolicy.PUBLIC:
            return True
        if join_policy == PodJoinPolicy.ORG_MEMBERS:
            return org_member is not None
        return False

    async def _ensure_org_membership_for_join(
        self,
        *,
        pod,
        requester_user_id: UUID,
        org_member: Optional[OrganizationMemberEntity],
    ) -> Tuple[OrganizationMemberEntity, Optional[OrganizationMemberEntity]]:
        """Resolve the requester's org membership per the pod's join policy.

        Returns ``(org_member, created_org_member)`` where ``created_org_member``
        is non-None only when a new org membership was created (PUBLIC pods), so
        the caller can sync org-level authorization. Raises when the policy
        forbids a self-join for this user.
        """
        join_policy = pod.config.join_policy
        created_org_member: Optional[OrganizationMemberEntity] = None
        if join_policy == PodJoinPolicy.PUBLIC:
            if org_member is None:
                org_member = await self.organization_repository.add_member(
                    OrganizationMemberEntity(
                        user_id=requester_user_id,
                        organization_id=pod.organization_id,
                        role=OrganizationRole.ORG_MEMBER,
                    )
                )
                created_org_member = org_member
        elif join_policy == PodJoinPolicy.ORG_MEMBERS:
            if org_member is None:
                raise PodAccessDeniedError(
                    "Only organization members can join this pod"
                )
        else:  # INVITE_ONLY
            raise PodAccessDeniedError(
                "This pod is invite-only; request to join instead"
            )
        return org_member, created_org_member

    async def _ensure_pod_membership(
        self,
        *,
        pod_id: UUID,
        org_member: OrganizationMemberEntity,
        requester_user_id: UUID,
    ) -> PodMemberEntity:
        """Idempotently add the org member to the pod with the base USER role."""
        existing_pod_member = (
            await self.pod_member_repository.get_by_pod_and_org_member(
                pod_id, org_member.id
            )
        )
        if existing_pod_member:
            return existing_pod_member

        pod_member = PodMemberEntity(
            pod_id=pod_id,
            organization_member_id=org_member.id,
            roles=[PodRole.USER.value],
        )
        created = await self.pod_member_repository.create(pod_member)
        if self.pod_role_service is not None:
            created.roles = await self.pod_role_service.sync_member_roles(
                pod_id=pod_id,
                pod_member_id=created.id,
                roles=[PodRole.USER],
                added_by_user_id=requester_user_id,
            )
        else:
            created.roles = [PodRole.USER.value]
        return created

    async def request_join(
        self,
        pod_id: UUID,
        requester_user_id: UUID,
    ) -> Tuple[PodJoinRequestEntity, Optional[OrganizationMemberEntity]]:
        """Request to join a pod, or self-join immediately when policy allows.

        When the pod's join policy already entitles the requester to join
        (PUBLIC, or ORG_MEMBERS for an existing org member), the membership is
        created right away and an ``APPROVED`` request is returned — skipping the
        pending/approval round-trip. Otherwise a ``PENDING`` request is created.

        Returns the request plus the org member that was *created* as part of an
        auto-join (``None`` otherwise), so the caller can sync org-level
        authorization for the new member.
        """
        # A caller who belongs to nothing here still gets a real answer -- 404
        # only when the pod is absent -- and that is the promise, not an
        # oversight. PS-POD-020 has an invite-only pod "refuse every self-join
        # and point the person at requesting access instead", which cannot be
        # said to someone the route pretends not to recognise, and PS-POD-021
        # has their request recorded as pending for an admin to decide. Both
        # describe a person who was told a pod exists and has no other way in.
        # Answering 404 to a non-member would honour PS-ACCESS-031's
        # non-disclosure at the cost of both, leaving the only route into a pod
        # open exclusively to people already inside it. Reviewed and kept: do
        # not "harden" this into a 404.
        pod = await self.pod_repository.get(pod_id)
        if not pod:
            raise PodNotFoundError()

        org_member = await self.organization_repository.get_member(
            requester_user_id, pod.organization_id
        )
        if org_member:
            if org_member.role == OrganizationRole.ORG_OWNER:
                raise PodConflictError("Org owner has access to all pods by default")

            existing_pod_member = (
                await self.pod_member_repository.get_by_pod_and_org_member(
                    pod_id, org_member.id
                )
            )
            if existing_pod_member:
                raise PodConflictError("User is already a member of this pod")

        if self._policy_allows_self_join(pod.config.join_policy, org_member):
            outsider = org_member is None
            asked_at = await cap_joins(
                self.pod_join_request_repository, org_member, requester_user_id, pod_id
            )
            org_member, created_org_member = await self._ensure_org_membership_for_join(
                pod=pod,
                requester_user_id=requester_user_id,
                org_member=org_member,
            )
            await self._ensure_pod_membership(
                pod_id=pod_id,
                org_member=org_member,
                requester_user_id=requester_user_id,
            )
            created_request = await record_self_join(
                self.pod_join_request_repository,
                pod_id=pod_id,
                organization_id=pod.organization_id,
                requester_user_id=requester_user_id,
                org_role=org_member.role,
                asked_at=asked_at,
                outsider=outsider,
            )
            return created_request, created_org_member

        existing_pending = (
            await self.pod_join_request_repository.get_pending_by_pod_and_user(
                pod_id,
                requester_user_id,
            )
        )
        if existing_pending:
            return existing_pending, None
        # After the pending check: a retry at the limit returns that request.
        await cap_joins(
            self.pod_join_request_repository, org_member, requester_user_id, pod_id
        )

        entity = PodJoinRequestEntity(
            pod_id=pod_id,
            organization_id=pod.organization_id,
            user_id=requester_user_id,
            status=PodJoinRequestStatus.PENDING,
        )
        entity.mark_requested()
        created = await self.pod_join_request_repository.create(entity)
        return created, None

    async def join_pod(
        self,
        pod_id: UUID,
        requester_user_id: UUID,
    ) -> Tuple[PodMemberEntity, Optional[OrganizationMemberEntity]]:
        """Self-join a pod when its join policy allows it.

        Returns the pod membership plus the org member that was *created* as part
        of joining (``None`` if the user was already an org member), so the caller
        can sync org-level authorization for the new member.
        """
        pod = await self.pod_repository.get(pod_id)
        if not pod:
            raise PodNotFoundError()

        org_member = await self.organization_repository.get_member(
            requester_user_id, pod.organization_id
        )

        if org_member and org_member.role == OrganizationRole.ORG_OWNER:
            raise PodConflictError("Org owner has access to all pods by default")
        asked_at = await cap_joins(
            self.pod_join_request_repository, org_member, requester_user_id, pod_id
        )

        org_member, created_org_member = await self._ensure_org_membership_for_join(
            pod=pod,
            requester_user_id=requester_user_id,
            org_member=org_member,
        )
        created = await self._ensure_pod_membership(
            pod_id=pod_id,
            org_member=org_member,
            requester_user_id=requester_user_id,
        )
        if created_org_member is not None:
            await record_self_join(
                self.pod_join_request_repository,
                pod_id=pod_id,
                organization_id=pod.organization_id,
                requester_user_id=requester_user_id,
                org_role=org_member.role,
                asked_at=asked_at,
                outsider=True,
            )
        return created, created_org_member

    async def join_default_pods(
        self, *, organization_id: UUID, user_id: UUID
    ) -> list[UUID]:
        """Put someone who just joined the organization into its default pods.

        A default pod is one set to take in everyone who joins the
        organization (``auto_join_new_members``) and open to its members; each
        makes them a pod user, the membership a self-join makes. Safe to run
        again: a pod they are already in is not offered, and
        ``_ensure_pod_membership`` would leave it alone if it were. Returns the
        pods they were put in.
        """
        open_pods = self._open_pods
        if open_pods is None:
            # A wiring fault, said as one: a newcomer silently put in no pod
            # would look exactly like an organization with no default pods.
            raise RuntimeError("PodJoinRequestService was built without open_pods")
        org_member = await self.organization_repository.get_member(
            user_id, organization_id
        )
        # Gone again before this ran: there is nobody to put anywhere.
        if org_member is None:
            return []
        # An owner opens every pod already, and `join_pod` refuses them; a
        # membership would be a row that changes nothing they can reach.
        if org_member.role == OrganizationRole.ORG_OWNER:
            return []
        joined: list[UUID] = []
        cursor: str | None = None
        while True:
            pod_ids, cursor = await open_pods.list_auto_join_pod_ids(
                organization_id, org_member.id, _DEFAULT_POD_PAGE, cursor
            )
            for pod_id in pod_ids:
                await self._ensure_pod_membership(
                    pod_id=pod_id, org_member=org_member, requester_user_id=user_id
                )
                joined.append(pod_id)
            if cursor is None:
                return joined

    async def join_default_pod(
        self, *, pod_id: UUID, organization_id: UUID, user_id: UUID, add: bool
    ) -> PodMemberEntity | None:
        """Put a member into one default pod now, as their arrival would later.

        For a caller that has to know they are in it before it answers --
        first-workspace sign-up lands them there in the same response. The
        rows are the ones ``join_default_pods`` writes, so when that handler
        runs for the same arrival it finds them in the pod already and adds
        nothing. With ``add`` false nobody is added: the membership they
        already have is answered, or ``None``, so somebody who left the pod
        is not put back by asking where they work. ``None`` too when they
        are not in the organization.
        """
        org_member = await self.organization_repository.get_member(
            user_id, organization_id
        )
        if org_member is None:
            return None
        if not add:
            return await self.pod_member_repository.get_by_pod_and_org_member(
                pod_id, org_member.id
            )
        return await self._ensure_pod_membership(
            pod_id=pod_id, org_member=org_member, requester_user_id=user_id
        )

    async def get_my_join_request(
        self,
        pod_id: UUID,
        requester_user_id: UUID,
    ) -> Optional[PodJoinRequestEntity]:
        pod = await self.pod_repository.get(pod_id)
        if not pod:
            raise PodNotFoundError()

        # Pending, or the refusal of the last one: a page left open on "request
        # sent" has to be able to learn it was turned down, and an approval is
        # learned by the pod appearing in your list instead.
        latest = await self.pod_join_request_repository.get_latest_by_pod_and_user(
            pod_id,
            requester_user_id,
        )
        if latest and latest.status in (
            PodJoinRequestStatus.PENDING,
            PodJoinRequestStatus.REJECTED,
        ):
            return latest
        return None

    async def list_join_requests(
        self,
        pod_id: UUID,
        requester_user_id: UUID,
        *,
        status: PodJoinRequestStatus | None = PodJoinRequestStatus.PENDING,
        limit: int = 100,
        cursor: str | None = None,
    ) -> Tuple[Sequence[PodJoinRequestEntity], Optional[str]]:
        pod = await self.pod_repository.get(pod_id)
        if not pod:
            raise PodNotFoundError()

        await self._require_manage_permission(
            pod_id=pod.id,
            organization_id=pod.organization_id,
            requester_user_id=requester_user_id,
        )

        return await self.pod_join_request_repository.list_by_pod(
            pod_id,
            status=status,
            limit=limit,
            cursor=cursor,
        )

    async def approve_join_request(
        self,
        pod_id: UUID,
        join_request_id: UUID,
        requester_user_id: UUID,
        *,
        org_role: OrganizationRole = OrganizationRole.ORG_MEMBER,
        pod_role: PodRole = PodRole.USER,
    ) -> Tuple[PodJoinRequestEntity, Optional[OrganizationMemberEntity]]:
        """Approve a pending request, adding the asker to the pod.

        Returns the request and, when approving it made the asker a member of
        the organization, that new membership -- as ``request_join`` does --
        so the caller writes the organization role assignment permission checks
        read. The membership row alone grants nothing.
        """
        pod = await self.pod_repository.get(pod_id)
        if not pod:
            raise PodNotFoundError()

        approver = await self._require_manage_permission(
            pod_id=pod.id,
            organization_id=pod.organization_id,
            requester_user_id=requester_user_id,
        )

        # Locked until this decision commits, so a second one -- an approve and
        # a decline, or a withdrawal -- waits and then finds it already answered,
        # rather than both acting and leaving membership and status disagreeing.
        join_request = await self.pod_join_request_repository.get(
            join_request_id, lock=True
        )
        if not join_request or join_request.pod_id != pod_id:
            raise PodJoinRequestNotFoundError()

        if join_request.status != PodJoinRequestStatus.PENDING:
            raise PodConflictError(
                f"Join request is already {join_request.status.value.lower()}"
            )

        approver_is_org_owner = approver.role == OrganizationRole.ORG_OWNER

        target_org_member = await self.organization_repository.get_member(
            join_request.user_id,
            pod.organization_id,
        )
        created_org_member: OrganizationMemberEntity | None = None
        if not target_org_member:
            # The org role is granted to a brand-new member here, so bound it to
            # what the approver may confer: only an org owner mints owners/editors.
            if not can_grant_org_role(approver.role, org_role):
                raise PodAccessDeniedError("You may not grant that organization role")
            target_org_member = await self.organization_repository.add_member(
                OrganizationMemberEntity(
                    user_id=join_request.user_id,
                    organization_id=pod.organization_id,
                    role=org_role,
                )
            )
            created_org_member = target_org_member

        existing_pod_member = (
            await self.pod_member_repository.get_by_pod_and_org_member(
                pod_id,
                target_org_member.id,
            )
        )
        if not existing_pod_member:
            # Decided before anything is written, as removal does: a refusal
            # leaves the aggregate as it found it. Every approver but an
            # organization owner may only confer pod roles within their own
            # bounds (PS-POD-022); being an organization editor is no exception,
            # as it confers no authority inside a pod they are not a member of.
            if self.pod_role_service is not None:
                await self.pod_role_service.require_role_manager_bounds(
                    pod_id=pod_id,
                    requester_user_id=requester_user_id,
                    target_roles=[pod_role],
                    requester_is_org_owner=approver_is_org_owner,
                )
            pod_member = PodMemberEntity(
                pod_id=pod_id,
                organization_member_id=target_org_member.id,
                roles=[pod_role.value],
            )
            created_member = await self.pod_member_repository.create(pod_member)
            if self.pod_role_service is not None:
                await self.pod_role_service.sync_member_roles(
                    pod_id=pod_id,
                    pod_member_id=created_member.id,
                    roles=[pod_role],
                    added_by_user_id=requester_user_id,
                )

        join_request.mark_approved(
            approved_by_user_id=requester_user_id,
            org_role=target_org_member.role,
            pod_role=pod_role,
        )
        return (
            await self.pod_join_request_repository.update(join_request),
            created_org_member,
        )

    async def reject_join_request(
        self,
        pod_id: UUID,
        join_request_id: UUID,
        requester_user_id: UUID,
    ) -> PodJoinRequestEntity:
        """Turn a pending request down. Whoever may approve one may refuse it."""
        pod = await self.pod_repository.get(pod_id)
        if not pod:
            raise PodNotFoundError()

        await self._require_manage_permission(
            pod_id=pod.id,
            organization_id=pod.organization_id,
            requester_user_id=requester_user_id,
        )

        # Locked until this decision commits, so a second one -- an approve and
        # a decline, or a withdrawal -- waits and then finds it already answered,
        # rather than both acting and leaving membership and status disagreeing.
        join_request = await self.pod_join_request_repository.get(
            join_request_id, lock=True
        )
        if not join_request or join_request.pod_id != pod_id:
            raise PodJoinRequestNotFoundError()
        if join_request.status != PodJoinRequestStatus.PENDING:
            raise PodConflictError(
                f"Join request is already {join_request.status.value.lower()}"
            )

        join_request.mark_rejected(rejected_by_user_id=requester_user_id)
        return await self.pod_join_request_repository.update(join_request)

    async def withdraw_my_join_request(
        self,
        pod_id: UUID,
        requester_user_id: UUID,
    ) -> PodJoinRequestEntity:
        """Take back your own pending request, before anybody has answered it."""
        pod = await self.pod_repository.get(pod_id)
        if not pod:
            raise PodNotFoundError()

        join_request = (
            await self.pod_join_request_repository.get_pending_by_pod_and_user(
                pod_id, requester_user_id, lock=True
            )
        )
        if not join_request:
            raise PodJoinRequestNotFoundError(
                "There is no pending request of yours to take back"
            )

        join_request.mark_withdrawn()
        return await self.pod_join_request_repository.update(join_request)
