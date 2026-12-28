from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.modules.identity.domain.organization_entities import (
    OrganizationMemberEntity,
    OrganizationRole,
)
from app.modules.pod.domain.errors import (
    PodAccessDeniedError,
    PodConflictError,
    PodJoinRateLimitedError,
    PodJoinRequestNotFoundError,
)
from app.modules.pod.domain.events import (
    PodJoinRequestDecidedEvent,
    PodJoinRequestedEvent,
)
from app.modules.pod.domain.pod_entities import (
    PodConfig,
    PodEntity,
    PodJoinPolicy,
    PodJoinRequestEntity,
    PodJoinRequestStatus,
    PodMemberEntity,
    PodRole,
)
from app.modules.pod.services.pod_join_request_service import PodJoinRequestService


def _join_repo() -> AsyncMock:
    """A join-request repository for an account with no outsider joins yet."""
    repo = AsyncMock()
    repo.lock_and_count_outsider_pods.return_value = (0, False)
    return repo


@pytest.mark.asyncio
async def test_request_join_is_idempotent_for_pending_request():
    pod_id = uuid4()
    org_id = uuid4()
    user_id = uuid4()

    pod_repo = AsyncMock()
    pod_repo.get.return_value = PodEntity(
        id=pod_id,
        user_id=uuid4(),
        organization_id=org_id,
        name="Pod",
    )

    join_repo = _join_repo()
    pending = PodJoinRequestEntity(
        pod_id=pod_id,
        organization_id=org_id,
        user_id=user_id,
        status=PodJoinRequestStatus.PENDING,
    )
    join_repo.get_pending_by_pod_and_user.return_value = pending

    pod_member_repo = AsyncMock()
    org_repo = AsyncMock()
    org_repo.get_member.return_value = None

    service = PodJoinRequestService(
        pod_join_request_repository=join_repo,
        pod_member_repository=pod_member_repo,
        pod_repository=pod_repo,
        organization_repository=org_repo,
    )

    result, created_org = await service.request_join(pod_id, user_id)

    assert result == pending
    assert created_org is None
    join_repo.create.assert_not_called()


@pytest.mark.asyncio
async def test_request_join_rejects_when_user_already_has_pod_access_via_org_role():
    pod_id = uuid4()
    org_id = uuid4()
    user_id = uuid4()

    pod_repo = AsyncMock()
    pod_repo.get.return_value = PodEntity(
        id=pod_id,
        user_id=uuid4(),
        organization_id=org_id,
        name="Pod",
    )

    join_repo = _join_repo()
    pod_member_repo = AsyncMock()
    org_repo = AsyncMock()
    org_repo.get_member.return_value = type(
        "OrgMember",
        (),
        {
            "id": uuid4(),
            "role": OrganizationRole.ORG_OWNER,
            "organization_id": org_id,
            "user_id": user_id,
        },
    )()

    service = PodJoinRequestService(
        pod_join_request_repository=join_repo,
        pod_member_repository=pod_member_repo,
        pod_repository=pod_repo,
        organization_repository=org_repo,
    )

    with pytest.raises(PodConflictError):
        await service.request_join(pod_id, user_id)


@pytest.mark.asyncio
async def test_request_join_rejects_owner_with_expected_message():
    pod_id = uuid4()
    org_id = uuid4()
    user_id = uuid4()

    pod_repo = AsyncMock()
    pod_repo.get.return_value = PodEntity(
        id=pod_id,
        user_id=uuid4(),
        organization_id=org_id,
        name="Pod",
    )

    join_repo = _join_repo()
    pod_member_repo = AsyncMock()
    org_repo = AsyncMock()
    org_repo.get_member.return_value = type(
        "OrgMember",
        (),
        {
            "id": uuid4(),
            "role": OrganizationRole.ORG_OWNER,
            "organization_id": org_id,
            "user_id": user_id,
        },
    )()

    service = PodJoinRequestService(
        pod_join_request_repository=join_repo,
        pod_member_repository=pod_member_repo,
        pod_repository=pod_repo,
        organization_repository=org_repo,
    )

    with pytest.raises(
        PodConflictError, match="Org owner has access to all pods by default"
    ):
        await service.request_join(pod_id, user_id)


