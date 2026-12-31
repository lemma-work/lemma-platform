from __future__ import annotations

from uuid import uuid4

import pytest

from app.modules.connectors.contracts.pod_connectors import (
    ConnectorNeedsAccountError,
    PodConnectorAccount,
    PodConnectorMode,
)
from app.modules.connectors.contracts.triggers import TriggerBinding
from app.modules.connectors.domain.account import AccountEntity
from app.modules.schedule.domain.errors import ScheduleValidationError
from app.modules.schedule.domain.schedule import ScheduleEntity, ScheduleType
from app.modules.schedule.infrastructure.adapters.external_schedule_writer import (
    ExternalScheduleWriterAdapter,
)


def _schedule(**overrides) -> ScheduleEntity:
    fields = {
        "name": f"schedule-{uuid4().hex[:8]}",
        "user_id": uuid4(),
        "schedule_type": ScheduleType.WEBHOOK,
        "pod_id": uuid4(),
        "connector_trigger_id": "gmail_new_email",
        "pod_connector_slug": "support-inbox",
        "config": {"labelIds": ["INBOX"]},
    }
    fields.update(overrides)
    return ScheduleEntity(**fields)


def _resolved(schedule: ScheduleEntity, *, owner=None) -> PodConnectorAccount:
    owner = owner or uuid4()
    return PodConnectorAccount(
        pod_id=schedule.pod_id,
        slug=schedule.pod_connector_slug,
        mode=PodConnectorMode.SHARED,
        pod_account_id=uuid4(),
        owner_user_id=owner,
        auth_config_id=uuid4(),
        connector_id="gmail",
        account=AccountEntity(
            user_id=owner,
            organization_id=uuid4(),
            auth_config_id=uuid4(),
            connector_id="gmail",
        ),
    )


def _adapter(
    binding: TriggerBinding,
    subscribed: list[dict],
    *,
    resolve_connector=None,
    bound: list[dict] | None = None,
    channels_heard: frozenset[tuple[str, str]] | None = None,
    held_elsewhere: frozenset[str] = frozenset(),
):
    """An adapter whose connector operations are stood up, not patched.

    ``channels_heard``: the (pod, Slack channel) pairs whose channel is
    connected to the pod's bot; every one, when not given.
    """

    async def _resolve(_uow, **kwargs) -> TriggerBinding:
        if bound is not None:
            bound.append(kwargs)
        return binding

    async def _resolve_connector(_uow, schedule):
        return _resolved(schedule)

    async def _subscribe(**kwargs) -> str:
        subscribed.append(kwargs)
        return "ti_123"

    async def _unsubscribe(subscription_id: str) -> None:
        subscribed.append({"deleted": subscription_id})

    async def _is_held(subscription_id: str, _besides) -> bool:
        return subscription_id in held_elsewhere

    return ExternalScheduleWriterAdapter(
        None,
        is_held=_is_held,
        resolve_binding=_resolve,
        subscribe=_subscribe,
        unsubscribe=_unsubscribe,
        resolve_connector=resolve_connector or _resolve_connector,
        pod_hears_channel=_hears(channels_heard),
    )


def _hears(channels_heard: frozenset[tuple[str, str]] | None):
    async def _pod_hears_channel(_uow, *, pod_id, team_id, channel_id) -> bool:
        del team_id
        return channels_heard is None or (str(pod_id), channel_id) in channels_heard

    return _pod_hears_channel


@pytest.mark.asyncio
async def test_a_subscribable_trigger_is_subscribed_with_the_schedules_own_config():
    subscribed: list[dict] = []
    schedule = _schedule()
    adapter = _adapter(
        TriggerBinding(
            connector_id="gmail",
            event_type="GMAIL_NEW_EMAIL",
            connection_id="ca_123",
            subscribable=True,
        ),
        subscribed,
    )

    provisioned = await adapter.create_provider_trigger(schedule)

    assert provisioned.provider_trigger_id == "ti_123"
    (call,) = subscribed
    assert call == {
        "slug": "GMAIL_NEW_EMAIL",
        "connection_id": "ca_123",
        "config": schedule.config,
    }
    # The native /webhooks/schedules/{id} callback was removed; the provider no
    # longer receives a callback_url (composio delivers via its own verified
    # webhook).
    assert "callback_url" not in call


@pytest.mark.asyncio
async def test_an_account_with_no_provider_connection_is_refused():
    """An inactive account has nothing to subscribe, so the schedule is not created."""
    adapter = _adapter(
        TriggerBinding(
            connector_id="gmail",
            event_type="GMAIL_NEW_EMAIL",
            connection_id=None,
            subscribable=True,
        ),
        [],
    )

    with pytest.raises(ScheduleValidationError):
        await adapter.create_provider_trigger(_schedule())


@pytest.mark.asyncio
async def test_a_connector_with_neither_a_subscription_nor_a_binder_is_refused():
    """The case that used to return `None` and read as success.

    The row would exist, nothing would be subscribed, and the schedule could
    never fire.
    """
    adapter = _adapter(
        TriggerBinding(
            connector_id="notion",
            event_type="page_updated",
            subscribable=False,
        ),
        [],
    )

    with pytest.raises(ScheduleValidationError):
        await adapter.create_provider_trigger(_schedule())


