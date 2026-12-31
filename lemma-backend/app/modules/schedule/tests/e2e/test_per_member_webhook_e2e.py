"""Each member's own email, end to end: one automation, one account each.

A PER_MEMBER webhook schedule subscribes on the account of every member who
turns it on. These drive it through the API and the webhook handler, over real
Postgres, with the provider's SDK client stood in for by one that behaves as
Composio does: asked twice for the same account and filter, it answers with the
subscription it already has.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from composio.exceptions import ComposioError
from httpx import AsyncClient
from sqlalchemy import text

from app.core.infrastructure.db.session import async_session_maker
from app.core.infrastructure.db.uow_factory import SessionUnitOfWorkFactory
from app.core.infrastructure.work import WorkClass
from app.modules.connectors.infrastructure import composio_client
from app.modules.connectors.infrastructure.models.account import Account
from app.modules.connectors.infrastructure.models.auth_config import AuthConfig
from app.modules.connectors.infrastructure.models.connector import Connector
from app.modules.connectors.infrastructure.models.connector_trigger import (
    ConnectorTrigger,
)
from app.modules.connectors.infrastructure.models.pod_connector import (
    PodAccount,
    PodConnector,
)
from app.modules.schedule.api.dependencies import get_webhook_handler
from app.modules.schedule.repositories.listening_queries import (
    schedules_listening_through,
)
from app.modules.schedule.services.trigger_filter import install_schedule_filter
from app.modules.schedule.tests.e2e.trigger_work_support import (
    CountingFilter,
    create_pod,
    daily_fire_cap,
    execute,
    items,
    run,
    scalar,
)
from app.modules.test_support.e2e_authz import (
    add_pod_member,
    auth_headers,
    invite_org_member,
    signup_user,
)

pytestmark = [pytest.mark.e2e, pytest.mark.asyncio, pytest.mark.drives_work]

NEW_MAIL = "PER_MEMBER_MAIL_RECEIVED"


@dataclass
class _Provider:
    """The provider's triggers: what is subscribed, and what was dropped."""

    live: dict[str, tuple[str, str]] = field(default_factory=dict)
    dropped: list[str] = field(default_factory=list)
    #: Connections whose next subscription it refuses.
    refusing: set[str] = field(default_factory=set)

    @property
    def triggers(self) -> _Provider:
        return self

    def create(
        self, *, slug: str, connected_account_id: str, trigger_config: dict
    ) -> SimpleNamespace:
        assert slug == NEW_MAIL
        if connected_account_id in self.refusing:
            raise ComposioError("no")
        asked = (connected_account_id, json.dumps(trigger_config, sort_keys=True))
        for trigger_id, held in self.live.items():
            if held == asked:
                return SimpleNamespace(trigger_id=trigger_id)
        trigger_id = f"ti_{uuid4().hex[:10]}"
        self.live[trigger_id] = asked
        return SimpleNamespace(trigger_id=trigger_id)

    def delete(self, trigger_id: str) -> None:
        self.live.pop(trigger_id, None)
        self.dropped.append(trigger_id)

    def on(self, connection: str) -> list[str]:
        return [one for one, (whose, _) in self.live.items() if whose == connection]


@pytest.fixture
def provider(monkeypatch) -> _Provider:
    fake = _Provider()
    monkeypatch.setattr(composio_client, "get_composio_client", lambda **_: fake)
    return fake