@pytest.mark.asyncio
async def test_request_join_allows_editor_if_not_pod_member():
    pod_id = uuid4()
    org_id = uuid4()
    user_id = uuid4()
    org_member_id = uuid4()

    pod_repo = AsyncMock()
    pod_repo.get.return_value = PodEntity(
        id=pod_id,
        user_id=uuid4(),
        organization_id=org_id,
        name="Pod",
    )

    created_request = PodJoinRequestEntity(
        pod_id=pod_id,
        organization_id=org_id,
        user_id=user_id,
        status=PodJoinRequestStatus.PENDING,
    )

    join_repo = _join_repo()
    join_repo.get_pending_by_pod_and_user.return_value = None
    join_repo.create.return_value = created_request

    pod_member_repo = AsyncMock()
    pod_member_repo.get_by_pod_and_org_member.return_value = None

    org_repo = AsyncMock()
    org_repo.get_member.return_value = type(
        "OrgMember",
        (),
        {
            "id": org_member_id,
            "role": OrganizationRole.ORG_EDITOR,
            "organization_id": org_id,
            "user_id": user_id,
        },
    )()

    service = PodJoinRequestService(
        pod_join_request_repository=join_repo,
        pod_member_repository=pod_member_repo,
        pod_repository=pod_repo,
        organization_repository=org_repo,
    )

    result, created_org = await service.request_join(pod_id, user_id)

    assert result == created_request
    assert created_org is None
    pod_member_repo.get_by_pod_and_org_member.assert_awaited_once_with(
        pod_id, org_member_id
    )
    join_repo.create.assert_awaited_once()


@pytest.mark.asyncio
async def test_approve_join_request_adds_org_and_pod_membership_when_missing():
    pod_id = uuid4()
    org_id = uuid4()
    requester_id = uuid4()
    target_user_id = uuid4()

    pod_repo = AsyncMock()
    pod_repo.get.return_value = PodEntity(
        id=pod_id,
        user_id=requester_id,
        organization_id=org_id,
        name="Pod",
    )

    join_request = PodJoinRequestEntity(
        id=uuid4(),
        pod_id=pod_id,
        organization_id=org_id,
        user_id=target_user_id,
        status=PodJoinRequestStatus.PENDING,
    )

    join_repo = _join_repo()
    join_repo.get.return_value = join_request
    join_repo.update.side_effect = lambda entity: entity

    pod_member_repo = AsyncMock()
    pod_member_repo.get_by_pod_and_org_member.return_value = None

    requester_org_member = type(
        "OrgMember",
        (),
        {
            "id": uuid4(),
            "role": OrganizationRole.ORG_OWNER,
            "organization_id": org_id,
            "user_id": requester_id,
        },
    )()

    created_target_org_member = type(
        "OrgMember",
        (),
        {
            "id": uuid4(),
            "role": OrganizationRole.ORG_MEMBER,
            "organization_id": org_id,
            "user_id": target_user_id,
        },
    )()

    org_repo = AsyncMock()
    org_repo.get_member.side_effect = [requester_org_member, None]
    org_repo.add_member.return_value = created_target_org_member

    service = PodJoinRequestService(
        pod_join_request_repository=join_repo,
        pod_member_repository=pod_member_repo,
        pod_repository=pod_repo,
        organization_repository=org_repo,
    )

    result, _ = await service.approve_join_request(
        pod_id,
        join_request.id,
        requester_id,
        org_role=OrganizationRole.ORG_MEMBER,
        pod_role=PodRole.USER,
    )

    assert result.status == PodJoinRequestStatus.APPROVED
    org_repo.add_member.assert_awaited_once()
    pod_member_repo.create.assert_awaited_once()


