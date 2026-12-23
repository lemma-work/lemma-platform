import pytest
from unittest.mock import AsyncMock
from types import SimpleNamespace
from uuid import uuid4

from app.modules.schedule.domain.interfaces import ProvisionedTrigger
from app.modules.schedule.domain.schedule import (
    ScheduleCreateEntity,
    ScheduleEntity,
    ScheduleType,
    ScheduleUpdateEntity,
)
from app.modules.schedule.api.schemas.schedule_schemas import CreateScheduleRequest
from app.modules.schedule.domain.errors import (
    ScheduleInfrastructureError,
    ScheduleValidationError,
)
from app.modules.schedule.domain.interfaces import ScheduleTarget
from app.modules.schedule.services.schedule_service import ScheduleService


class _Connectors:
    """The connector check, as a recording stand-in: who asked, for what."""

    def __init__(self, refuse: Exception | None = None) -> None:
        self.asked: list[tuple[object, object, str]] = []
        self.refuse = refuse

    async def __call__(self, _uow, ctx, *, pod_id, slug, pod_account_id=None):
        self.asked.append((ctx, pod_id, slug))
        if self.refuse is not None:
            raise self.refuse


def _listening_service(**kwargs):
    """A service creating a schedule in a pod, through a pod connector."""
    schedule_repo = kwargs.pop("schedule_repository", AsyncMock())
    schedule_repo.get_by_name.return_value = None
    return ScheduleService(
        uow=kwargs.pop("uow", AsyncMock()),
        schedule_repository=schedule_repo,
        external_schedule_writer=kwargs.pop("external_schedule_writer", AsyncMock()),
        connector_access=kwargs.pop("connector_access", _Connectors()),
        **kwargs,
    )


_CTX = SimpleNamespace(user_id=uuid4())


@pytest.mark.asyncio
@pytest.mark.parametrize("was_active, should_reset", [(False, True), (True, False)])
async def test_only_explicit_reactivation_resets_failure_streak(
    was_active,
    should_reset,
):
    schedule_repo = AsyncMock()
    service = ScheduleService(
        uow=AsyncMock(),
        schedule_repository=schedule_repo,
        external_schedule_writer=AsyncMock(),
    )
    schedule = ScheduleEntity(
        id=uuid4(),
        user_id=uuid4(),
        schedule_type=ScheduleType.DATASTORE,
        config={"table_name": "records", "operations": ["INSERT"]},
        is_active=was_active,
        consecutive_failures=3,
    )
    schedule_repo.get.return_value = schedule
    schedule_repo.get_for_update.return_value = schedule
    schedule_repo.update.return_value = schedule.model_copy(update={"is_active": True})
    service._resolve_update_target = AsyncMock(  # type: ignore[method-assign]
        return_value={"is_active": True}
    )
    service._require_table_watch = AsyncMock()  # type: ignore[method-assign]

    await service.update_schedule(
        schedule.id,
        ScheduleUpdateEntity(is_active=True),
    )

    if should_reset:
        schedule_repo.reset_consecutive_failures.assert_awaited_once_with(schedule.id)
    else:
        schedule_repo.reset_consecutive_failures.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_external_schedule_success():
    uow = AsyncMock()
    schedule_repo = AsyncMock()
    external_writer = AsyncMock()

    service = _listening_service(
        uow=uow,
        schedule_repository=schedule_repo,
        external_schedule_writer=external_writer,
    )

    schedule_create = ScheduleCreateEntity(
        name="nightly",
        user_id=uuid4(),
        pod_id=uuid4(),
        schedule_type=ScheduleType.WEBHOOK,
        connector_trigger_id="gmail_new_email",
        pod_connector_slug="gmail",
        config={"some": "config"},
        visibility="PERSONAL",
    )

    order: list[str] = []

    async def provision(schedule):
        order.append("provision")
        return ProvisionedTrigger(provider_trigger_id="provider_123")

    async def write(schedule):
        order.append("write")
        return schedule

    external_writer.create_provider_trigger.side_effect = provision
    schedule_repo.create.side_effect = write

    result = await service.create_schedule(schedule_create, ctx=_CTX)

    assert result.schedule_type == ScheduleType.WEBHOOK
    assert result.config["provider_trigger_id"] == "provider_123"
    assert order == ["provision", "write"], (
        "subscribed before the row is written, so the row is written once, routed"
    )
    schedule_repo.update.assert_not_called()


