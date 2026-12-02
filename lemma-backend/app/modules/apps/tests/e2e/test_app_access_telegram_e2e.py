"""A private app opened as a Telegram Mini App.

Telegram's own browser holds no Lemma session, so the access page trades the
``initData`` Telegram gave it for the host's access cookie and a token for the
API. These check who gets that -- only a member who proved the Telegram account
is theirs, from a bot that offers this very app -- and what the token can do.
"""

from __future__ import annotations

import time
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.agent_surfaces.config import surface_settings
from app.modules.agent_surfaces.contracts import telegram_mini_app
from app.modules.agent_surfaces.infrastructure.models import AgentSurface
from app.modules.agent_surfaces.infrastructure.repositories.verified_surface_identity_repository import (  # noqa: E501
    VerifiedSurfaceIdentityRepository,
)
from app.modules.agent_surfaces.services.onboarding_transport import binding_key_of
from app.modules.agent_surfaces.tests.unit.test_telegram_init_data import (
    signed_init_data,
)
from app.modules.apps.services.app_access import (
    AppAccessPurpose,
    verify_app_access_token,
)
from app.modules.apps.tests.e2e.test_app_access_security import (
    ACCESS_COOKIE,
    CONTENT,
    browser,
    check_every_request,
    hosted_app,
)

pytestmark = pytest.mark.e2e

__all__ = ["browser", "check_every_request", "hosted_app"]

BOT_ID = "7000111222"
TELEGRAM_USER = 424242
TELEGRAM_TEST_PUBLIC_KEY = (
    "ea4a6c63e29c520abef5507b132ec5f9954776aebebe7b92421eea691446d22c"
)


@pytest.fixture
def telegram(monkeypatch) -> Ed25519PrivateKey:
    """Telegram's signing key, as far as this server knows, and a system bot."""
    # A fixed key, so its public half can be written down as the setting.
    key = Ed25519PrivateKey.from_private_bytes(bytes([7]) * 32)
    assert (
        key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        == TELEGRAM_TEST_PUBLIC_KEY
    )
    monkeypatch.setattr(
        surface_settings,
        "telegram_init_data_public_key",
        "ea4a6c63e29c520abef5507b132ec5f9954776aebebe7b92421eea691446d22c",
    )
    monkeypatch.setattr(surface_settings, "telegram_bot_token", f"{BOT_ID}:secret")
    return key


def _surface(
    test_pod, *, app_name: str, status: str = "ACTIVE", id: UUID | None = None
) -> AgentSurface:
    return AgentSurface(
        id=id or uuid4(),
        pod_id=UUID(test_pod["id"]),
        organization_id=UUID(test_pod["organization_id"]),
        agent_id=UUID(test_pod["id"]),
        name=f"telegram-{uuid4().hex[:8]}",
        surface_type="TELEGRAM",
        event_mode="WEBHOOK",
        credential_mode="SYSTEM",
        config={"telegram": {"app_name": app_name}},
        status=status,
    )


async def _bot(db_manager, test_pod, *, app_name: str, status: str = "ACTIVE") -> UUID:
    async with db_manager.session_factory() as session:
        surface = _surface(test_pod, app_name=app_name, status=status)
        session.add(surface)
        await session.commit()
        return surface.id


@pytest_asyncio.fixture
async def offering_bot(db_manager, test_pod, hosted_app) -> UUID:
    return await _bot(db_manager, test_pod, app_name=hosted_app.name)


async def _link(db_manager, *, user_id: UUID, surface_id: UUID) -> None:
    """The member proves, from their Lemma session, the Telegram account is theirs."""
    async with db_manager.session_factory() as session:
        await VerifiedSurfaceIdentityRepository(
            SqlAlchemyUnitOfWork(session)
        ).prove_by_session(
            binding_key=binding_key_of(
                "TELEGRAM", None, installation_id=None, actor=str(TELEGRAM_USER)
            ),
            platform="TELEGRAM",
            external_user_id=str(TELEGRAM_USER),
            user_id=user_id,
            surface_id=surface_id,
        )
        await session.commit()


async def _person_id(client) -> UUID:
    me = await client.get("/users/me")
    assert me.status_code == 200, me.text
    return UUID(me.json()["id"])


def _launch(key: Ed25519PrivateKey, *, bot_id: str = BOT_ID) -> str:
    return signed_init_data(
        signer=key,
        bot_id=bot_id,
        auth_date=int(time.time()) - 5,
        user={"id": TELEGRAM_USER, "first_name": "Ada"},
    )


async def _open(browser, hosted_app, init_data: str, **body):
    return await browser.post(
        hosted_app.origin + "/_lemma/app-access/telegram",
        headers={"Origin": body.pop("origin", hosted_app.origin)},
        json={"init_data": init_data, **body},
    )