def _approve_setup(*, approver_role, requester_pod_roles=None):
    """Wire mocks for an approve_join_request call that creates a NEW member.

    ``approver_role`` is the approver's org role; ``requester_pod_roles`` (when
    given) makes them a pod member with those roles so an ORG_MEMBER approver can
    still pass ``_require_manage_permission`` via the pod-admin tier.
    """
    pod_id = uuid4()
    org_id = uuid4()
    requester_id = uuid4()
    target_user_id = uuid4()

    pod_repo = AsyncMock()
    pod_repo.get.return_value = PodEntity(
        id=pod_id, user_id=requester_id, organization_id=org_id, name="Pod"
    )

    join_request = PodJoinRequestEntity(
        id=uuid4(),
        pod_id=pod_id,
        organization_id=org_id,
        user_id=target_user_id,
        status=PodJoinRequestStatus.PENDING,
    )
    join_repo = _join_repo()
    join_repo.get.return_value = join_request
    join_repo.update.side_effect = lambda entity: entity

    requester_org_member = _org_member(
        member_id=uuid4(), role=approver_role, org_id=org_id, user_id=requester_id
    )

    pod_member_repo = AsyncMock()
    if requester_pod_roles is not None:
        pod_member_repo.get_by_pod_and_org_member.return_value = PodMemberEntity(
            pod_id=pod_id,
            organization_member_id=requester_org_member.id,
            roles=requester_pod_roles,
        )
    else:
        pod_member_repo.get_by_pod_and_org_member.return_value = None

    org_repo = AsyncMock()
    # First get_member: the approver (in _require_manage_permission); second: the
    # target user (not yet an org member, so a new membership would be created).
    org_repo.get_member.side_effect = [requester_org_member, None]
    org_repo.add_member.side_effect = lambda entity: entity

    service = PodJoinRequestService(
        pod_join_request_repository=join_repo,
        pod_member_repository=pod_member_repo,
        pod_repository=pod_repo,
        organization_repository=org_repo,
    )
    return service, join_request, requester_id, org_repo


@pytest.mark.asyncio
async def test_approve_join_request_org_editor_cannot_grant_org_owner():
    service, join_request, requester_id, org_repo = _approve_setup(
        approver_role=OrganizationRole.ORG_EDITOR
    )

    with pytest.raises(PodAccessDeniedError):
        await service.approve_join_request(
            join_request.pod_id,
            join_request.id,
            requester_id,
            org_role=OrganizationRole.ORG_OWNER,
            pod_role=PodRole.USER,
        )
    org_repo.add_member.assert_not_awaited()


@pytest.mark.asyncio
async def test_approve_join_request_pod_admin_org_member_cannot_grant_org_owner():
    # A pod admin who is only an ORG_MEMBER can approve join requests, but must
    # not be able to mint an org owner through the approval.
    service, join_request, requester_id, org_repo = _approve_setup(
        approver_role=OrganizationRole.ORG_MEMBER,
        requester_pod_roles=[PodRole.ADMIN.value],
    )

    with pytest.raises(PodAccessDeniedError):
        await service.approve_join_request(
            join_request.pod_id,
            join_request.id,
            requester_id,
            org_role=OrganizationRole.ORG_OWNER,
            pod_role=PodRole.USER,
        )
    org_repo.add_member.assert_not_awaited()


@pytest.mark.asyncio
async def test_approve_join_request_org_owner_may_grant_org_owner():
    service, join_request, requester_id, org_repo = _approve_setup(
        approver_role=OrganizationRole.ORG_OWNER
    )

    result, _ = await service.approve_join_request(
        join_request.pod_id,
        join_request.id,
        requester_id,
        org_role=OrganizationRole.ORG_OWNER,
        pod_role=PodRole.USER,
    )

    assert result.status == PodJoinRequestStatus.APPROVED
    org_repo.add_member.assert_awaited_once()
    created = org_repo.add_member.await_args.args[0]
    assert created.role == OrganizationRole.ORG_OWNER