@pytest.mark.asyncio
async def test_a_row_that_fails_to_write_drops_the_subscription_just_made():
    uow = AsyncMock()
    schedule_repo = AsyncMock()
    external_writer = AsyncMock()
    service = _listening_service(
        uow=uow,
        schedule_repository=schedule_repo,
        external_schedule_writer=external_writer,
    )
    external_writer.create_provider_trigger.return_value = ProvisionedTrigger(
        provider_trigger_id="provider_123"
    )
    schedule_repo.create.side_effect = RuntimeError("database went away")

    with pytest.raises(RuntimeError):
        await service.create_schedule(
            ScheduleCreateEntity(
                name="nightly",
                user_id=uuid4(),
                pod_id=uuid4(),
                schedule_type=ScheduleType.WEBHOOK,
                connector_trigger_id="gmail_new_email",
                pod_connector_slug="gmail",
                config={"some": "config"},
                visibility="PERSONAL",
            ),
            ctx=_CTX,
        )

    [call] = external_writer.delete_provider_trigger.await_args_list
    assert call.args[0].config["provider_trigger_id"] == "provider_123"


@pytest.mark.asyncio
async def test_delete_external_schedule():
    uow = AsyncMock()
    schedule_repo = AsyncMock()
    external_writer = AsyncMock()

    service = ScheduleService(
        uow=uow,
        schedule_repository=schedule_repo,
        external_schedule_writer=external_writer,
    )

    schedule_id = uuid4()
    existing_schedule = ScheduleEntity(
        id=schedule_id,
        user_id=uuid4(),
        schedule_type=ScheduleType.WEBHOOK,
        connector_trigger_id="gmail_new_email",
        pod_connector_slug="gmail",
        config={"provider_trigger_id": "provider_123"},
    )
    schedule_repo.get.return_value = existing_schedule
    schedule_repo.delete.return_value = True

    await service.delete_schedule(schedule_id)

    external_writer.delete_provider_trigger.assert_called_once_with(existing_schedule)
    schedule_repo.delete.assert_called_once_with(schedule_id)


@pytest.mark.asyncio
async def test_create_schedule_no_provider_schedule_created():
    uow = AsyncMock()
    schedule_repo = AsyncMock()
    external_writer = AsyncMock()

    service = _listening_service(
        uow=uow,
        schedule_repository=schedule_repo,
        external_schedule_writer=external_writer,
    )

    schedule_create = ScheduleCreateEntity(
        name="nightly",
        user_id=uuid4(),
        pod_id=uuid4(),
        schedule_type=ScheduleType.WEBHOOK,
        connector_trigger_id="generic_webhook",
        pod_connector_slug="generic",
        config={"some": "config"},
        visibility="PERSONAL",
    )

    created_schedule = ScheduleEntity(id=uuid4(), **schedule_create.model_dump())
    schedule_repo.create.return_value = created_schedule
    # "nothing needed provisioning", which is now said rather than implied.
    external_writer.create_provider_trigger.return_value = ProvisionedTrigger()

    result = await service.create_schedule(schedule_create, ctx=_CTX)

    assert result.id == created_schedule.id
    schedule_repo.update.assert_not_called()