@dataclass
class _Team:
    """A pod with one per-member mail connector, and two people in it."""

    client: AsyncClient
    pod_id: UUID
    slug: str
    auth_config_id: UUID
    org_id: str
    author: dict
    joiner: dict

    def _headers(self, who: dict) -> dict | None:
        return None if who is self.author else auth_headers(who)

    async def call(self, who: dict, method: str, path: str, **kwargs):
        return await self.client.request(
            method,
            f"/pods/{self.pod_id}{path}",
            headers=self._headers(who),
            **kwargs,
        )

    async def connect(self, who: dict, *, default: bool = True) -> tuple[UUID, str]:
        """An account of theirs in the pod: its pod account, and connection."""
        connection = f"ca_{uuid4().hex[:8]}"
        async with async_session_maker() as session:
            account = Account(
                user_id=UUID(who["id"]),
                organization_id=UUID(self.org_id),
                connector_id="gmail",
                auth_config_id=self.auth_config_id,
                provider_account_id=connection,
                credentials={"connection_id": connection},
            )
            session.add(account)
            await session.flush()
            in_pod = PodAccount(
                pod_id=self.pod_id,
                account_id=account.id,
                auth_config_id=self.auth_config_id,
                owner_user_id=UUID(who["id"]),
                visibility="PERSONAL",
                is_member_default=default,
                source="MANUAL",
            )
            session.add(in_pod)
            await session.commit()
            return in_pod.id, connection

    async def create(self, *, status: int = 201, **fields) -> dict:
        response = await self.call(
            self.author,
            "POST",
            "/schedules",
            json={
                "name": f"mail-{uuid4().hex[:6]}",
                "schedule_type": "WEBHOOK",
                "agent_name": "POD_DEFAULT",
                "instruction": "Summarise this email.",
                "pod_connector": self.slug,
                "connector_trigger_id": NEW_MAIL,
                "config": {"label": "INBOX"},
                "visibility": "POD",
                "kind": "PER_MEMBER",
                **fields,
            },
        )
        assert response.status_code == status, response.text
        return response.json()

    async def turn_on(self, who: dict, schedule: dict, **params):
        return await self.call(
            who, "PUT", f"/schedules/{schedule['id']}/enrolments/me", params=params
        )

    async def turn_off(self, who: dict, schedule: dict) -> None:
        response = await self.call(
            who, "DELETE", f"/schedules/{schedule['id']}/enrolments/me"
        )
        assert response.status_code == 204, response.text


@pytest.fixture
async def team(
    authenticated_client: AsyncClient,
    async_client: AsyncClient,
    fixed_test_org,
    fixed_test_user,
    provider,
) -> _Team:
    pod_id = await create_pod(authenticated_client, fixed_test_org["id"])
    joiner = await signup_user(async_client, "mail-joiner")
    org_member = await invite_org_member(
        authenticated_client, async_client, org_id=fixed_test_org["id"], user=joiner
    )
    await add_pod_member(
        authenticated_client,
        pod_id=str(pod_id),
        organization_member_id=org_member["id"],
        role="POD_USER",
    )
    slug = f"mail-{uuid4().hex[:6]}"
    async with async_session_maker() as session:
        if await session.get(Connector, "gmail") is None:
            session.add(
                Connector(
                    id="gmail",
                    title="Gmail",
                    kinds=[
                        {
                            "kind": "composio",
                            "auth_scheme": "OAUTH2",
                            "toolkit_slug": "gmail",
                        }
                    ],
                    is_active=True,
                )
            )
            await session.flush()
        if await session.get(ConnectorTrigger, NEW_MAIL) is None:
            session.add(
                ConnectorTrigger(
                    id=NEW_MAIL,
                    connector_id="gmail",
                    event_type=NEW_MAIL,
                    description="A new email",
                    config_schema={"type": "object"},
                    payload_schema={"type": "object"},
                )
            )
        auth_config = AuthConfig(
            organization_id=UUID(fixed_test_org["id"]),
            connector_id="gmail",
            kind="composio",
            name=slug,
        )
        session.add(auth_config)
        await session.flush()
        session.add(
            PodConnector(
                pod_id=pod_id,
                slug=slug,
                auth_config_id=auth_config.id,
                mode="PER_MEMBER",
                created_by_user_id=UUID(fixed_test_user["id"]),
            )
        )
        await session.commit()
        auth_config_id = auth_config.id
    return _Team(
        # The author's token is on this client; a member's request brings its own.
        client=authenticated_client,
        pod_id=pod_id,
        slug=slug,
        auth_config_id=auth_config_id,
        org_id=fixed_test_org["id"],
        author=fixed_test_user,
        joiner=joiner,
    )


async def _mail_arrives(trigger_id: str, event_id: str) -> None:
    handler = get_webhook_handler(SessionUnitOfWorkFactory(async_session_maker))
    await handler.handle_webhook(
        source="composio",
        payload={
            "id": event_id,
            "type": NEW_MAIL,
            "data": {"trigger_nano_id": trigger_id, "subject": "Hello"},
        },
    )


async def _ran_for(schedule: dict) -> list[str]:
    async with async_session_maker() as session:
        rows = await session.execute(
            text(
                "SELECT user_id::text FROM schedule_runs WHERE schedule_id = :id "
                "ORDER BY created_at, id"
            ),
            {"id": schedule["id"]},
        )
        return [row[0] for row in rows.all()]


async def _enrolment(schedule: dict, who: dict):
    async with async_session_maker() as session:
        return (
            await session.execute(
                text(
                    "SELECT is_active, paused_reason, provider_trigger_id "
                    "FROM schedule_enrolments "
                    "WHERE schedule_id = :id AND user_id = :who"
                ),
                {"id": schedule["id"], "who": who["id"]},
            )
        ).one_or_none()


