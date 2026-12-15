from __future__ import annotations
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.modules.agent.domain.value_objects import AgentRuntimeConfig
from app.modules.identity.domain.organization_entities import (
    OrganizationJoinPolicy,
    OrganizationMemberEntity,
    OrganizationRole,
)
from app.modules.identity.domain.user_entities import UserEntity
from app.modules.pod.domain.errors import (
    PodAccessDeniedError,
    PodNotFoundError,
    PodValidationError,
)
from app.modules.pod.domain.pod_entities import (
    PodConfig,
    PodCreationSource,
    PodEntity,
    PodJoinPolicy,
    PodMemberEntity,
    PodRole,
    PodUpdateEntity,
)
from app.modules.pod.services.pod_service import PodService


def _make_user(email: str = "test+u@example.com") -> UserEntity:
    return UserEntity(email=email)


def _make_org_member(
    *,
    user_id,
    organization_id,
    role: OrganizationRole,
) -> OrganizationMemberEntity:
    return OrganizationMemberEntity(
        user_id=user_id,
        organization_id=organization_id,
        role=role,
        user=_make_user(),
    )


def _make_pod(*, organization_id, user_id) -> PodEntity:
    return PodEntity(
        name="Test Pod",
        description="pod",
        organization_id=organization_id,
        user_id=user_id,
    )


@pytest.mark.asyncio
async def test_create_pod_success_adds_admin_and_domain_event(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
    pod_member_repository_mock: AsyncMock,
    organization_repository_mock: AsyncMock,
):
    creator_id = uuid4()
    organization_id = uuid4()
    org_member = _make_org_member(
        user_id=creator_id,
        organization_id=organization_id,
        role=OrganizationRole.ORG_OWNER,
    )
    pod = _make_pod(organization_id=organization_id, user_id=creator_id)

    organization_repository_mock.get_member.return_value = org_member
    pod_repository_mock.create.return_value = pod
    pod_member_repository_mock.create.return_value = PodMemberEntity(
        pod_id=pod.id,
        organization_member_id=org_member.id,
        role=PodRole.ADMIN,
    )

    created = await pod_service.create_pod(pod, creator_id)

    assert created == pod

    create_arg = pod_repository_mock.create.await_args.args[0]
    assert isinstance(create_arg, PodEntity)
    assert create_arg.has_pending_events() is True

    events = create_arg.collect_events()
    assert len(events) == 1
    assert events[0].event_type == "pod.created"
    # Asked for, unless a caller says it was provisioned for them.
    assert events[0].source == "person"

    pod_member_create_arg = pod_member_repository_mock.create.await_args.args[0]
    assert pod_member_create_arg.role == PodRole.ADMIN
    assert pod_member_create_arg.organization_member_id == org_member.id


@pytest.mark.asyncio
async def test_create_pod_gives_the_pod_assistant_its_mailbox(
    pod_repository_mock: AsyncMock,
    pod_member_repository_mock: AsyncMock,
    organization_repository_mock: AsyncMock,
    authorization_service_mock: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
):
    """A pod is writable-to from the moment it exists.

    The address used to be minted on the assistant's first outbound
    notification. Inbound routes on that address, so until something had been
    sent, mail to the obvious guess matched no surface and started nothing.
    """
    provision = AsyncMock(return_value="test-pod@mail.example.com")
    monkeypatch.setattr(
        "app.modules.agent_surfaces.contracts.email_surfaces."
        "provision_pod_assistant_email_surface",
        provision,
    )
    # The assistant's row is minted on the same path and is *not* best-effort,
    # so it has to be stubbed too or this exercises a real repository.
    monkeypatch.setattr(
        "app.modules.agent.contracts.provisioning.provision_pod_default_agent",
        AsyncMock(),
    )
    uow = object()
    service = PodService(
        pod_repository=pod_repository_mock,
        pod_member_repository=pod_member_repository_mock,
        organization_repository=organization_repository_mock,
        authorization_service=authorization_service_mock,
        uow=uow,
    )

    creator_id = uuid4()
    organization_id = uuid4()
    org_member = _make_org_member(
        user_id=creator_id,
        organization_id=organization_id,
        role=OrganizationRole.ORG_OWNER,
    )
    pod = _make_pod(organization_id=organization_id, user_id=creator_id)
    organization_repository_mock.get_member.return_value = org_member
    pod_repository_mock.create.return_value = pod
    pod_member_repository_mock.create.return_value = PodMemberEntity(
        pod_id=pod.id,
        organization_member_id=org_member.id,
        role=PodRole.ADMIN,
    )

    created = await service.create_pod(pod, creator_id)

    provision.assert_awaited_once_with(uow, pod_id=created.id, pod_name=created.name)