@pytest.mark.asyncio
async def test_delete_external_schedule_failure_preserves_local_schedule():
    uow = AsyncMock()
    schedule_repo = AsyncMock()
    external_writer = AsyncMock()

    service = ScheduleService(
        uow=uow,
        schedule_repository=schedule_repo,
        external_schedule_writer=external_writer,
    )

    schedule_id = uuid4()
    existing_schedule = ScheduleEntity(
        id=schedule_id,
        user_id=uuid4(),
        schedule_type=ScheduleType.WEBHOOK,
        connector_trigger_id="gmail_new_email",
        pod_connector_slug="gmail",
        config={"provider_trigger_id": "provider_123"},
    )
    schedule_repo.get.return_value = existing_schedule
    external_writer.delete_provider_trigger.side_effect = ScheduleInfrastructureError(
        "provider cleanup failed"
    )

    with pytest.raises(ScheduleInfrastructureError):
        await service.delete_schedule(schedule_id)

    schedule_repo.delete.assert_not_called()


@pytest.mark.asyncio
async def test_workflow_webhook_schedule_derives_trigger_from_workflow_start():
    service = ScheduleService(
        uow=AsyncMock(),
        schedule_repository=AsyncMock(),
        external_schedule_writer=AsyncMock(),
    )
    workflow_id = uuid4()
    workflow = ScheduleTarget(
        id=workflow_id,
        pod_id=uuid4(),
        name="gmail_email_ingest",
        event_trigger_id="gmail:gmail_new_gmail_message",
        event_trigger_config={"labelIds": "INBOX"},
    )
    service._get_workflow_by_name = AsyncMock(  # type: ignore[method-assign]
        return_value=workflow
    )

    schedule_create = ScheduleCreateEntity(
        name="nightly",
        user_id=uuid4(),
        pod_id=uuid4(),
        schedule_type=ScheduleType.WEBHOOK,
        workflow_name="gmail_email_ingest",
        pod_connector_slug="gmail",
        config={"source": "composio"},
        filter_instruction="Only important mail",
        filter_output_schema={"type": "object"},
    )

    resolved = await service._resolve_create_target(schedule_create)

    assert resolved.workflow_id == workflow_id
    assert resolved.agent_id is None
    assert resolved.connector_trigger_id == "gmail:gmail_new_gmail_message"
    assert resolved.config == {"source": "composio", "labelIds": "INBOX"}
    assert resolved.filter_instruction == "Only important mail"
    assert resolved.filter_output_schema == {"type": "object"}


@pytest.mark.asyncio
async def test_workflow_webhook_schedule_rejects_trigger_mismatch():
    service = ScheduleService(
        uow=AsyncMock(),
        schedule_repository=AsyncMock(),
        external_schedule_writer=AsyncMock(),
    )
    workflow = ScheduleTarget(
        id=uuid4(),
        pod_id=uuid4(),
        name="gmail_email_ingest",
        event_trigger_id="gmail:gmail_new_gmail_message",
        event_trigger_config={},
    )
    service._get_workflow_by_name = AsyncMock(  # type: ignore[method-assign]
        return_value=workflow
    )

    schedule_create = ScheduleCreateEntity(
        name="nightly",
        user_id=uuid4(),
        pod_id=uuid4(),
        schedule_type=ScheduleType.WEBHOOK,
        workflow_name="gmail_email_ingest",
        connector_trigger_id="gmail:wrong_trigger",
        pod_connector_slug="gmail",
        config={"source": "composio"},
    )

    with pytest.raises(ScheduleValidationError):
        await service._resolve_create_target(schedule_create)


def test_create_schedule_request_rejects_workflow_connector_trigger_id():
    with pytest.raises(ValueError):
        CreateScheduleRequest(
            name="nightly",
            schedule_type=ScheduleType.WEBHOOK,
            workflow_name="gmail_email_ingest",
            connector_trigger_id="gmail:gmail_new_gmail_message",
            config={"source": "composio"},
        )


