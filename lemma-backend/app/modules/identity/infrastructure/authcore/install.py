"""Point SuperTokens' SDK at the embedded core, when ``AUTH_CORE=embedded``.

Two seams, both already ours:

* the querier's HTTP client (`supertokens_auth/querier_client.py`) gets an
  in-process ASGI transport to `EmbeddedCoreApp`, so every core call is a
  function call behind an HTTP-shaped interface;
* the JWKS lookup (`supertokens_auth/jwks_guard.py`) answers from the derived
  public key, so verifying an access token fetches nothing.

The SDK, every recipe override and every client above it run exactly as they
do against SuperTokens Core.
"""

from __future__ import annotations

from jwt import PyJWK

from app.core.infrastructure.db.session import async_session_maker
from app.modules.identity.config import IdentitySettings, identity_settings
from app.modules.identity.infrastructure.authcore.app import EmbeddedCoreApp
from app.modules.identity.infrastructure.authcore.context import CoreContext
from app.modules.identity.infrastructure.authcore.crypto import CoreKeys
from app.modules.identity.infrastructure.supertokens_auth.jwks_guard import (
    route_jwks_to_embedded_core,
)
from app.modules.identity.infrastructure.supertokens_auth.querier_client import (
    route_querier_to_in_process_core,
)


def build_core_context(settings: IdentitySettings = identity_settings) -> CoreContext:
    secret = settings.auth_core_secret
    if secret is None:
        raise RuntimeError("AUTH_CORE=embedded needs AUTH_CORE_SECRET")
    return CoreContext(
        keys=CoreKeys(secret.get_secret_value()),
        session_maker=async_session_maker,
        access_token_validity_ms=settings.auth_core_access_token_validity_seconds
        * 1000,
        refresh_token_validity_ms=settings.auth_core_refresh_token_validity_seconds
        * 1000,
    )


def install_embedded_core(ctx: CoreContext | None = None) -> CoreContext:
    """Route the SDK to the embedded core. Call after the JWKS guard is installed."""
    ctx = ctx or build_core_context()
    key = ctx.keys.verification_key

    def keys_for(_config: object, kid: str | None = None) -> list[PyJWK]:
        if kid is None or kid == key.key_id:
            return [key]
        raise Exception("No matching JWKS found")  # get_latest_keys' own contract

    route_querier_to_in_process_core(EmbeddedCoreApp(ctx))
    route_jwks_to_embedded_core(keys_for)
    return ctx
