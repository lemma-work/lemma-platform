"""Recording an account's installation never outlives a release racing it.

Ending a hold deletes the binding row and then clears the accounts naming the
installation. Under READ COMMITTED, a writer that only checked the row
existed could see a row a release had deleted but not committed, and write a
routing key the release's account update never sees: the account would name
an installation its organization no longer holds. ``record_if_held`` locks
the binding row until it commits, so the two are serialized whichever starts
first. Two real Postgres sessions, both orderings.
"""

from __future__ import annotations

import asyncio
from uuid import UUID

import pytest
from sqlalchemy import select

from app.core.infrastructure.db.session import async_session_maker
from app.modules.connectors.domain.account import AccountEntity
from app.modules.connectors.infrastructure.models.account import Account
from app.modules.connectors.services.auth.github_bindings import (
    RELEASED,
    claim_installation,
    end_for_organization,
    record_if_held,
)
from app.modules.connectors.tests.e2e.test_github_installation_binding_e2e import (
    _account_in,
    _github_connector,
    _installation_id,
)

pytestmark = pytest.mark.e2e

#: Long enough for the second session to reach the lock and wait on it.
_SETTLE_SECONDS = 0.5


async def _held_with_an_account(scenario, db_session) -> tuple[str, str, str]:
    await scenario.create_org(name_prefix="Release race")
    await _github_connector(db_session)
    installation_id = _installation_id()
    await claim_installation(
        db_session,
        installation_id=installation_id,
        organization_id=UUID(scenario.org_id),
        user_id=UUID(scenario.owner_user["id"]),
        administered=True,
    )
    await db_session.commit()
    account_id = await _account_in(
        db_session, org_id=scenario.org_id, user_id=scenario.owner_user["id"]
    )
    return installation_id, scenario.org_id, account_id


def _entity(account_id: str, org_id: str) -> AccountEntity:
    return AccountEntity.model_construct(
        id=UUID(account_id), organization_id=UUID(org_id), connector_id="github"
    )


async def _external_ref(account_id: str) -> str | None:
    async with async_session_maker() as session:
        return await session.scalar(
            select(Account.external_ref).where(Account.id == UUID(account_id))
        )


async def test_a_release_waiting_on_a_record_clears_what_it_wrote(scenario, db_session):
    installation_id, org_id, account_id = await _held_with_an_account(
        scenario, db_session
    )

    async with async_session_maker() as recording, async_session_maker() as releasing:
        assert await record_if_held(
            recording, _entity(account_id, org_id), installation_id
        )

        async def release():
            ended = await end_for_organization(
                releasing, installation_id, UUID(org_id), reason=RELEASED
            )
            await releasing.commit()
            return ended

        released = asyncio.create_task(release())
        await asyncio.sleep(_SETTLE_SECONDS)
        assert not released.done(), "the release waits for the record's lock"
        await recording.commit()
        assert await released is not None

    assert await _external_ref(account_id) is None


async def test_a_record_waiting_on_a_release_writes_nothing(scenario, db_session):
    installation_id, org_id, account_id = await _held_with_an_account(
        scenario, db_session
    )

    async with async_session_maker() as recording, async_session_maker() as releasing:
        assert (
            await end_for_organization(
                releasing, installation_id, UUID(org_id), reason=RELEASED
            )
            is not None
        )

        async def record():
            written = await record_if_held(
                recording, _entity(account_id, org_id), installation_id
            )
            await recording.commit()
            return written

        recorded = asyncio.create_task(record())
        await asyncio.sleep(_SETTLE_SECONDS)
        assert not recorded.done(), "the record waits for the release's delete"
        await releasing.commit()
        assert await recorded is False

    assert await _external_ref(account_id) is None