@pytest.mark.asyncio
async def test_create_pod_survives_a_mailbox_that_cannot_be_minted(
    pod_repository_mock: AsyncMock,
    pod_member_repository_mock: AsyncMock,
    organization_repository_mock: AsyncMock,
    authorization_service_mock: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
):
    """A deployment with no mail domain still gets a perfectly good pod."""
    monkeypatch.setattr(
        "app.modules.agent_surfaces.contracts.email_surfaces."
        "provision_pod_assistant_email_surface",
        AsyncMock(return_value=None),
    )
    # The assistant's row is minted on the same path and is *not* best-effort,
    # so it has to be stubbed too or this exercises a real repository.
    monkeypatch.setattr(
        "app.modules.agent.contracts.provisioning.provision_pod_default_agent",
        AsyncMock(),
    )
    service = PodService(
        pod_repository=pod_repository_mock,
        pod_member_repository=pod_member_repository_mock,
        organization_repository=organization_repository_mock,
        authorization_service=authorization_service_mock,
        uow=object(),
    )

    creator_id = uuid4()
    organization_id = uuid4()
    org_member = _make_org_member(
        user_id=creator_id,
        organization_id=organization_id,
        role=OrganizationRole.ORG_OWNER,
    )
    pod = _make_pod(organization_id=organization_id, user_id=creator_id)
    organization_repository_mock.get_member.return_value = org_member
    pod_repository_mock.create.return_value = pod
    pod_member_repository_mock.create.return_value = PodMemberEntity(
        pod_id=pod.id,
        organization_member_id=org_member.id,
        role=PodRole.ADMIN,
    )

    assert await service.create_pod(pod, creator_id) == pod


@pytest.mark.asyncio
async def test_create_pod_requires_org_membership(
    pod_service: PodService,
    organization_repository_mock: AsyncMock,
):
    creator_id = uuid4()
    pod = _make_pod(organization_id=uuid4(), user_id=creator_id)

    organization_repository_mock.get_member.return_value = None

    with pytest.raises(PodAccessDeniedError):
        await pod_service.create_pod(pod, creator_id)


@pytest.mark.asyncio
async def test_create_pod_trims_valid_name(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
    pod_member_repository_mock: AsyncMock,
    organization_repository_mock: AsyncMock,
):
    creator_id = uuid4()
    organization_id = uuid4()
    org_member = _make_org_member(
        user_id=creator_id,
        organization_id=organization_id,
        role=OrganizationRole.ORG_OWNER,
    )
    pod = _make_pod(organization_id=organization_id, user_id=creator_id)
    pod.name = "  Valid Pod_1  "

    organization_repository_mock.get_member.return_value = org_member
    pod_repository_mock.create.side_effect = lambda entity: entity
    pod_member_repository_mock.create.return_value = PodMemberEntity(
        pod_id=pod.id,
        organization_member_id=org_member.id,
        role=PodRole.ADMIN,
    )

    created = await pod_service.create_pod(pod, creator_id)

    assert created.name == "Valid Pod_1"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "invalid_name",
    [
        "Founder'd Pod",
        "Billing/Finance",
        "Ops!",
        "   ",
        "-Starts With Hyphen",
        "Ends With Hyphen-",
    ],
)
async def test_create_pod_rejects_invalid_name(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
    organization_repository_mock: AsyncMock,
    invalid_name: str,
):
    creator_id = uuid4()
    organization_id = uuid4()
    pod = _make_pod(organization_id=organization_id, user_id=creator_id)
    pod.name = invalid_name

    organization_repository_mock.get_member.return_value = _make_org_member(
        user_id=creator_id,
        organization_id=organization_id,
        role=OrganizationRole.ORG_OWNER,
    )

    with pytest.raises(PodValidationError):
        await pod_service.create_pod(pod, creator_id)

    pod_repository_mock.create.assert_not_called()