async def test_a_linked_member_opens_the_app_from_its_bot(
    browser,
    hosted_app,
    authenticated_client,
    db_manager,
    test_pod,
    telegram,
    offering_bot,
):
    user_id = await _person_id(authenticated_client)
    await _link(db_manager, user_id=user_id, surface_id=offering_bot)
    other_pod = await authenticated_client.post(
        "/pods",
        json={
            "organization_id": test_pod["organization_id"],
            "name": f"Other {uuid4().hex[:8]}",
            "type": "HYBRID",
        },
    )
    assert other_pod.status_code == 201, other_pod.text

    opened = await _open(browser, hosted_app, _launch(telegram))

    assert opened.status_code == 200, opened.text
    assert "SameSite=lax" in opened.headers["set-cookie"]
    claims = verify_app_access_token(
        opened.cookies[ACCESS_COOKIE],
        purpose=AppAccessPurpose.COOKIE,
        origin=hosted_app.origin,
    )
    assert claims is not None and claims.user_id == user_id
    browser.cookies.set(ACCESS_COOKIE, opened.cookies[ACCESS_COOKIE])
    page = await browser.get(hosted_app.origin + "/")
    assert page.status_code == 200 and CONTENT in page.text

    # The token reads this pod as the member...
    headers = {"Authorization": f"Bearer {opened.json()['access_token']}"}
    apps = await browser.get(f"/pods/{hosted_app.pod_id}/apps", headers=headers)
    assert apps.status_code == 200, apps.text
    # ...and is no Lemma session of theirs: their other pods stay out of reach.
    elsewhere = await browser.get(
        f"/pods/{other_pod.json()['id']}/apps", headers=headers
    )
    assert elsewhere.status_code in {401, 403, 404}, elsewhere.text


async def test_telegram_web_gets_a_cookie_made_for_its_frame(
    browser, hosted_app, authenticated_client, db_manager, telegram, offering_bot
):
    user_id = await _person_id(authenticated_client)
    await _link(db_manager, user_id=user_id, surface_id=offering_bot)

    opened = await _open(browser, hosted_app, _launch(telegram), embedded=True)

    assert opened.status_code == 200, opened.text
    cookie = opened.headers["set-cookie"]
    assert all(flag in cookie for flag in ("Secure", "SameSite=none", "Partitioned"))


async def test_an_account_nobody_linked_is_told_so_and_let_in_by_nothing(
    browser, hosted_app, telegram, offering_bot
):
    opened = await _open(browser, hosted_app, _launch(telegram))

    assert opened.status_code == 403
    assert opened.json()["code"] == "TELEGRAM_ACCOUNT_NOT_LINKED"
    assert ACCESS_COOKIE not in opened.cookies


async def test_a_launch_from_a_bot_that_offers_another_app_is_refused(
    browser, hosted_app, authenticated_client, db_manager, test_pod, telegram
):
    other = await _bot(db_manager, test_pod, app_name="some-other-app")
    await _link(
        db_manager, user_id=await _person_id(authenticated_client), surface_id=other
    )

    opened = await _open(browser, hosted_app, _launch(telegram))

    assert opened.status_code == 401
    assert ACCESS_COOKIE not in opened.cookies


async def test_a_bot_past_the_first_page_of_surfaces_still_opens_the_app(
    browser,
    hosted_app,
    authenticated_client,
    db_manager,
    test_pod,
    telegram,
    monkeypatch,
):
    # Surfaces are read a page at a time, ordered by id: with a page of one,
    # the bot that offers this app sorts onto the second page.
    monkeypatch.setattr(telegram_mini_app, "_SURFACE_PAGE", 1)
    agent = await authenticated_client.post(
        f"/pods/{test_pod['id']}/agents",
        json={
            "name": f"bot-{uuid4().hex[:6]}",
            "instruction": "Answer.",
            "agent_runtime": {"profile_id": "system:lemma"},
        },
    )
    assert agent.status_code == 201, agent.text
    first = UUID(f"00000000-0000-4000-8000-{uuid4().hex[:12]}")
    last = UUID(f"ffffffff-ffff-4fff-bfff-{uuid4().hex[:12]}")
    async with db_manager.session_factory() as session:
        session.add(_surface(test_pod, app_name="some-other-app", id=first))
        offering = _surface(test_pod, app_name=hosted_app.name, id=last)
        offering.agent_id = UUID(agent.json()["id"])
        session.add(offering)
        await session.commit()
    await _link(
        db_manager, user_id=await _person_id(authenticated_client), surface_id=last
    )

    opened = await _open(browser, hosted_app, _launch(telegram))

    assert opened.status_code == 200, opened.text


async def test_a_launch_from_a_bot_that_is_not_live_is_refused(
    browser, hosted_app, authenticated_client, db_manager, test_pod, telegram
):
    # A bot in error or awaiting set-up answers no chats; it opens no app either.
    broken = await _bot(db_manager, test_pod, app_name=hosted_app.name, status="ERROR")
    await _link(
        db_manager, user_id=await _person_id(authenticated_client), surface_id=broken
    )

    opened = await _open(browser, hosted_app, _launch(telegram))

    assert opened.status_code == 401
    assert ACCESS_COOKIE not in opened.cookies


@pytest.mark.parametrize("case", ["other-bot", "forged", "other-origin"])
async def test_anything_but_telegrams_launch_on_this_host_is_refused(
    browser, hosted_app, authenticated_client, db_manager, telegram, offering_bot, case
):
    await _link(
        db_manager,
        user_id=await _person_id(authenticated_client),
        surface_id=offering_bot,
    )
    init_data = {
        "other-bot": _launch(telegram, bot_id="999"),
        "forged": _launch(Ed25519PrivateKey.generate()),
        "other-origin": _launch(telegram),
    }[case]
    body = {"origin": "https://evil.example.test"} if case == "other-origin" else {}

    opened = await _open(browser, hosted_app, init_data, **body)

    assert opened.status_code == 401
    assert ACCESS_COOKIE not in opened.cookies
