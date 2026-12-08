"""The embedded auth core's pure parts: keys, tokens, passwords, routing, schema.

Its behaviour against the SDK is held by the e2e suite, run both ways
(`test_auth_core_contract_e2e.py`); these pin what that suite cannot see.
"""

from __future__ import annotations

import asyncio
import json

import jwt
import pytest

from app.core.infrastructure.db.base import Base
from app.modules.identity.infrastructure.authcore.app import split_tenant
from app.modules.identity.infrastructure.authcore.crypto import (
    CoreKeys,
    b64u,
    b64u_decode,
    hash_password,
    refresh_hash2,
    verify_password,
)
from app.modules.identity.infrastructure.authcore.models import SCHEMA, AuthCoreBase

SECRET = "x" * 40


def test_a_short_secret_is_refused():
    with pytest.raises(ValueError):
        CoreKeys("too-short")


def test_every_process_derives_the_same_keys_from_one_secret():
    first, second = CoreKeys(SECRET), CoreKeys(SECRET)

    assert first.public_jwk == second.public_jwk
    assert first.lookup_hash("token") == second.lookup_hash("token")
    assert CoreKeys("y" * 40).kid != first.kid


def test_the_key_id_says_dynamic_as_the_sdk_requires():
    # The SDK refuses a token whose kid kind disagrees with
    # use_dynamic_access_token_signing_key, which Lemma leaves at True.
    assert CoreKeys(SECRET).kid.startswith("d-")


def test_a_signed_access_token_verifies_against_the_published_key():
    keys = CoreKeys(SECRET)
    token = jwt.encode(
        {"sub": "u"}, keys.signing_key, algorithm="ES256", headers={"kid": keys.kid}
    )

    decoded = jwt.decode(token, keys.verification_key.key, algorithms=["ES256"])

    assert decoded["sub"] == "u"


def test_a_refresh_token_round_trips_its_claims():
    keys = CoreKeys(SECRET)
    token = keys.mint_refresh_token("handle-1", "parent-hash", "public")

    claims = keys.parse_refresh_token(token)

    assert claims is not None
    assert (claims.handle, claims.parent_hash2, claims.tenant_id) == (
        "handle-1",
        "parent-hash",
        "public",
    )


def test_a_refresh_token_claiming_another_parent_is_refused():
    """The parent's hash2 is derivable from any access token, so it must be MAC'd."""
    keys = CoreKeys(SECRET)
    body, _, mac = keys.mint_refresh_token("handle-1", None, "public").partition(".")
    claims = json.loads(b64u_decode(body))
    claims["p"] = refresh_hash2("someone-elses-token")
    forged = f"{b64u(json.dumps(claims).encode())}.{mac}"

    assert keys.parse_refresh_token(forged) is None


def test_a_refresh_token_from_another_installation_is_refused():
    token = CoreKeys("y" * 40).mint_refresh_token("handle-1", None, "public")

    assert CoreKeys(SECRET).parse_refresh_token(token) is None


@pytest.mark.parametrize("garbage", ["", "no-dot", "a.b", "...."])
def test_a_malformed_refresh_token_is_refused(garbage):
    assert CoreKeys(SECRET).parse_refresh_token(garbage) is None


def test_a_password_verifies_and_a_wrong_one_does_not():
    stored = hash_password("correct horse")

    assert stored.startswith("$scrypt$")
    assert verify_password("correct horse", stored) is True
    assert verify_password("wrong horse", stored) is False


@pytest.mark.parametrize(
    "stored", [None, "", "$2a$10$bcrypt-is-not-read-here", "$scrypt$junk"]
)
def test_an_unusable_stored_hash_never_verifies(stored):
    assert verify_password("anything", stored) is False


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/public/recipe/signup", ("public", "/recipe/signup")),
        ("/recipe/session/refresh", ("public", "/recipe/session/refresh")),
        ("/public/users/count", ("public", "/users/count")),
        ("/user/id", ("public", "/user/id")),
        ("/acme/recipe/signin", ("acme", "/recipe/signin")),
    ],
)
def test_tenant_prefixes_are_split_off_core_paths(path, expected):
    assert split_tenant(path) == expected


def test_the_core_tables_stay_out_of_the_application_schema():
    """Alembic and the e2e template read `Base.metadata`; the core owns its own."""
    core_tables = set(AuthCoreBase.metadata.tables)

    assert core_tables
    assert all(name.startswith(f"{SCHEMA}.") for name in core_tables)
    assert not core_tables & set(Base.metadata.tables)


class _StuckCoreApp:
    """A real `EmbeddedCoreApp`, through its constructor, whose one route never answers.

    The whole request path runs -- body parsing, route lookup, schema
    preparation -- and only the handler, passed in through the constructor's
    own seam, stalls. No database: the schema step is the seam's no-op.
    """

    def __init__(self) -> None:
        from app.modules.identity.infrastructure.authcore.app import EmbeddedCoreApp
        from app.modules.identity.infrastructure.authcore.context import CoreContext

        self.started = asyncio.Event()
        self.cancelled = False
        self.schema_prepared = False
        self.sent: list[dict] = []
        ctx = CoreContext(
            keys=CoreKeys(SECRET),
            session_maker=None,  # type: ignore[arg-type] - never queried
            access_token_validity_ms=3_600_000,
            refresh_token_validity_ms=86_400_000,
        )
        self.app = EmbeddedCoreApp(
            ctx,
            routes={("POST", "/recipe/signin"): self._stall},
            prepare_schema=self._prepare_schema,
        )

    async def _prepare_schema(self, _session_maker) -> None:
        self.schema_prepared = True

    async def _stall(self, _ctx, _tenant, _data, _rid):
        self.started.set()
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            self.cancelled = True
            raise

    async def call(self) -> None:
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/recipe/signin",
            "headers": [],
            "query_string": b"",
        }

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            self.sent.append(message)

        await self.app(scope, receive, send)


