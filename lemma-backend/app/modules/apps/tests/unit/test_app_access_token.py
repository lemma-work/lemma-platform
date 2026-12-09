"""App access tokens are bound to their purpose, their origin and their expiry."""

import base64
import json
from dataclasses import replace
from uuid import uuid4

import pytest

from app.core.authorization.delegation import (
    DELEGATION_VERSION,
    DelegationClaims,
    WorkloadPrincipalType,
)
from app.core.crypto import get_secret_signer
from app.modules.apps.services.app_access import (
    AGENT_COOKIE_TTL_SECONDS,
    COOKIE_TTL_SECONDS,
    AppAccessClaims,
    AppAccessPurpose,
    mint_app_access_token,
    verify_app_access_token,
)

pytestmark = pytest.mark.unit

ORIGIN = "https://desk.apps.example.test"
NOW = 1_800_000_000


def _claims(**changes) -> AppAccessClaims:
    claims = AppAccessClaims(
        user_id=uuid4(),
        app_id=uuid4(),
        origin=ORIGIN,
        session_handle="handle-1",
        expires_at=NOW + 60,
    )
    return replace(claims, **changes)


def _verify(token, *, purpose=AppAccessPurpose.TICKET, origin=ORIGIN, now=NOW):
    return verify_app_access_token(token, purpose=purpose, origin=origin, now=now)


def test_round_trip_returns_the_signed_claims():
    claims = _claims()
    token = mint_app_access_token(AppAccessPurpose.TICKET, claims)

    assert _verify(token) == claims


@pytest.mark.parametrize("purpose", list(AppAccessPurpose))
def test_a_token_is_refused_for_the_other_purpose(purpose):
    other = next(p for p in AppAccessPurpose if p is not purpose)
    token = mint_app_access_token(purpose, _claims())

    assert _verify(token, purpose=other) is None


def test_a_token_is_refused_on_another_origin():
    token = mint_app_access_token(AppAccessPurpose.TICKET, _claims())

    assert _verify(token, origin="https://other.apps.example.test") is None
    assert _verify(token, origin="https://desk--r2.apps.example.test") is None


def test_an_expired_token_is_refused():
    token = mint_app_access_token(AppAccessPurpose.TICKET, _claims())

    assert _verify(token, now=NOW + 59) is not None
    assert _verify(token, now=NOW + 60) is None


def test_a_changed_payload_is_refused():
    token = mint_app_access_token(AppAccessPurpose.TICKET, _claims())
    forged = mint_app_access_token(AppAccessPurpose.TICKET, _claims(app_id=uuid4()))
    # The forged payload with the original signature.
    spliced = forged.split(".", 1)[0] + "." + token.split(".", 1)[1]

    assert _verify(spliced) is None


@pytest.mark.parametrize(
    "token", [None, "", "no-dots", "!!!.k.s", "e30.kid.sig", "W10.kid.sig"]
)
def test_malformed_tokens_are_refused(token):
    assert _verify(token) is None


def test_a_connection_id_is_signed_in_with_the_rest():
    """An app opened inside an AI tool carries the connection it came through,
    so its access ends when that connection does."""
    claims = _claims(grant_id=uuid4())
    token = mint_app_access_token(AppAccessPurpose.TICKET, claims)

    assert _verify(token) == claims


def test_a_token_without_a_connection_still_verifies():
    """Cookies issued before connections existed keep working, as no one's."""
    claims = _claims()
    assert claims.grant_id is None
    assert (
        _verify(
            mint_app_access_token(AppAccessPurpose.COOKIE, claims),
            purpose=AppAccessPurpose.COOKIE,
        )
        == claims
    )


def _delegation(**changes) -> DelegationClaims:
    return DelegationClaims(
        actor_type=WorkloadPrincipalType.AGENT,
        actor_id=uuid4(),
        actor_name="builder",
        pod_id=uuid4(),
        session_id="run-1",
        invoked_by_user_id=uuid4(),
        delegation_version=DELEGATION_VERSION,
        **changes,
    )


def test_an_agents_delegation_is_signed_in_with_the_rest():
    """An agent's cookie names the agent, so every check of it is the agent's."""
    claims = _claims(delegation=_delegation(scope=["app.read"]))
    token = mint_app_access_token(AppAccessPurpose.COOKIE, claims)

    assert _verify(token, purpose=AppAccessPurpose.COOKIE) == claims


def test_an_agents_cookie_is_short_lived_and_a_persons_is_not():
    assert _claims(delegation=_delegation()).cookie_ttl_seconds == (
        AGENT_COOKIE_TTL_SECONDS
    )
    assert _claims().cookie_ttl_seconds == COOKIE_TTL_SECONDS
    assert AGENT_COOKIE_TTL_SECONDS < COOKIE_TTL_SECONDS


def test_a_signed_but_malformed_delegation_is_refused():
    """Validation failures are a bad token, not a server error."""
    claims = _claims(delegation=_delegation())
    token = mint_app_access_token(AppAccessPurpose.TICKET, claims)
    payload = json.loads(base64.urlsafe_b64decode(token.split(".")[0] + "=="))
    payload["d"]["actor_type"] = "ROBOT"
    raw = json.dumps(payload, separators=(",", ":")).encode()
    resigned = (
        base64.urlsafe_b64encode(raw).decode().rstrip("=")
        + "."
        + get_secret_signer().sign(AppAccessPurpose.TICKET.value, raw)
    )

    assert _verify(resigned) is None