async def _both_on(team: _Team) -> tuple[dict, str, str]:
    """The schedule on for both, and each one's connection."""
    _, authors = await team.connect(team.author)
    _, joiners = await team.connect(team.joiner)
    schedule = await team.create()
    joined = await team.turn_on(team.joiner, schedule)
    assert joined.status_code == 200, joined.text
    return schedule, authors, joiners


async def test_each_members_mail_runs_it_once_for_them(team: _Team, provider):
    schedule, authors, joiners = await _both_on(team)
    # One subscription on each account, and none that is the schedule's own.
    [authors_trigger], [joiners_trigger] = provider.on(authors), provider.on(joiners)
    assert await scalar(
        "SELECT config->>'provider_trigger_id' IS NULL AND pod_account_id IS NULL "
        "FROM schedules WHERE id = :id",
        id=schedule["id"],
    )

    await _mail_arrives(joiners_trigger, "evt-1")
    await _mail_arrives(joiners_trigger, "evt-1")
    assert await _ran_for(schedule) == [team.joiner["id"]]
    # The same mail, to both of them, is each one's own.
    await _mail_arrives(authors_trigger, "evt-1")
    assert await _ran_for(schedule) == [team.joiner["id"], team.author["id"]]

    await run(WorkClass.AUTOMATION)
    started = await scalar(
        "SELECT count(*) FROM schedule_runs WHERE schedule_id = :id "
        "AND status = 'DISPATCHED'",
        id=schedule["id"],
    )
    assert started == 2


async def test_nobody_reads_another_members_mail_in_the_runs(team: _Team, provider):
    schedule, _, joiners = await _both_on(team)
    await _mail_arrives(provider.on(joiners)[0], "evt-private")

    # The author may edit the schedule. The run carries the joiner's email.
    authors = await team.call(team.author, "GET", f"/schedules/{schedule['id']}/runs")
    assert authors.json()["items"] == []
    own = await team.call(team.joiner, "GET", f"/schedules/{schedule['id']}/runs")
    [mine] = own.json()["items"]
    await execute(
        "UPDATE schedule_runs SET status = 'DEAD_LETTERED' WHERE id = :id",
        id=mine["id"],
    )
    # Nor is it the author's to run again; to them it is not there. The joiner
    # may, though they cannot edit the schedule.
    retry = f"/schedules/{schedule['id']}/runs/{mine['id']}/retry"
    refused = await team.call(team.author, "POST", retry)
    assert refused.status_code == 409, refused.text
    retried = await team.call(team.joiner, "POST", retry)
    assert retried.status_code < 300, retried.text
    # They see who has it on, not which account.
    listed = await team.call(
        team.author, "GET", f"/schedules/{schedule['id']}/enrolments"
    )
    accounts = {
        item["user_id"]: item["pod_account_id"] for item in listed.json()["items"]
    }
    assert accounts[team.joiner["id"]] is None
    assert accounts[team.author["id"]] is not None


async def test_it_listens_only_on_an_account_of_the_members_own(team: _Team, provider):
    authors_account, _ = await team.connect(team.author)
    schedule = await team.create()

    unconnected = await team.turn_on(team.joiner, schedule)
    assert unconnected.status_code >= 400
    assert unconnected.json()["code"] == "CONNECTION_REQUIRED"
    await team.connect(team.joiner)
    second, connection = await team.connect(team.joiner, default=False)
    borrowed = await team.turn_on(
        team.joiner, schedule, pod_account_id=str(authors_account)
    )
    assert 400 <= borrowed.status_code < 500, borrowed.text
    assert await _enrolment(schedule, team.joiner) is None

    chosen = await team.turn_on(team.joiner, schedule, pod_account_id=str(second))
    assert chosen.status_code == 200, chosen.text
    assert chosen.json()["pod_account_id"] == str(second)
    assert len(provider.on(connection)) == 1


async def test_a_shared_account_is_refused_and_stops_one_already_on(
    team: _Team, provider
):
    account, connection = await team.connect(team.author)
    schedule = await team.create()
    async with async_session_maker() as session:
        await session.execute(
            text(
                "UPDATE pod_connectors SET mode = 'SHARED', "
                "shared_pod_account_id = :account WHERE pod_id = :pod AND slug = :slug"
            ),
            {"account": account, "pod": team.pod_id, "slug": team.slug},
        )
        await session.execute(
            text("UPDATE pod_accounts SET visibility = 'POD' WHERE id = :account"),
            {"account": account},
        )
        await session.commit()

    refused = await team.create(status=422)
    assert "TEAM" in refused["message"]
    # What was already listening hears nothing now that the account is shared.
    await _mail_arrives(provider.on(connection)[0], "evt-shared")
    assert await _ran_for(schedule) == []