def _org_member(*, member_id, role, org_id, user_id):
    return OrganizationMemberEntity(
        id=member_id, user_id=user_id, organization_id=org_id, role=role
    )


@pytest.mark.asyncio
async def test_request_join_emits_join_requested_event():
    pod_id = uuid4()
    org_id = uuid4()
    user_id = uuid4()

    pod_repo = AsyncMock()
    pod_repo.get.return_value = PodEntity(
        id=pod_id, user_id=uuid4(), organization_id=org_id, name="Pod"
    )

    captured: list[PodJoinRequestEntity] = []

    def _create(entity):
        captured.append(entity)
        return entity

    join_repo = _join_repo()
    join_repo.get_pending_by_pod_and_user.return_value = None
    join_repo.create.side_effect = _create

    pod_member_repo = AsyncMock()
    org_repo = AsyncMock()
    org_repo.get_member.return_value = None

    service = PodJoinRequestService(
        pod_join_request_repository=join_repo,
        pod_member_repository=pod_member_repo,
        pod_repository=pod_repo,
        organization_repository=org_repo,
    )

    await service.request_join(pod_id, user_id)

    assert captured
    events = captured[0].collect_events()
    assert any(isinstance(event, PodJoinRequestedEvent) for event in events)


def _pod_with_policy(pod_id, org_id, policy: PodJoinPolicy) -> PodEntity:
    return PodEntity(
        id=pod_id,
        user_id=uuid4(),
        organization_id=org_id,
        name="Pod",
        config=PodConfig(join_policy=policy),
    )


@pytest.mark.asyncio
async def test_join_pod_invite_only_is_rejected():
    pod_id, org_id, user_id = uuid4(), uuid4(), uuid4()
    pod_repo = AsyncMock()
    pod_repo.get.return_value = _pod_with_policy(
        pod_id, org_id, PodJoinPolicy.INVITE_ONLY
    )
    org_repo = AsyncMock()
    org_repo.get_member.return_value = None

    service = PodJoinRequestService(
        pod_join_request_repository=_join_repo(),
        pod_member_repository=AsyncMock(),
        pod_repository=pod_repo,
        organization_repository=org_repo,
    )

    with pytest.raises(PodAccessDeniedError):
        await service.join_pod(pod_id, user_id)


@pytest.mark.asyncio
async def test_join_pod_org_members_requires_org_membership():
    pod_id, org_id, user_id = uuid4(), uuid4(), uuid4()
    pod_repo = AsyncMock()
    pod_repo.get.return_value = _pod_with_policy(
        pod_id, org_id, PodJoinPolicy.ORG_MEMBERS
    )
    org_repo = AsyncMock()
    org_repo.get_member.return_value = None

    service = PodJoinRequestService(
        pod_join_request_repository=_join_repo(),
        pod_member_repository=AsyncMock(),
        pod_repository=pod_repo,
        organization_repository=org_repo,
    )

    with pytest.raises(PodAccessDeniedError):
        await service.join_pod(pod_id, user_id)


@pytest.mark.asyncio
async def test_join_pod_public_creates_org_and_pod_membership():
    pod_id, org_id, user_id, org_member_id = uuid4(), uuid4(), uuid4(), uuid4()
    pod_repo = AsyncMock()
    pod_repo.get.return_value = _pod_with_policy(pod_id, org_id, PodJoinPolicy.PUBLIC)

    org_repo = AsyncMock()
    org_repo.get_member.return_value = None
    created_org_member = _org_member(
        member_id=org_member_id,
        role=OrganizationRole.ORG_MEMBER,
        org_id=org_id,
        user_id=user_id,
    )
    org_repo.add_member.return_value = created_org_member

    pod_member_repo = AsyncMock()
    pod_member_repo.get_by_pod_and_org_member.return_value = None
    pod_member_repo.create.return_value = PodMemberEntity(
        pod_id=pod_id,
        organization_member_id=org_member_id,
        roles=[PodRole.USER.value],
    )

    service = PodJoinRequestService(
        pod_join_request_repository=_join_repo(),
        pod_member_repository=pod_member_repo,
        pod_repository=pod_repo,
        organization_repository=org_repo,
    )

    member, new_org_member = await service.join_pod(pod_id, user_id)

    assert new_org_member is created_org_member
    assert member.roles == [PodRole.USER.value]
    org_repo.add_member.assert_awaited_once()
    pod_member_repo.create.assert_awaited_once()