async def test_a_core_request_past_its_deadline_fails_as_a_timeout(monkeypatch):
    """The ASGI transport ignores the querier's 30 s; the app enforces it."""
    from app.modules.identity.infrastructure.authcore import app as core_app

    monkeypatch.setattr(core_app, "REQUEST_DEADLINE_SECONDS", 0.05)
    stuck = _StuckCoreApp()

    with pytest.raises(TimeoutError):
        await stuck.call()

    assert stuck.schema_prepared  # the real request path ran up to the handler
    assert stuck.cancelled  # the handler was stopped, not left running
    assert stuck.sent == []  # and nothing half-answered


async def test_cancelling_a_core_request_cancels_its_handler():
    stuck = _StuckCoreApp()
    task = asyncio.create_task(stuck.call())
    await stuck.started.wait()

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert stuck.cancelled
    assert stuck.sent == []


@pytest.mark.parametrize("token", ["é.x", "abc.é", "ünïcode"])
def test_a_non_ascii_refresh_token_is_refused_not_raised(token):
    assert CoreKeys(SECRET).parse_refresh_token(token) is None


@pytest.mark.parametrize("body", [b"not json", b"[1, 2]", b'"a string"'])
async def test_a_body_that_is_not_a_json_object_is_refused(body):
    """Read as `{}` it would let `/user/remove` answer OK having removed nothing."""
    from httpx import ASGITransport, AsyncClient

    from app.modules.identity.infrastructure.authcore.app import EmbeddedCoreApp
    from app.modules.identity.infrastructure.authcore.context import CoreContext

    ctx = CoreContext(
        keys=CoreKeys(SECRET),
        session_maker=None,  # type: ignore[arg-type] - refused before any query
        access_token_validity_ms=3_600_000,
        refresh_token_validity_ms=86_400_000,
    )
    async with AsyncClient(
        transport=ASGITransport(app=EmbeddedCoreApp(ctx)), base_url="http://core"
    ) as client:
        answer = await client.post("/user/remove", content=body)

    assert answer.status_code == 400


def test_embedded_key_routing_resets_to_the_sdk_lookup():
    from supertokens_python.recipe.session import jwks

    from app.modules.identity.infrastructure.supertokens_auth import jwks_guard

    jwks_guard.reset_jwks_guard_for_test()
    sdk_lookup = jwks.get_latest_keys
    jwks_guard.install_jwks_guard()
    try:
        jwks_guard.route_jwks_to_embedded_core(lambda _config, _kid=None: ["k"])
        assert jwks.get_latest_keys(None, "any") == ["k"]
    finally:
        jwks_guard.reset_jwks_guard_for_test()

    assert jwks.get_latest_keys is sdk_lookup
    assert jwks_guard._key_source is None


def test_an_access_token_never_outlives_its_session():
    from app.modules.identity.infrastructure.authcore.context import CoreContext
    from app.modules.identity.infrastructure.authcore.models import AuthCoreSession
    from app.modules.identity.infrastructure.authcore.sessions import _access_token

    keys = CoreKeys(SECRET)
    ctx = CoreContext(
        keys=keys,
        session_maker=None,  # type: ignore[arg-type] - no query here
        access_token_validity_ms=7_200_000,  # longer than the session has left
        refresh_token_validity_ms=3_600_000,
        clock=lambda: 1_000.0,
    )
    row = AuthCoreSession(
        handle="h",
        user_id="u",
        tenant_id="public",
        refresh_hash2="x",
        user_data_in_jwt={},
        user_data_in_database={},
        created_at=1_000_000,
        expires_at=1_000_000 + 600_000,  # ten minutes left
    )

    issued = _access_token(ctx, row, refresh_token_hash1="r")

    assert issued["expiry"] == row.expires_at
    claims = jwt.decode(
        issued["token"],
        keys.verification_key.key,
        algorithms=["ES256"],
        options={"verify_exp": False},
    )
    assert claims["exp"] * 1000 == row.expires_at


def test_changing_the_key_source_forgets_kids_the_old_one_did_not_know():
    from app.modules.identity.infrastructure.supertokens_auth import jwks_guard

    jwks_guard.reset_jwks_guard_for_test()
    jwks_guard.install_jwks_guard()
    try:
        jwks_guard.route_jwks_to_embedded_core(lambda _config, _kid=None: ["k"])
        jwks_guard._unknown_kids["network-kid"] = float("inf")

        jwks_guard.route_jwks_to_network()

        assert "network-kid" not in jwks_guard._unknown_kids
    finally:
        jwks_guard.reset_jwks_guard_for_test()