async def test_a_plain_webhook_cannot_run_for_each_member(team: _Team):
    await team.create(
        status=422,
        pod_connector=None,
        connector_trigger_id=None,
        config={"source": "composio"},
    )


async def test_turning_it_off_drops_only_what_nothing_else_holds(team: _Team, provider):
    schedule, _, joiners = await _both_on(team)
    [trigger] = provider.on(joiners)
    # Their own schedule with the same filter: the provider gives both one id.
    personal = await team.call(
        team.joiner,
        "POST",
        "/schedules",
        json={
            "name": f"own-{uuid4().hex[:6]}",
            "schedule_type": "WEBHOOK",
            "agent_name": "POD_DEFAULT",
            "instruction": "Mine.",
            "pod_connector": team.slug,
            "connector_trigger_id": NEW_MAIL,
            "config": {"label": "INBOX"},
            "visibility": "PERSONAL",
        },
    )
    assert personal.status_code == 201, personal.text
    assert provider.on(joiners) == [trigger]

    await team.turn_off(team.joiner, schedule)
    await run(WorkClass.AUTOMATION)
    assert provider.on(joiners) == [trigger], "their own schedule still listens"
    await _mail_arrives(trigger, "evt-off")
    assert await _ran_for(schedule) == []

    # On again, and their own one deleted: the enrolment keeps it.
    assert (await team.turn_on(team.joiner, schedule)).status_code == 200
    gone = await team.call(team.joiner, "DELETE", f"/schedules/{personal.json()['id']}")
    assert gone.status_code == 204, gone.text
    assert provider.on(joiners) == [trigger]

    await team.turn_off(team.joiner, schedule)
    await run(WorkClass.AUTOMATION)
    assert provider.on(joiners) == []


async def test_editing_the_filter_moves_everybodys_subscription(team: _Team, provider):
    schedule, authors, joiners = await _both_on(team)
    [authors_old], [joiners_old] = provider.on(authors), provider.on(joiners)

    # Refused for the editor: nothing changes.
    provider.refusing.add(authors)
    refused = await team.call(
        team.author,
        "PATCH",
        f"/schedules/{schedule['id']}",
        json={"config": {"label": "IMPORTANT"}},
    )
    assert refused.status_code >= 400, refused.text
    provider.refusing.clear()
    assert (provider.on(authors), provider.on(joiners)) == (
        [authors_old],
        [joiners_old],
    )

    edited = await team.call(
        team.author,
        "PATCH",
        f"/schedules/{schedule['id']}",
        json={"config": {"label": "IMPORTANT"}},
    )
    assert edited.status_code == 200, edited.text
    await run(WorkClass.AUTOMATION)

    for who, connection, old in (
        (team.author, authors, authors_old),
        (team.joiner, joiners, joiners_old),
    ):
        [new] = provider.on(connection)
        assert new != old
        assert (await _enrolment(schedule, who)).provider_trigger_id == new
    assert set(provider.dropped) == {authors_old, joiners_old}


async def test_a_member_whose_account_is_gone_is_asked_again_after_an_edit(
    team: _Team, provider
):
    schedule, _, _ = await _both_on(team)
    async with async_session_maker() as session:
        await session.execute(
            text("DELETE FROM pod_accounts WHERE owner_user_id = :who"),
            {"who": team.joiner["id"]},
        )
        await session.commit()
    edited = await team.call(
        team.author,
        "PATCH",
        f"/schedules/{schedule['id']}",
        json={"config": {"label": "IMPORTANT"}},
    )
    assert edited.status_code == 200, edited.text

    await run(WorkClass.AUTOMATION)

    theirs = await _enrolment(schedule, team.joiner)
    assert (theirs.is_active, theirs.paused_reason) == (False, "NEEDS_YOUR_SETUP")
    assert (await _enrolment(schedule, team.author)).is_active