@pytest.mark.asyncio
async def test_get_pod_returns_none_when_not_found(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
):
    pod_repository_mock.get.return_value = None

    result = await pod_service.get_pod(uuid4(), uuid4())
    assert result is None


@pytest.mark.asyncio
async def test_get_pod_requires_access(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
    organization_repository_mock: AsyncMock,
):
    requester_id = uuid4()
    pod = _make_pod(organization_id=uuid4(), user_id=uuid4())
    pod_repository_mock.get.return_value = pod
    organization_repository_mock.get_member.return_value = None

    with pytest.raises(PodAccessDeniedError):
        await pod_service.get_pod(pod.id, requester_id)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "org_role", [OrganizationRole.ORG_OWNER, OrganizationRole.ORG_EDITOR]
)
async def test_get_pod_org_owner_or_editor_has_access(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
    organization_repository_mock: AsyncMock,
    org_role: OrganizationRole,
):
    requester_id = uuid4()
    pod = _make_pod(organization_id=uuid4(), user_id=uuid4())

    pod_repository_mock.get.return_value = pod
    organization_repository_mock.get_member.return_value = _make_org_member(
        user_id=requester_id,
        organization_id=pod.organization_id,
        role=org_role,
    )

    result = await pod_service.get_pod(pod.id, requester_id)

    assert result == pod


@pytest.mark.asyncio
async def test_get_pod_non_owner_requires_pod_access(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
    pod_member_repository_mock: AsyncMock,
    organization_repository_mock: AsyncMock,
):
    requester_id = uuid4()
    pod = _make_pod(organization_id=uuid4(), user_id=uuid4())
    org_member = _make_org_member(
        user_id=requester_id,
        organization_id=pod.organization_id,
        role=OrganizationRole.ORG_MEMBER,
    )

    pod_repository_mock.get.return_value = pod
    organization_repository_mock.get_member.return_value = org_member
    pod_member_repository_mock.check_user_has_pod_access.return_value = False

    with pytest.raises(PodAccessDeniedError):
        await pod_service.get_pod(pod.id, requester_id)


@pytest.mark.asyncio
async def test_update_pod_not_found_raises(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
):
    pod_repository_mock.get.return_value = None

    with pytest.raises(PodNotFoundError):
        await pod_service.update_pod(uuid4(), PodUpdateEntity(name="x"), uuid4())


@pytest.mark.asyncio
async def test_update_pod_requires_admin_for_non_org_editor(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
    authorization_service_mock: AsyncMock,
):
    requester_id = uuid4()
    pod = _make_pod(organization_id=uuid4(), user_id=uuid4())

    pod_repository_mock.get.return_value = pod
    authorization_service_mock.require_user_action.side_effect = PodAccessDeniedError()

    with pytest.raises(PodAccessDeniedError):
        await pod_service.update_pod(
            pod.id,
            PodUpdateEntity(name="updated"),
            requester_id,
        )


