"""The Mac owner's sign-in against a real database, SuperTokens and Redis.

The unit tests hand `ensure_mac_owner` and the route their collaborators. That
proves the decisions between them and certifies nothing about the halves that
decide on a real installation: which row the owner query picks, whether the
real sign-up recipe accepts the stand-in, whether an orphaned login really
adopts, and whether the route is reachable through the auth middleware and
redeems into a working session. These run those halves.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import delete, select, update

from app.core.email.undeliverable import MAC_OWNER_EMAIL_DOMAIN
from app.core.infrastructure.db.session import async_session_maker
from app.modules.identity.config import identity_settings
from app.modules.identity.infrastructure.models.user_models import User
from app.modules.identity.services.mac_owner import (
    MAC_OWNER_EMAIL,
    OWNER_KEY_HEADER,
    MacOwnerUnavailable,
    _adopt_orphaned_login,
    _sign_up,
    get_mac_owner_lookup,
    owner_in,
)

pytestmark = pytest.mark.e2e

KEY = "owner-key-" + "k" * 40


def _user(email: str, *, created_at: datetime, active: bool = True) -> User:
    return User(
        id=uuid4(),
        email=email,
        is_verified=False,
        is_active=active,
        is_superuser=False,
        is_deleted=False,
        created_at=created_at,
        updated_at=created_at,
    )


@pytest.mark.asyncio
async def test_the_owner_is_the_first_account_and_never_a_teammate(db_session):
    """Rows older than every other in the shared database stand in for an
    installation's first account and a teammate who joined after it. Nothing
    is committed: the transaction is rolled back."""
    dawn = datetime(1970, 1, 2, tzinfo=timezone.utc)
    first = _user(f"first-{uuid4().hex[:8]}@example.com", created_at=dawn)
    teammate = _user(
        f"teammate-{uuid4().hex[:8]}@example.com", created_at=dawn + timedelta(days=1)
    )
    db_session.add_all([first, teammate])
    try:
        assert await owner_in(db_session) == first.id

        # The first account is gone and a teammate's is not: refuse, rather
        # than open the teammate's account for whoever is at this Mac.
        first.is_active = False
        with pytest.raises(MacOwnerUnavailable):
            await owner_in(db_session)

        # The stand-in is only ever this route's own owner: it wins.
        stand_in = _user(MAC_OWNER_EMAIL, created_at=dawn + timedelta(days=2))
        db_session.add(stand_in)
        assert await owner_in(db_session) == stand_in.id
    finally:
        await db_session.rollback()


@pytest.mark.asyncio
async def test_a_stand_in_signs_up_through_the_real_recipe_and_adopts(test_app):
    """The stand-in domain passes the sign-up every account goes through, and a
    login whose row went missing is adopted under its own id."""
    email = f"owner-{uuid4().hex[:10]}@{MAC_OWNER_EMAIL_DOMAIN}"

    made = await _sign_up(email, secrets.token_urlsafe(48))
    assert made is not None
    async with async_session_maker() as session:
        row = await session.get(User, made)
        assert row is not None and row.is_active and row.email == email

    # Taken now: a second sign-up for it is the address taken, not an error.
    assert await _sign_up(email, secrets.token_urlsafe(48)) is None

    # The login stays, its row goes: what a sign-up interrupted between the
    # two leaves behind. Adoption writes the row back under the login's id.
    async with async_session_maker() as session:
        await session.execute(delete(User).where(User.id == made))
        await session.commit()
    assert await _adopt_orphaned_login(email) == made
    async with async_session_maker() as session:
        assert await session.scalar(select(User.is_active).where(User.id == made))


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


@pytest.mark.asyncio
async def test_the_owner_key_signs_the_owner_in_through_the_whole_stack(
    async_client: AsyncClient, test_app, signup_user, monkeypatch
):
    """Request, owner completion, redemption, then an authenticated call --
    through the auth middleware, which has to let the route through unsigned.

    The owner is pinned to an account this test makes: who the owner is on
    the shared database is the test above's business, not this one's.
    """
    monkeypatch.setattr(identity_settings, "lemma_local_owner_key", SecretStr(KEY))
    owner = await signup_user(email=f"mac-owner-{uuid4().hex[:8]}@example.com")

    async def pinned() -> UUID:
        return UUID(owner["id"])

    test_app.dependency_overrides[get_mac_owner_lookup] = lambda: pinned
    try:
        verifier = "owner-verifier-" + uuid4().hex + uuid4().hex
        created = await async_client.post(
            "/auth/desktop/requests", json={"code_challenge": _challenge(verifier)}
        )
        assert created.status_code == 200, created.text
        request_id = created.json()["request_id"]

        unkeyed = await async_client.post(
            "/auth/desktop/owner", json={"request_id": request_id}
        )
        assert unkeyed.status_code == 404, unkeyed.text

        keyed = await async_client.post(
            "/auth/desktop/owner",
            json={"request_id": request_id},
            headers={OWNER_KEY_HEADER: KEY},
        )
        assert keyed.status_code == 200, keyed.text

        async with AsyncClient(
            transport=ASGITransport(app=test_app), base_url="http://test"
        ) as window:
            redeemed = await window.post(
                "/auth/desktop/session",
                headers={"st-auth-mode": "cookie"},
                json={"request_id": request_id, "code_verifier": verifier},
            )
            assert redeemed.status_code == 200, redeemed.text
            me = await window.get("/users/me")
            assert me.status_code == 200, me.text
            assert me.json()["email"] == owner["email"]
    finally:
        test_app.dependency_overrides.pop(get_mac_owner_lookup, None)


@pytest.mark.asyncio
async def test_a_deleted_first_account_is_gone_too(db_session):
    """`owner_in` reads `is_deleted` as well as `is_active`: a tombstone is gone."""
    dawn = datetime(1970, 1, 1, tzinfo=timezone.utc)
    tombstone = _user(f"erased-{uuid4().hex[:8]}@example.com", created_at=dawn)
    teammate = _user(
        f"teammate-{uuid4().hex[:8]}@example.com", created_at=dawn + timedelta(days=1)
    )
    db_session.add_all([tombstone, teammate])
    try:
        await db_session.flush()
        await db_session.execute(
            update(User).where(User.id == tombstone.id).values(is_deleted=True)
        )
        with pytest.raises(MacOwnerUnavailable):
            await owner_in(db_session)
    finally:
        await db_session.rollback()