@pytest.mark.asyncio
async def test_a_slack_trigger_is_routed_on_its_channel_with_nothing_subscribed():
    """Slack's events reach the pod's bot, so there is no subscription to make:
    the schedule stores the routing key the heard message will carry."""
    subscribed: list[dict] = []
    adapter = _adapter(
        TriggerBinding(connector_id="slack", event_type="message", subscribable=False),
        subscribed,
    )

    provisioned = await adapter.create_provider_trigger(
        _schedule(config={"team_id": "T0INC", "channel_id": "C0INC42"})
    )

    assert subscribed == []
    assert provisioned.provider_trigger_id is None
    assert provisioned.bound_config == {
        "source": "slack",
        "event": "message",
        "team_id": "T0INC",
        "channel_id": "C0INC42",
    }


@pytest.mark.asyncio
async def test_a_slack_trigger_with_no_channel_is_refused_rather_than_stored():
    adapter = _adapter(
        TriggerBinding(connector_id="slack", event_type="message", subscribable=False),
        [],
    )

    with pytest.raises(ScheduleValidationError):
        await adapter.create_provider_trigger(_schedule(config={"team_id": "T0INC"}))


@pytest.mark.asyncio
async def test_a_slack_trigger_on_a_channel_the_pods_bot_is_not_in_is_refused():
    """Only a channel connected to the pod's bot is heard, so a schedule on
    any other would be stored and never fire, with nothing to say why."""
    schedule = _schedule(config={"team_id": "T0INC", "channel_id": "C0ELSEWHERE"})
    adapter = _adapter(
        TriggerBinding(connector_id="slack", event_type="message", subscribable=False),
        [],
        channels_heard=frozenset({(str(schedule.pod_id), "C0INC42")}),
    )

    with pytest.raises(ScheduleValidationError, match="C0ELSEWHERE"):
        await adapter.create_provider_trigger(schedule)


@pytest.mark.asyncio
async def test_a_slack_trigger_on_a_channel_the_pods_bot_hears_is_routed():
    schedule = _schedule(config={"team_id": "T0INC", "channel_id": "C0INC42"})
    adapter = _adapter(
        TriggerBinding(connector_id="slack", event_type="message", subscribable=False),
        [],
        channels_heard=frozenset({(str(schedule.pod_id), "C0INC42")}),
    )

    provisioned = await adapter.create_provider_trigger(schedule)

    assert provisioned.bound_config is not None
    assert provisioned.bound_config["channel_id"] == "C0INC42"


@pytest.mark.asyncio
async def test_a_schedule_naming_no_connector_trigger_provisions_nothing():
    adapter = _adapter(
        TriggerBinding(connector_id="gmail", event_type="x", subscribable=True), []
    )

    provisioned = await adapter.create_provider_trigger(
        _schedule(connector_trigger_id=None, pod_connector_slug=None)
    )

    assert provisioned.provider_trigger_id is None
    assert provisioned.bound_config == {}


@pytest.mark.asyncio
async def test_the_trigger_is_bound_to_the_account_the_pod_connector_resolves_to():
    """Never an account the schedule names: the connector decides, and the
    account is bound as its owner's -- a shared account's owner is not the
    schedule's."""
    schedule = _schedule()
    owner = uuid4()
    resolved = _resolved(schedule, owner=owner)
    asked: list[ScheduleEntity] = []

    async def _resolve_connector(_uow, asked_for):
        asked.append(asked_for)
        return resolved

    bound: list[dict] = []
    adapter = _adapter(
        TriggerBinding(
            connector_id="gmail",
            event_type="GMAIL_NEW_EMAIL",
            connection_id="ca_1",
            subscribable=True,
        ),
        [],
        resolve_connector=_resolve_connector,
        bound=bound,
    )

    await adapter.create_provider_trigger(schedule)

    assert asked == [schedule]
    assert bound == [
        {
            "trigger_id": "gmail_new_email",
            "account_id": resolved.account_id,
            "user_id": owner,
        }
    ]


@pytest.mark.asyncio
async def test_a_connector_that_no_longer_resolves_refuses_with_its_own_error():
    """CONNECTOR_NEEDS_ACCOUNT names its remedy; a schedule error would not."""

    async def _withdrawn(_uow, schedule):
        raise ConnectorNeedsAccountError(
            slug=schedule.pod_connector_slug, connect_url="https://app.test/c"
        )

    adapter = _adapter(
        TriggerBinding(connector_id="gmail", event_type="x", subscribable=True),
        [],
        resolve_connector=_withdrawn,
    )

    with pytest.raises(ConnectorNeedsAccountError):
        await adapter.create_provider_trigger(_schedule())


@pytest.mark.asyncio
async def test_deleting_drops_the_subscription_without_resolving_the_connector():
    """The subscription must stop most of all when the connector no longer
    resolves -- its owner left, the account was withdrawn."""
    subscribed: list[dict] = []

    async def _withdrawn(_uow, schedule):
        raise ConnectorNeedsAccountError(
            slug=schedule.pod_connector_slug, connect_url="https://app.test/c"
        )

    adapter = _adapter(
        TriggerBinding(connector_id="gmail", event_type="x", subscribable=True),
        subscribed,
        resolve_connector=_withdrawn,
    )
    schedule = _schedule(config={"provider_trigger_id": "ti_9"})

    await adapter.delete_provider_trigger(schedule)

    assert subscribed == [{"deleted": "ti_9"}]


@pytest.mark.asyncio
async def test_a_subscription_something_else_listens_with_is_not_dropped():
    """One account asked twice for one filter gets one subscription back."""
    subscribed: list[dict] = []
    adapter = _adapter(
        TriggerBinding(connector_id="gmail", event_type="x", subscribable=True),
        subscribed,
        held_elsewhere=frozenset({"ti_9"}),
    )

    await adapter.delete_provider_trigger(
        _schedule(config={"provider_trigger_id": "ti_9"})
    )

    assert subscribed == []