@pytest.mark.asyncio
async def test_join_pod_org_member_joins_without_new_org_member():
    pod_id, org_id, user_id, org_member_id = uuid4(), uuid4(), uuid4(), uuid4()
    pod_repo = AsyncMock()
    pod_repo.get.return_value = _pod_with_policy(
        pod_id, org_id, PodJoinPolicy.ORG_MEMBERS
    )

    org_repo = AsyncMock()
    org_repo.get_member.return_value = _org_member(
        member_id=org_member_id,
        role=OrganizationRole.ORG_MEMBER,
        org_id=org_id,
        user_id=user_id,
    )

    pod_member_repo = AsyncMock()
    pod_member_repo.get_by_pod_and_org_member.return_value = None
    pod_member_repo.create.return_value = PodMemberEntity(
        pod_id=pod_id,
        organization_member_id=org_member_id,
        roles=[PodRole.USER.value],
    )

    service = PodJoinRequestService(
        pod_join_request_repository=_join_repo(),
        pod_member_repository=pod_member_repo,
        pod_repository=pod_repo,
        organization_repository=org_repo,
    )

    member, new_org_member = await service.join_pod(pod_id, user_id)

    assert new_org_member is None
    org_repo.add_member.assert_not_called()
    pod_member_repo.create.assert_awaited_once()
    assert member.roles == [PodRole.USER.value]


@pytest.mark.asyncio
async def test_request_join_public_pod_auto_joins_and_returns_approved():
    pod_id, org_id, user_id, org_member_id = uuid4(), uuid4(), uuid4(), uuid4()
    pod_repo = AsyncMock()
    pod_repo.get.return_value = _pod_with_policy(pod_id, org_id, PodJoinPolicy.PUBLIC)

    org_repo = AsyncMock()
    org_repo.get_member.return_value = None
    created_org_member = _org_member(
        member_id=org_member_id,
        role=OrganizationRole.ORG_MEMBER,
        org_id=org_id,
        user_id=user_id,
    )
    org_repo.add_member.return_value = created_org_member

    pod_member_repo = AsyncMock()
    pod_member_repo.get_by_pod_and_org_member.return_value = None
    pod_member_repo.create.return_value = PodMemberEntity(
        pod_id=pod_id,
        organization_member_id=org_member_id,
        roles=[PodRole.USER.value],
    )

    join_repo = _join_repo()
    join_repo.get_pending_by_pod_and_user.return_value = None
    join_repo.create.side_effect = lambda entity: entity

    service = PodJoinRequestService(
        pod_join_request_repository=join_repo,
        pod_member_repository=pod_member_repo,
        pod_repository=pod_repo,
        organization_repository=org_repo,
    )

    request, created_org = await service.request_join(pod_id, user_id)

    assert request.status == PodJoinRequestStatus.APPROVED
    assert created_org is created_org_member
    org_repo.add_member.assert_awaited_once()
    pod_member_repo.create.assert_awaited_once()
    join_repo.create.assert_awaited_once()