@pytest.mark.asyncio
async def test_update_pod_merges_config_field_wise(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
):
    pod = PodEntity(
        name="Test Pod",
        organization_id=uuid4(),
        user_id=uuid4(),
        config=PodConfig(
            default_profile_id="profile-1",
            join_policy=PodJoinPolicy.INVITE_ONLY,
        ),
    )
    pod_repository_mock.get.return_value = pod
    pod_repository_mock.update.side_effect = lambda entity: entity

    ctx = AsyncMock()  # ctx.require is an awaitable no-op

    # Update only join_policy — default_profile_id must be preserved. ORG_MEMBERS
    # rather than PUBLIC: opening a pod to every Lemma account is bounded by the
    # organization's own policy, which is a different rule than this merge.
    result = await pod_service.update_pod(
        pod.id,
        PodUpdateEntity(config=PodConfig(join_policy=PodJoinPolicy.ORG_MEMBERS)),
        uuid4(),
        ctx=ctx,
    )

    assert result.config.join_policy == PodJoinPolicy.ORG_MEMBERS
    assert result.config.default_profile_id == "profile-1"


@pytest.mark.asyncio
async def test_changing_the_join_policy_needs_member_management(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
):
    """`pod.update` is not enough: deciding who may join is membership
    management, and `PUT /pods/{id}` merges the config field-wise."""
    pod = PodEntity(
        name="Test Pod",
        organization_id=uuid4(),
        user_id=uuid4(),
        config=PodConfig(join_policy=PodJoinPolicy.INVITE_ONLY),
    )
    pod_repository_mock.get.return_value = pod
    pod_repository_mock.update.side_effect = lambda entity: entity

    required: list[str] = []

    async def _require(permission_id: str, resource=None) -> None:
        required.append(permission_id)

    ctx = AsyncMock()
    ctx.require.side_effect = _require

    await pod_service.update_pod(
        pod.id,
        PodUpdateEntity(config=PodConfig(join_policy=PodJoinPolicy.ORG_MEMBERS)),
        uuid4(),
        ctx=ctx,
    )
    assert required == ["pod.update", "pod.member.manage"]

    # An unchanged policy asks for nothing extra — renaming a pod is not
    # membership management just because the config blob travelled with it.
    required.clear()
    await pod_service.update_pod(
        pod.id,
        PodUpdateEntity(config=PodConfig(join_policy=PodJoinPolicy.INVITE_ONLY)),
        uuid4(),
        ctx=ctx,
    )
    assert required == ["pod.update"]


@pytest.mark.asyncio
async def test_a_pod_cannot_open_wider_than_its_organization(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
    organization_repository_mock: AsyncMock,
):
    """PUBLIC mints an org membership for anyone who joins, so it is bounded by
    the organization's own join policy (PS-POD-010)."""
    pod = PodEntity(
        name="Test Pod",
        organization_id=uuid4(),
        user_id=uuid4(),
        config=PodConfig(join_policy=PodJoinPolicy.INVITE_ONLY),
    )
    pod_repository_mock.get.return_value = pod
    pod_repository_mock.update.side_effect = lambda entity: entity
    ctx = AsyncMock()

    organization_repository_mock.get.return_value = SimpleNamespace(
        join_policy=OrganizationJoinPolicy.INVITE_ONLY
    )
    with pytest.raises(PodAccessDeniedError):
        await pod_service.update_pod(
            pod.id,
            PodUpdateEntity(config=PodConfig(join_policy=PodJoinPolicy.PUBLIC)),
            uuid4(),
            ctx=ctx,
        )

    organization_repository_mock.get.return_value = SimpleNamespace(
        join_policy=OrganizationJoinPolicy.PUBLIC
    )
    result = await pod_service.update_pod(
        pod.id,
        PodUpdateEntity(config=PodConfig(join_policy=PodJoinPolicy.PUBLIC)),
        uuid4(),
        ctx=ctx,
    )
    assert result.config.join_policy == PodJoinPolicy.PUBLIC


@pytest.mark.asyncio
async def test_update_pod_mirrors_default_runtime_profile_id(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
):
    pod = PodEntity(
        name="Test Pod",
        organization_id=uuid4(),
        user_id=uuid4(),
        config=PodConfig(default_profile_id="old-profile"),
    )
    pod_repository_mock.get.return_value = pod
    pod_repository_mock.update.side_effect = lambda entity: entity

    ctx = AsyncMock()

    # Set a full runtime (profile + model). The legacy default_profile_id must
    # be kept in sync so code still reading the old key resolves correctly.
    result = await pod_service.update_pod(
        pod.id,
        PodUpdateEntity(
            config=PodConfig(
                default_runtime=AgentRuntimeConfig(
                    profile_id="new-profile", model_name="claude-sonnet"
                )
            )
        ),
        uuid4(),
        ctx=ctx,
    )

    assert result.config.default_profile_id == "new-profile"  # mirrored
    runtime = result.config.resolved_default_runtime()
    assert runtime is not None
    assert runtime.profile_id == "new-profile"
    assert runtime.model_name == "claude-sonnet"