async def test_leaving_the_pod_and_deleting_it_stop_the_subscriptions(
    team: _Team, provider
):
    schedule, authors, joiners = await _both_on(team)
    found = await team.call(
        team.author, "GET", f"/members/lookup/by-user-id/{team.joiner['id']}"
    )
    removed = await team.call(
        team.author, "DELETE", f"/members/{found.json()['pod_member_id']}"
    )
    assert removed.status_code == 204, removed.text
    await run(WorkClass.EVENTS, WorkClass.AUTOMATION)
    assert await _enrolment(schedule, team.joiner) is None
    assert provider.on(joiners) == []
    assert len(provider.on(authors)) == 1

    deleted = await team.call(team.author, "DELETE", f"/schedules/{schedule['id']}")
    assert deleted.status_code == 204, deleted.text
    await run(WorkClass.AUTOMATION)
    assert provider.on(authors) == []


async def test_a_closed_account_ends_only_its_own_instance(team: _Team, provider):
    """Even its author's: a definition everybody turned on for themselves does
    not stop for the others because the person who wrote it is gone."""
    schedule, authors, joiners = await _both_on(team)
    [authors_trigger], [joiners_trigger] = provider.on(authors), provider.on(joiners)
    account = team.author["id"]
    await execute("UPDATE users SET is_active = false WHERE id = :id", id=account)
    try:
        await _mail_arrives(authors_trigger, "evt-closed")
        await _mail_arrives(joiners_trigger, "evt-open")
        await run(WorkClass.AUTOMATION)
        await run(WorkClass.AUTOMATION)
    finally:
        await execute("UPDATE users SET is_active = true WHERE id = :id", id=account)

    async def ended(who: dict) -> str:
        return await scalar(
            "SELECT status FROM schedule_runs WHERE schedule_id = :id "
            "AND user_id = :who",
            id=schedule["id"],
            who=who["id"],
        )

    assert (await ended(team.author), await ended(team.joiner)) == (
        "FILTERED",
        "DISPATCHED",
    )
    assert await _enrolment(schedule, team.author) is None
    assert provider.on(authors) == []
    assert (await _enrolment(schedule, team.joiner)).is_active
    assert len(provider.on(joiners)) == 1
    assert await scalar(
        "SELECT is_active FROM schedules WHERE id = :id", id=schedule["id"]
    )


async def test_a_busy_inbox_reaches_only_its_own_ceiling(team: _Team, provider):
    schedule, authors, joiners = await _both_on(team)
    [authors_trigger], [joiners_trigger] = provider.on(authors), provider.on(joiners)
    async with daily_fire_cap(team.pod_id, 1):
        await _mail_arrives(joiners_trigger, "evt-1")
        await _mail_arrives(joiners_trigger, "evt-2")
        await _mail_arrives(authors_trigger, "evt-3")

    assert await _ran_for(schedule) == [team.joiner["id"], team.author["id"]]
    theirs = await _enrolment(schedule, team.joiner)
    assert (theirs.is_active, theirs.paused_reason) == (False, "fire_cap")
    assert (await _enrolment(schedule, team.author)).is_active
    assert await scalar(
        "SELECT is_active FROM schedules WHERE id = :id", id=schedule["id"]
    )
    [notice] = await items("schedule.paused_notice")
    assert notice.payload["user_id"] == team.joiner["id"]


async def test_a_filtered_event_is_judged_and_run_as_its_member(team: _Team, provider):
    _, joiners = (await team.connect(team.author), await team.connect(team.joiner))
    schedule = await team.create(filter_instruction="Only invoices")
    assert (await team.turn_on(team.joiner, schedule)).status_code == 200
    [trigger] = provider.on(joiners[1])
    judge = CountingFilter()
    install_schedule_filter(judge)
    try:
        await _mail_arrives(trigger, "evt-yes")
        await run(WorkClass.AUTOMATION)
        assert await _ran_for(schedule) == [team.joiner["id"]]
        # Turned off before the model is asked: nobody reads their mail.
        await _mail_arrives(trigger, "evt-late")
        await team.turn_off(team.joiner, schedule)
        await run(WorkClass.AUTOMATION)
    finally:
        install_schedule_filter(None)
    assert len(judge.asked) == 1
    assert await _ran_for(schedule) == [team.joiner["id"]]


async def test_the_reconciler_knows_a_members_subscription_from_an_orphan(
    team: _Team, provider
):
    schedule, _, joiners = await _both_on(team)
    [trigger] = provider.on(joiners)
    async with async_session_maker() as session:
        held = await schedules_listening_through(session, [trigger, "ti_orphan"])
    assert set(held) == {trigger}
    assert str(held[trigger].id) == schedule["id"]
    assert str(held[trigger].member_id) == team.joiner["id"]
    assert str(held[trigger].user_id) == team.joiner["id"]