@pytest.mark.asyncio
async def test_request_join_org_members_pod_auto_joins_existing_member():
    pod_id, org_id, user_id, org_member_id = uuid4(), uuid4(), uuid4(), uuid4()
    pod_repo = AsyncMock()
    pod_repo.get.return_value = _pod_with_policy(
        pod_id, org_id, PodJoinPolicy.ORG_MEMBERS
    )

    org_repo = AsyncMock()
    org_repo.get_member.return_value = _org_member(
        member_id=org_member_id,
        role=OrganizationRole.ORG_MEMBER,
        org_id=org_id,
        user_id=user_id,
    )

    pod_member_repo = AsyncMock()
    pod_member_repo.get_by_pod_and_org_member.return_value = None
    pod_member_repo.create.return_value = PodMemberEntity(
        pod_id=pod_id,
        organization_member_id=org_member_id,
        roles=[PodRole.USER.value],
    )

    join_repo = _join_repo()
    join_repo.get_pending_by_pod_and_user.return_value = None
    join_repo.create.side_effect = lambda entity: entity

    service = PodJoinRequestService(
        pod_join_request_repository=join_repo,
        pod_member_repository=pod_member_repo,
        pod_repository=pod_repo,
        organization_repository=org_repo,
    )

    request, created_org = await service.request_join(pod_id, user_id)

    assert request.status == PodJoinRequestStatus.APPROVED
    assert created_org is None
    org_repo.add_member.assert_not_called()
    pod_member_repo.create.assert_awaited_once()


@pytest.mark.asyncio
async def test_request_join_org_members_pod_creates_pending_for_non_member():
    pod_id, org_id, user_id = uuid4(), uuid4(), uuid4()
    pod_repo = AsyncMock()
    pod_repo.get.return_value = _pod_with_policy(
        pod_id, org_id, PodJoinPolicy.ORG_MEMBERS
    )

    org_repo = AsyncMock()
    org_repo.get_member.return_value = None

    join_repo = _join_repo()
    join_repo.get_pending_by_pod_and_user.return_value = None
    join_repo.create.side_effect = lambda entity: entity

    pod_member_repo = AsyncMock()

    service = PodJoinRequestService(
        pod_join_request_repository=join_repo,
        pod_member_repository=pod_member_repo,
        pod_repository=pod_repo,
        organization_repository=org_repo,
    )

    request, created_org = await service.request_join(pod_id, user_id)

    assert request.status == PodJoinRequestStatus.PENDING
    assert created_org is None
    org_repo.add_member.assert_not_called()
    pod_member_repo.create.assert_not_called()


def _decided_events(entity: PodJoinRequestEntity) -> list[PodJoinRequestDecidedEvent]:
    return [
        event
        for event in entity.collect_events()
        if isinstance(event, PodJoinRequestDecidedEvent)
    ]


@pytest.mark.asyncio
async def test_approving_someone_elses_request_tells_them():
    service, join_request, approver_id, _ = _approve_setup(
        approver_role=OrganizationRole.ORG_OWNER
    )

    result, _ = await service.approve_join_request(
        join_request.pod_id, join_request.id, approver_id
    )

    [event] = _decided_events(result)
    assert event.approved is True
    assert event.requester_user_id == join_request.user_id
    assert event.decided_by_user_id == approver_id


@pytest.mark.asyncio
async def test_an_open_door_admitting_the_asker_sends_no_answer():
    """The asker's own click let them in; there is nobody to hear from."""
    pod_id, org_id, user_id = uuid4(), uuid4(), uuid4()
    pod_repo = AsyncMock()
    pod_repo.get.return_value = _pod_with_policy(pod_id, org_id, PodJoinPolicy.PUBLIC)
    org_repo = AsyncMock()
    org_repo.get_member.return_value = None
    org_repo.add_member.return_value = _org_member(
        member_id=uuid4(),
        role=OrganizationRole.ORG_MEMBER,
        org_id=org_id,
        user_id=user_id,
    )
    pod_member_repo = AsyncMock()
    pod_member_repo.get_by_pod_and_org_member.return_value = None
    pod_member_repo.create.side_effect = lambda entity: entity
    join_repo = _join_repo()
    join_repo.get_pending_by_pod_and_user.return_value = None
    join_repo.create.side_effect = lambda entity: entity
    service = PodJoinRequestService(
        pod_join_request_repository=join_repo,
        pod_member_repository=pod_member_repo,
        pod_repository=pod_repo,
        organization_repository=org_repo,
    )

    request, _ = await service.request_join(pod_id, user_id)

    assert request.status == PodJoinRequestStatus.APPROVED
    assert _decided_events(request) == []