async def _clear_default_through_the_api(
    pod_service: PodService, pod: PodEntity, body: dict[str, object]
) -> PodEntity:
    """What ``PUT /pods/{id}`` does with a JSON body, request schema and all."""
    from app.modules.pod.api.schemas.pod_schemas import PodUpdateRequest

    request = PodUpdateRequest.model_validate(body)
    entity = PodUpdateEntity(**request.model_dump(exclude_unset=True))
    return await pod_service.update_pod(pod.id, entity, uuid4(), ctx=AsyncMock())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        # What the app's "Organization default" sends.
        {"config": {"default_runtime": None, "default_profile_id": None}},
        # The runtime alone: its legacy mirror must not keep the pin alive.
        {"config": {"default_runtime": None}},
    ],
)
async def test_a_null_default_runtime_hands_the_pod_back_to_the_organization(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
    body: dict[str, object],
):
    """Picking the organization default again must unpin the pod.

    Both nulls used to vanish on the way in -- the config serializer drops
    empty runtimes -- so the merge saw no change and answered 200 with the
    old model still pinned.
    """
    pod = PodEntity(
        name="Test Pod",
        organization_id=uuid4(),
        user_id=uuid4(),
        config=PodConfig(
            default_runtime=AgentRuntimeConfig(
                profile_id="system:lemma", model_name="minimax-m3.1-flash"
            ),
            default_profile_id="system:lemma",
            join_policy=PodJoinPolicy.ORG_MEMBERS,
        ),
    )
    pod_repository_mock.get.return_value = pod
    pod_repository_mock.update.side_effect = lambda entity: entity

    result = await _clear_default_through_the_api(pod_service, pod, body)

    assert result.config.resolved_default_runtime() is None
    # The rest of the config is untouched, and the stored blob carries no
    # leftover nulls for the two keys.
    assert result.config.join_policy == PodJoinPolicy.ORG_MEMBERS
    stored = result.config.model_dump()
    assert "default_runtime" not in stored
    assert "default_profile_id" not in stored


@pytest.mark.asyncio
async def test_a_config_without_the_runtime_keys_keeps_the_pin(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
):
    """Leaving the keys out is not clearing them: only an explicit null is."""
    pod = PodEntity(
        name="Test Pod",
        organization_id=uuid4(),
        user_id=uuid4(),
        config=PodConfig(
            default_runtime=AgentRuntimeConfig(
                profile_id="system:lemma", model_name="kimi-k3.1-pro"
            ),
            default_profile_id="system:lemma",
        ),
    )
    pod_repository_mock.get.return_value = pod
    pod_repository_mock.update.side_effect = lambda entity: entity

    result = await _clear_default_through_the_api(
        pod_service, pod, {"config": {"home_app": "board"}}
    )

    runtime = result.config.resolved_default_runtime()
    assert runtime is not None
    assert runtime.model_name == "kimi-k3.1-pro"


@pytest.mark.asyncio
async def test_update_pod_rejects_invalid_name(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
):
    pod = _make_pod(organization_id=uuid4(), user_id=uuid4())
    pod_repository_mock.get.return_value = pod
    ctx = AsyncMock()

    with pytest.raises(PodValidationError):
        await pod_service.update_pod(
            pod.id,
            PodUpdateEntity(name="Team's Pod"),
            uuid4(),
            ctx=ctx,
        )

    pod_repository_mock.update.assert_not_called()