@pytest.mark.asyncio
async def test_delete_all_for_pod_tears_down_every_schedule():
    schedule_repo = AsyncMock()
    service = ScheduleService(
        uow=AsyncMock(),
        schedule_repository=schedule_repo,
        external_schedule_writer=AsyncMock(),
    )

    pod_id = uuid4()
    s1 = SimpleNamespace(id=uuid4())
    s2 = SimpleNamespace(id=uuid4())
    schedule_repo.list_all_by_pod.return_value = [s1, s2]
    service.delete_schedule = AsyncMock(return_value=True)  # type: ignore[method-assign]

    deleted = await service.delete_all_for_pod(pod_id)

    assert deleted == 2
    schedule_repo.list_all_by_pod.assert_awaited_once_with(pod_id)
    assert service.delete_schedule.await_count == 2


@pytest.mark.asyncio
async def test_delete_all_for_pod_force_deletes_on_teardown_failure():
    schedule_repo = AsyncMock()
    service = ScheduleService(
        uow=AsyncMock(),
        schedule_repository=schedule_repo,
        external_schedule_writer=AsyncMock(),
    )

    pod_id = uuid4()
    failing = SimpleNamespace(id=uuid4())
    ok = SimpleNamespace(id=uuid4())
    schedule_repo.list_all_by_pod.return_value = [failing, ok]
    # First schedule's full teardown blows up; second succeeds normally.
    service.delete_schedule = AsyncMock(  # type: ignore[method-assign]
        side_effect=[ScheduleInfrastructureError("composio down"), True]
    )
    schedule_repo.delete.return_value = True

    deleted = await service.delete_all_for_pod(pod_id)

    # 1 from the fallback row delete + 1 from the normal delete.
    assert deleted == 2
    schedule_repo.delete.assert_awaited_once_with(failing.id)


@pytest.mark.asyncio
async def test_a_connector_schedule_is_resolved_as_its_creator_before_it_subscribes():
    """The creator must be able to use the pod connector themselves -- their
    own account for a per-member one, the shared one if it was shared with
    them -- or nothing is subscribed on anyone's account."""
    connectors = _Connectors()
    external_writer = AsyncMock()
    external_writer.create_provider_trigger.return_value = ProvisionedTrigger()
    service = _listening_service(
        external_schedule_writer=external_writer, connector_access=connectors
    )
    pod_id = uuid4()

    await service.create_schedule(
        ScheduleCreateEntity(
            name="nightly",
            user_id=_CTX.user_id,
            pod_id=pod_id,
            schedule_type=ScheduleType.WEBHOOK,
            connector_trigger_id="gmail_new_email",
            pod_connector_slug="support-inbox",
            visibility="PERSONAL",
        ),
        ctx=_CTX,
    )

    assert connectors.asked == [(_CTX, pod_id, "support-inbox")]


@pytest.mark.asyncio
async def test_a_creator_who_may_not_use_the_connector_subscribes_nothing():
    refusal = ScheduleValidationError("CONNECTOR_NEEDS_ACCOUNT stand-in")
    external_writer = AsyncMock()
    service = _listening_service(
        external_schedule_writer=external_writer,
        connector_access=_Connectors(refuse=refusal),
    )

    with pytest.raises(ScheduleValidationError):
        await service.create_schedule(
            ScheduleCreateEntity(
                name="nightly",
                user_id=_CTX.user_id,
                pod_id=uuid4(),
                schedule_type=ScheduleType.WEBHOOK,
                connector_trigger_id="gmail_new_email",
                pod_connector_slug="support-inbox",
                visibility="PERSONAL",
            ),
            ctx=_CTX,
        )

    external_writer.create_provider_trigger.assert_not_called()


@pytest.mark.asyncio
async def test_only_a_webhook_schedule_listens_through_a_connector():
    service = _listening_service()

    with pytest.raises(ScheduleValidationError):
        await service.create_schedule(
            ScheduleCreateEntity(
                name="nightly",
                user_id=_CTX.user_id,
                pod_id=uuid4(),
                schedule_type=ScheduleType.TIME,
                config={"cron": "0 9 * * *"},
                pod_connector_slug="gmail",
                visibility="PERSONAL",
            ),
            ctx=_CTX,
        )