@pytest.mark.asyncio
async def test_reject_marks_the_request_and_tells_the_asker():
    service, join_request, approver_id, org_repo = _approve_setup(
        approver_role=OrganizationRole.ORG_OWNER
    )

    result = await service.reject_join_request(
        join_request.pod_id, join_request.id, approver_id
    )

    assert result.status == PodJoinRequestStatus.REJECTED
    assert result.approved_by_user_id == approver_id
    [event] = _decided_events(result)
    assert event.approved is False
    # Turning someone down never makes them a member of anything.
    org_repo.add_member.assert_not_awaited()


@pytest.mark.asyncio
async def test_reject_needs_the_right_to_manage_members():
    # An organization member who is not in the pod at all.
    service, join_request, approver_id, _ = _approve_setup(
        approver_role=OrganizationRole.ORG_MEMBER
    )

    with pytest.raises(PodAccessDeniedError):
        await service.reject_join_request(
            join_request.pod_id, join_request.id, approver_id
        )
    assert join_request.status == PodJoinRequestStatus.PENDING


@pytest.mark.asyncio
async def test_reject_refuses_a_request_already_answered():
    service, join_request, approver_id, _ = _approve_setup(
        approver_role=OrganizationRole.ORG_OWNER
    )
    join_request.status = PodJoinRequestStatus.WITHDRAWN

    with pytest.raises(PodConflictError):
        await service.reject_join_request(
            join_request.pod_id, join_request.id, approver_id
        )


@pytest.mark.asyncio
async def test_withdraw_takes_back_my_pending_request_quietly():
    pod_id, org_id, user_id = uuid4(), uuid4(), uuid4()
    pod_repo = AsyncMock()
    pod_repo.get.return_value = _pod_with_policy(
        pod_id, org_id, PodJoinPolicy.INVITE_ONLY
    )
    pending = PodJoinRequestEntity(
        pod_id=pod_id, organization_id=org_id, user_id=user_id
    )
    join_repo = _join_repo()
    join_repo.get_pending_by_pod_and_user.return_value = pending
    join_repo.update.side_effect = lambda entity: entity
    service = PodJoinRequestService(
        pod_join_request_repository=join_repo,
        pod_member_repository=AsyncMock(),
        pod_repository=pod_repo,
        organization_repository=AsyncMock(),
    )

    result = await service.withdraw_my_join_request(pod_id, user_id)

    assert result.status == PodJoinRequestStatus.WITHDRAWN
    assert _decided_events(result) == []
    join_repo.get_pending_by_pod_and_user.assert_awaited_once_with(
        pod_id, user_id, lock=True
    )


@pytest.mark.asyncio
async def test_withdraw_with_nothing_pending_is_not_found():
    pod_id, org_id = uuid4(), uuid4()
    pod_repo = AsyncMock()
    pod_repo.get.return_value = _pod_with_policy(
        pod_id, org_id, PodJoinPolicy.INVITE_ONLY
    )
    join_repo = _join_repo()
    join_repo.get_pending_by_pod_and_user.return_value = None
    service = PodJoinRequestService(
        pod_join_request_repository=join_repo,
        pod_member_repository=AsyncMock(),
        pod_repository=pod_repo,
        organization_repository=AsyncMock(),
    )

    with pytest.raises(PodJoinRequestNotFoundError):
        await service.withdraw_my_join_request(pod_id, uuid4())
    join_repo.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_decision_reads_the_request_locked():
    """Two decisions on one request must not both act: each reads it locked,
    so the second waits for the first and then finds it answered."""
    service, join_request, approver_id, _ = _approve_setup(
        approver_role=OrganizationRole.ORG_OWNER
    )
    join_repo = service.pod_join_request_repository

    await service.reject_join_request(join_request.pod_id, join_request.id, approver_id)

    join_repo.get.assert_awaited_once_with(join_request.id, lock=True)