@pytest.mark.asyncio
async def test_delete_pod_marks_deleted_and_updates(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
    organization_repository_mock: AsyncMock,
):
    requester_id = uuid4()
    pod = _make_pod(organization_id=uuid4(), user_id=uuid4())

    pod_repository_mock.get_even_if_deleted.return_value = pod
    organization_repository_mock.get_member.return_value = _make_org_member(
        user_id=requester_id,
        organization_id=pod.organization_id,
        role=OrganizationRole.ORG_OWNER,
    )
    pod_repository_mock.update.return_value = pod

    result = await pod_service.delete_pod(pod.id, requester_id)

    assert result is True
    update_arg = pod_repository_mock.update.await_args.args[0]
    assert update_arg.is_deleted is True
    assert update_arg.name.startswith("deleted-")

    events = update_arg.collect_events()
    assert len(events) == 1
    assert events[0].event_type == "pod.deleted"
    assert events[0].pod_id == pod.id
    assert events[0].organization_id == pod.organization_id


@pytest.mark.asyncio
async def test_deleting_an_already_deleted_pod_reports_success(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
    organization_repository_mock: AsyncMock,
):
    """PS-POD-050: a retried deletion succeeds instead of failing.

    A client that never saw the first answer sends the request again. The pod
    row is still there, flagged deleted, so the second call must report the
    same success -- and must not write, re-emit `pod.deleted`, or rename a pod
    that already carries a generated deleted- name.
    """
    requester_id = uuid4()
    pod = _make_pod(organization_id=uuid4(), user_id=uuid4())
    pod.is_deleted = True

    pod_repository_mock.get_even_if_deleted.return_value = pod
    organization_repository_mock.get_member.return_value = _make_org_member(
        user_id=requester_id,
        organization_id=pod.organization_id,
        role=OrganizationRole.ORG_OWNER,
    )

    result = await pod_service.delete_pod(pod.id, requester_id)

    assert result is True
    pod_repository_mock.update.assert_not_called()
    assert pod.collect_events() == []


@pytest.mark.asyncio
async def test_list_pods_by_org_requires_membership(
    pod_service: PodService,
    organization_repository_mock: AsyncMock,
):
    organization_repository_mock.get_member.return_value = None

    with pytest.raises(PodAccessDeniedError):
        await pod_service.list_pods_by_organization(uuid4(), uuid4())


@pytest.mark.asyncio
async def test_list_pods_by_org_returns_only_member_pods(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
    organization_repository_mock: AsyncMock,
):
    requester_id = uuid4()
    org_id = uuid4()
    org_member = _make_org_member(
        user_id=requester_id,
        organization_id=org_id,
        role=OrganizationRole.ORG_MEMBER,
    )
    organization_repository_mock.get_member.return_value = org_member
    pod_repository_mock.list_by_org_member.return_value = ([], None)

    await pod_service.list_pods_by_organization(org_id, requester_id, 10, None)

    pod_repository_mock.list_by_org_member.assert_awaited_once_with(
        org_id,
        org_member.id,
        10,
        None,
    )


@pytest.mark.asyncio
async def test_list_pods_by_org_owner_sees_all_pods(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
    organization_repository_mock: AsyncMock,
):
    requester_id = uuid4()
    org_id = uuid4()
    org_member = _make_org_member(
        user_id=requester_id,
        organization_id=org_id,
        role=OrganizationRole.ORG_OWNER,
    )
    organization_repository_mock.get_member.return_value = org_member
    pod_repository_mock.list_by_org.return_value = ([], None)

    await pod_service.list_pods_by_organization(org_id, requester_id, 20, "cursor-1")

    pod_repository_mock.list_by_org.assert_awaited_once_with(org_id, 20, "cursor-1")
    pod_repository_mock.list_by_org_member.assert_not_called()


