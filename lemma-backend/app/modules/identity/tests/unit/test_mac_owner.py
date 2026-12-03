"""The Mac owner's sign-in: only the installation's own key completes it."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.email.email_sender import EmailDeliveryError, EmailSender
from app.core.email.undeliverable import MAC_OWNER_EMAIL_DOMAIN, is_undeliverable
from app.modules.identity.api.controllers.auth_controller import (
    DesktopOwnerRequest,
    complete_desktop_owner_request,
    require_owner_key,
    router as auth_router,
)
from app.modules.identity.config import IdentitySettings, identity_settings
from app.modules.identity.domain.errors import UserConflictError
from app.modules.identity.domain.email_domains import (
    PUBLIC_EMAIL_PROVIDER_DOMAINS,
    work_domain_from_email,
)
from app.modules.identity.services.desktop_auth_handoff import (
    DesktopAuthRequestNotFound,
    get_desktop_auth_handoff_store,
)
from app.modules.identity.services.mac_owner import (
    MAC_OWNER_EMAIL,
    OWNER_KEY_HEADER,
    MacOwnerUnavailable,
    _sign_up,
    ensure_mac_owner,
    get_mac_owner_lookup,
    owner_key_matches,
)

KEY = "k" * 43
REQUEST_ID = "desktop-request-123456789"


def _settings(key: str | None) -> IdentitySettings:
    return IdentitySettings(lemma_local_owner_key=SecretStr(key) if key else None)


# ── the key ──────────────────────────────────────────────────────────


def test_the_key_must_match_exactly():
    settings = _settings(KEY)
    assert owner_key_matches(KEY, settings)
    assert not owner_key_matches(KEY[:-1] + "j", settings)
    assert not owner_key_matches(KEY + "k", settings)


@pytest.mark.parametrize("presented", [None, "", KEY])
def test_without_a_configured_key_nothing_matches(presented):
    """A hosted or server deployment has no owner, whatever a caller sends."""
    assert not owner_key_matches(presented, _settings(None))


def test_a_short_configured_key_turns_the_sign_in_off():
    short = "k" * 8
    assert not owner_key_matches(short, _settings(short))


# ── the route ────────────────────────────────────────────────────────


class _Store:
    def __init__(self, failure: Exception | None = None):
        self.failure = failure
        self.completed: list[tuple[str, object]] = []

    async def complete(self, request_id, user_id):
        if self.failure is not None:
            raise self.failure
        self.completed.append((request_id, user_id))


def _request(key: str | None):
    return SimpleNamespace(headers={OWNER_KEY_HEADER: key} if key else {})


@pytest.fixture
def owner_key(monkeypatch):
    monkeypatch.setattr(identity_settings, "lemma_local_owner_key", SecretStr(KEY))


def _owner(user_id):
    async def lookup():
        return user_id

    return lookup


async def _must_not_look_up():
    raise AssertionError("an owner was looked up for a caller without the key")


@pytest.mark.asyncio
@pytest.mark.parametrize("presented", [None, "wrong-" + KEY])
async def test_the_route_is_a_404_without_the_key(owner_key, presented):
    with pytest.raises(HTTPException) as exc:
        await require_owner_key(_request(presented))
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_the_route_is_a_404_where_no_key_is_configured(monkeypatch):
    monkeypatch.setattr(identity_settings, "lemma_local_owner_key", None)
    with pytest.raises(HTTPException) as exc:
        await require_owner_key(_request(KEY))
    assert exc.value.status_code == 404


def _owner_route_app() -> FastAPI:
    app = FastAPI()
    app.include_router(auth_router)
    app.dependency_overrides[get_desktop_auth_handoff_store] = _Store
    app.dependency_overrides[get_mac_owner_lookup] = lambda: _must_not_look_up
    return app


@pytest.mark.parametrize(
    "body", [{}, {"request_id": "short"}, {"request_id": REQUEST_ID}]
)
def test_the_key_is_checked_before_the_body(owner_key, body):
    """Without the key, even a malformed body is the route that isn't there.

    Validated first, the body would answer 422, and say the route exists on a
    deployment where it is meant to look absent.
    """
    with TestClient(_owner_route_app()) as client:
        response = client.post("/auth/desktop/owner", json=body)
    assert response.status_code == 404, response.text


@pytest.mark.asyncio
async def test_the_key_completes_the_request_for_the_owner(owner_key):
    owner = uuid4()
    store = _Store()

    completed = await complete_desktop_owner_request(
        DesktopOwnerRequest(request_id=REQUEST_ID), store, _owner(owner)
    )

    assert completed.status == "complete"
    assert store.completed == [(REQUEST_ID, owner)]


@pytest.mark.asyncio
async def test_no_owner_to_sign_in_is_a_409(owner_key):
    async def none_available():
        raise MacOwnerUnavailable()

    with pytest.raises(HTTPException) as exc:
        await complete_desktop_owner_request(
            DesktopOwnerRequest(request_id=REQUEST_ID),
            _Store(),
            none_available,
        )
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_an_expired_request_is_a_404(owner_key):
    with pytest.raises(HTTPException) as exc:
        await complete_desktop_owner_request(
            DesktopOwnerRequest(request_id=REQUEST_ID),
            _Store(DesktopAuthRequestNotFound()),
            _owner(uuid4()),
        )
    assert exc.value.status_code == 404


# ── who the owner is ─────────────────────────────────────────────────


@asynccontextmanager
async def _lease(_key):
    async def held():
        return None

    yield SimpleNamespace(require_ownership=held)


class _Gate:
    def __init__(self):
        self.admitted: list[str] = []

    async def admit(self, email):
        self.admitted.append(email)


async def _nobody():
    return None


async def _no_orphan(_email) -> UUID | None:
    return None


def _no_accounts(gate: _Gate, make_account, adopt_orphaned_login=_no_orphan):
    """`ensure_mac_owner`'s collaborators for an installation with no accounts."""
    return {
        "existing_owner": _nobody,
        "lease": _lease,
        "signup_gate": lambda: gate,
        "make_account": make_account,
        "adopt_orphaned_login": adopt_orphaned_login,
    }