def _outsider_setup(
    *, used: int, join_policy: PodJoinPolicy = PodJoinPolicy.INVITE_ONLY
):
    pod_id, org_id, user_id = uuid4(), uuid4(), uuid4()
    pod_repo = AsyncMock()
    pod_repo.get.return_value = PodEntity(
        id=pod_id,
        user_id=uuid4(),
        organization_id=org_id,
        name="Pod",
        config=PodConfig(join_policy=join_policy),
    )
    join_repo = _join_repo()
    join_repo.get_pending_by_pod_and_user.return_value = None
    join_repo.lock_and_count_outsider_pods.return_value = (used, False)
    join_repo.create.side_effect = lambda entity: entity
    org_repo = AsyncMock()
    org_repo.get_member.return_value = None
    service = PodJoinRequestService(
        pod_join_request_repository=join_repo,
        pod_member_repository=AsyncMock(),
        pod_repository=pod_repo,
        organization_repository=org_repo,
    )
    return service, join_repo, org_repo, pod_id, user_id


@pytest.mark.asyncio
async def test_a_stranger_past_three_a_day_cannot_ask_to_join_another_pod():
    """A pod id is printed on every public app's page, so it cannot be what keeps
    a stranger out; the count of reaches into other organizations does.
    """
    service, join_repo, _, pod_id, user_id = _outsider_setup(used=3)

    with pytest.raises(PodJoinRateLimitedError) as refused:
        await service.request_join(pod_id, user_id)

    assert refused.value.status_code == 429
    join_repo.create.assert_not_called()


@pytest.mark.asyncio
async def test_a_stranger_under_the_limit_can_still_ask():
    service, join_repo, _, pod_id, user_id = _outsider_setup(used=2)

    result, _ = await service.request_join(pod_id, user_id)

    assert result.status == PodJoinRequestStatus.PENDING
    join_repo.create.assert_called_once()


@pytest.mark.asyncio
async def test_the_limit_cannot_be_stepped_around_by_joining_a_public_pod():
    service, _, _, pod_id, user_id = _outsider_setup(
        used=3, join_policy=PodJoinPolicy.PUBLIC
    )

    with pytest.raises(PodJoinRateLimitedError):
        await service.join_pod(pod_id, user_id)


@pytest.mark.asyncio
async def test_an_organization_member_is_not_counted_against_the_limit():
    service, join_repo, org_repo, pod_id, user_id = _outsider_setup(used=500)
    org_repo.get_member.return_value = OrganizationMemberEntity(
        id=uuid4(),
        organization_id=(await service.pod_repository.get(pod_id)).organization_id,
        user_id=user_id,
        role=OrganizationRole.ORG_MEMBER,
    )
    service.pod_member_repository.get_by_pod_and_org_member.return_value = None

    result, _ = await service.request_join(pod_id, user_id)

    assert result.status == PodJoinRequestStatus.PENDING
    join_repo.lock_and_count_outsider_pods.assert_not_called()


@pytest.mark.asyncio
async def test_retrying_a_pending_request_at_the_limit_returns_it_rather_than_429():
    service, join_repo, _, pod_id, user_id = _outsider_setup(used=3)
    pending = PodJoinRequestEntity(
        pod_id=pod_id,
        organization_id=(await service.pod_repository.get(pod_id)).organization_id,
        user_id=user_id,
        status=PodJoinRequestStatus.PENDING,
    )
    join_repo.get_pending_by_pod_and_user.return_value = pending

    result, _ = await service.request_join(pod_id, user_id)

    assert result is pending
    join_repo.create.assert_not_called()


@pytest.mark.asyncio
async def test_asking_again_for_a_pod_already_counted_is_not_a_new_reach():
    """A refused pod asked again at the limit reaches nobody new."""
    service, join_repo, _, pod_id, user_id = _outsider_setup(used=3)
    join_repo.lock_and_count_outsider_pods.return_value = (3, True)

    result, _ = await service.request_join(pod_id, user_id)

    assert result.status == PodJoinRequestStatus.PENDING