@pytest.mark.asyncio
async def test_list_pods_by_org_editor_sees_only_member_pods(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
    organization_repository_mock: AsyncMock,
):
    requester_id = uuid4()
    org_id = uuid4()
    org_member = _make_org_member(
        user_id=requester_id,
        organization_id=org_id,
        role=OrganizationRole.ORG_EDITOR,
    )
    organization_repository_mock.get_member.return_value = org_member
    pod_repository_mock.list_by_org_member.return_value = ([], None)

    await pod_service.list_pods_by_organization(org_id, requester_id, 15, None)

    pod_repository_mock.list_by_org_member.assert_awaited_once_with(
        org_id,
        org_member.id,
        15,
        None,
    )
    pod_repository_mock.list_by_org.assert_not_called()


@pytest.mark.asyncio
async def test_delete_pod_frees_its_inbound_addresses_in_the_same_request(
    pod_repository_mock: AsyncMock,
    pod_member_repository_mock: AsyncMock,
    organization_repository_mock: AsyncMock,
    authorization_service_mock: AsyncMock,
    monkeypatch: pytest.MonkeyPatch,
):
    """The pod's name is freed here, so its addresses have to be too.

    ``_build_deleted_pod_name`` renames the pod immediately, which releases the
    org-unique name — while surface teardown waited on the pod-deleted event in
    the worker. Recreating a pod under that name in between asked for an
    address the deleted pod still held: either the new pod took a suffixed form
    and the readable one was orphaned on a row nobody can reach, or, once the
    worker caught up, it inherited an address the deleted pod's correspondents
    are still writing to. Which one you got came down to queue lag.
    """
    release = AsyncMock(return_value=1)
    monkeypatch.setattr(
        "app.modules.agent_surfaces.contracts.email_surfaces."
        "release_pod_scarce_identities",
        release,
    )
    uow = SimpleNamespace(after_commit=lambda _hook: None)
    service = PodService(
        pod_repository=pod_repository_mock,
        pod_member_repository=pod_member_repository_mock,
        organization_repository=organization_repository_mock,
        authorization_service=authorization_service_mock,
        uow=uow,
    )

    requester_id = uuid4()
    organization_id = uuid4()
    org_member = _make_org_member(
        user_id=requester_id,
        organization_id=organization_id,
        role=OrganizationRole.ORG_OWNER,
    )
    pod = _make_pod(organization_id=organization_id, user_id=requester_id)
    organization_repository_mock.get_member.return_value = org_member
    # `delete_pod` reads through the soft delete, so this is the accessor it
    # actually uses; `get` would leave `is_deleted` a truthy mock and the
    # already-deleted short circuit would return before any teardown ran.
    pod_repository_mock.get_even_if_deleted.return_value = pod

    assert await service.delete_pod(pod.id, requester_id) is True

    release.assert_awaited_once_with(uow, pod_id=pod.id)


@pytest.mark.asyncio
async def test_a_provisioned_pod_says_so_on_its_created_event(
    pod_service: PodService,
    pod_repository_mock: AsyncMock,
    pod_member_repository_mock: AsyncMock,
    organization_repository_mock: AsyncMock,
):
    """Every person who joins an organization gets a workspace whether or not
    they asked. Counted as a choice, it would make pods built track sign-ups."""
    creator_id = uuid4()
    organization_id = uuid4()
    org_member = _make_org_member(
        user_id=creator_id,
        organization_id=organization_id,
        role=OrganizationRole.ORG_OWNER,
    )
    pod = _make_pod(organization_id=organization_id, user_id=creator_id)
    organization_repository_mock.get_member.return_value = org_member
    pod_repository_mock.create.return_value = pod
    pod_member_repository_mock.create.return_value = PodMemberEntity(
        pod_id=pod.id,
        organization_member_id=org_member.id,
        role=PodRole.ADMIN,
    )

    await pod_service.create_pod(pod, creator_id, source=PodCreationSource.PROVISIONED)

    (event,) = pod_repository_mock.create.await_args.args[0].collect_events()
    assert event.source == "provisioned"


def test_a_deleted_pod_says_when_it_was_made():
    pod = _make_pod(organization_id=uuid4(), user_id=uuid4())
    pod.mark_deleted()
    (event,) = pod.collect_events()
    assert event.pod_created_at == pod.created_at