async def _must_not_make_account(*_args):
    raise AssertionError("an owner account was made beside an existing one")


@pytest.mark.asyncio
async def test_an_installation_with_an_account_signs_in_its_oldest():
    oldest = uuid4()

    async def first():
        return oldest

    assert (
        await ensure_mac_owner(
            existing_owner=first, make_account=_must_not_make_account
        )
        == oldest
    )


@pytest.mark.asyncio
async def test_an_installation_whose_first_account_is_gone_makes_no_owner():
    """The lookup refuses when only teammates' accounts are left: no owner is
    made beside them, and none of theirs is opened."""

    async def refused():
        raise MacOwnerUnavailable()

    with pytest.raises(MacOwnerUnavailable):
        await ensure_mac_owner(
            existing_owner=refused, make_account=_must_not_make_account
        )


@pytest.mark.asyncio
async def test_a_new_installation_makes_its_owner_through_the_signup_gate():
    made = uuid4()
    calls: list[tuple[str, str]] = []

    async def make_account(email, password):
        calls.append((email, password))
        return made

    gate = _Gate()
    assert await ensure_mac_owner(**_no_accounts(gate, make_account)) == made
    assert gate.admitted == [MAC_OWNER_EMAIL]
    [(email, password)] = calls
    assert email == MAC_OWNER_EMAIL
    # Thrown away: long, and different every time.
    assert len(password) >= 48


@pytest.mark.asyncio
async def test_a_stand_in_held_by_a_removed_account_is_not_revived():
    async def taken(*_args):
        return None

    with pytest.raises(MacOwnerUnavailable):
        await ensure_mac_owner(**_no_accounts(_Gate(), taken))


@pytest.mark.asyncio
async def test_a_login_left_without_its_account_becomes_the_owner():
    """A sign-up whose account row never saved left the stand-in taken.

    Nobody can recover a stand-in by email, so without this the owner could
    never be signed in on that installation again. The login is kept and its
    account written -- never removed, which could take one whose sign-up is
    still committing.
    """
    orphan = uuid4()
    attempts: list[str] = []
    adopted: list[str] = []

    async def taken(email, _password) -> UUID | None:
        attempts.append(email)
        return None

    async def adopt(email):
        adopted.append(email)
        return orphan

    assert await ensure_mac_owner(**_no_accounts(_Gate(), taken, adopt)) == orphan
    assert adopted == [MAC_OWNER_EMAIL]
    # No second sign-up: the login that exists is the owner's.
    assert attempts == [MAC_OWNER_EMAIL]


@pytest.mark.asyncio
async def test_a_sign_up_that_loses_to_an_adoption_finds_the_adopted_owner():
    """Two commit orders, one outcome.

    The adoption wrote the owner's row first, so this sign-up's own insert was
    refused. It is not a failure: the owner exists, and is the answer.
    """
    adopted = uuid4()
    looked = 0

    async def oldest():
        nonlocal looked
        looked += 1
        # Nobody before the lease, nor under it; then the adoption's row.
        return None if looked <= 2 else adopted

    async def lost(*_args) -> UUID | None:
        return None

    accounts = _no_accounts(_Gate(), lost, _must_not_adopt)
    accounts["existing_owner"] = oldest
    assert await ensure_mac_owner(**accounts) == adopted


async def _must_not_adopt(_email) -> UUID | None:
    raise AssertionError("the owner was there to find; nothing to adopt")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "refusal",
    [IntegrityError("insert", {}, Exception("users_pkey")), UserConflictError("taken")],
)
async def test_an_insert_refused_under_the_sign_up_is_the_address_taken(refusal):
    """The override raises when its row lost the race; the owner's sign-up
    reads that as taken, so the flow goes on to find the account."""

    async def refused(*_args):
        raise refusal

    assert await _sign_up(MAC_OWNER_EMAIL, "pw", create=refused) is None


@pytest.mark.asyncio
async def test_nothing_to_adopt_leaves_the_owner_unavailable():
    attempts: list[str] = []

    async def taken(email, _password) -> UUID | None:
        attempts.append(email)
        return None

    with pytest.raises(MacOwnerUnavailable):
        await ensure_mac_owner(**_no_accounts(_Gate(), taken))
    # Tried once: a real account holds the address, and it is not revived.
    assert attempts == [MAC_OWNER_EMAIL]


# ── the stand-in address ─────────────────────────────────────────────


def test_the_stand_in_is_undeliverable_and_names_no_organization():
    assert MAC_OWNER_EMAIL.endswith("@" + MAC_OWNER_EMAIL_DOMAIN)
    assert is_undeliverable(MAC_OWNER_EMAIL)
    assert is_undeliverable(MAC_OWNER_EMAIL.upper())
    assert not is_undeliverable("owner@example.com")
    assert not is_undeliverable(MAC_OWNER_EMAIL_DOMAIN)
    assert MAC_OWNER_EMAIL_DOMAIN in PUBLIC_EMAIL_PROVIDER_DOMAINS
    assert work_domain_from_email(MAC_OWNER_EMAIL) is None


def _outbox_sender(outbox: Path) -> EmailSender:
    """A sender that writes each message it sends into `outbox`."""
    return EmailSender(
        smtp_host="smtp.invalid",
        smtp_port=465,
        smtp_user="u",
        smtp_password="p",
        from_email="lemma@example.com",
        transport="filesystem",
        output_dir=str(outbox),
    )


def _sent(outbox: Path) -> list[Path]:
    return sorted(outbox.iterdir()) if outbox.exists() else []


@pytest.mark.asyncio
async def test_mail_to_the_stand_in_is_never_sent(tmp_path):
    outbox = tmp_path / "outbox"
    sender = _outbox_sender(outbox)

    assert await sender.send_email(MAC_OWNER_EMAIL, "Hi", "<p>Hi</p>") is False
    with pytest.raises(EmailDeliveryError):
        await sender.send_email(
            MAC_OWNER_EMAIL, "Hi", "<p>Hi</p>", raise_on_failure=True
        )
    assert _sent(outbox) == []

    # The same sender does deliver to a real address, so the empty outbox
    # above is the stand-in being skipped, not a sender that sends nothing.
    assert await sender.send_email("someone@example.com", "Hi", "<p>Hi</p>") is True
    assert len(_sent(outbox)) == 1
