"""The embedded core's HTTP surface: the part of CDI 5.4 Lemma's recipes call.

`supertokens_python`'s querier is the only client. It reaches this app through
an in-process ASGI transport (`install.py`), so nothing listens on a port.

The table below is the whole surface. Anything else -- account linking, the
dashboard, multitenancy administration, third-party sign-in -- answers
**404**, which the querier raises as an
error. That is deliberate: those recipes are not initialised when the core is
embedded, and if one is reached anyway the caller should fail loudly rather
than get an empty success.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from functools import partial

from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.types import Receive, Scope, Send

from app.core.log.log import get_logger
from app.modules.identity.infrastructure.authcore import (
    logins,
    metadata,
    passwordless,
    sessions,
    verification,
)
from app.modules.identity.infrastructure.authcore.context import (
    CoreContext,
    CoreJson,
    CoreRequestError,
    CoreResponse,
    reject_unsupported_tenant,
)
from app.modules.identity.infrastructure.authcore.schema import ensure_schema

logger = get_logger(__name__)

#: The only CDI version this core speaks. A `supertokens-python` upgrade that
#: needs a newer one fails at the handshake, not halfway through a sign-in.
CDI_VERSION = "5.4"

#: The querier's own client timeout (`AsyncClient(timeout=30.0)`).
REQUEST_DEADLINE_SECONDS = 30.0

_Handler = Callable[[CoreContext, str, CoreJson, str], Awaitable[CoreResponse]]


def _plain(fn: Callable[..., Awaitable[CoreResponse]]) -> _Handler:
    """A handler of (ctx, data)."""
    return lambda ctx, _tenant, data, _rid: fn(ctx, data)


def _tenanted(fn: Callable[..., Awaitable[CoreResponse]]) -> _Handler:
    """A handler of (ctx, tenant_id, data)."""
    return lambda ctx, tenant, data, _rid: fn(ctx, tenant, data)


async def _tenant_config(
    ctx: CoreContext, tenant_id: str, _data: CoreJson
) -> CoreResponse:
    # `firstFactors: null` means "every recipe the SDK initialised", which the
    # SDK then narrows to the ones it has. An empty list would disable them all.
    reject_unsupported_tenant(tenant_id)
    return {
        "status": "OK",
        "tenantId": tenant_id,
        "thirdParty": {"providers": []},
        "firstFactors": None,
        "requiredSecondaryFactors": None,
        "coreConfig": {},
    }


async def _update_user(
    ctx: CoreContext, _tenant: str, data: CoreJson, rid: str
) -> CoreResponse:
    if rid not in (logins.EMAILPASSWORD, logins.PASSWORDLESS):
        raise CoreRequestError(
            "PUT /recipe/user needs an emailpassword or passwordless rid"
        )
    return await logins.update_login(ctx, rid, data)


_ROUTES: dict[tuple[str, str], _Handler] = {
    ("POST", "/recipe/session"): _tenanted(sessions.create),
    ("GET", "/recipe/session"): _plain(sessions.information),
    ("POST", "/recipe/session/refresh"): _plain(sessions.refresh),
    ("POST", "/recipe/session/verify"): _plain(sessions.verify),
    ("POST", "/recipe/session/regenerate"): _plain(sessions.regenerate),
    ("POST", "/recipe/session/remove"): _plain(sessions.remove),
    ("GET", "/recipe/session/user"): _plain(sessions.handles_for_user),
    ("PUT", "/recipe/session/data"): _plain(
        partial(
            sessions.update_data,
            column="user_data_in_database",
            field="userDataInDatabase",
        )
    ),
    ("PUT", "/recipe/jwt/data"): _plain(
        partial(sessions.update_data, column="user_data_in_jwt", field="userDataInJWT")
    ),
    ("POST", "/recipe/signup"): _tenanted(logins.sign_up),
    ("POST", "/recipe/signin"): _tenanted(logins.sign_in),
    ("POST", "/recipe/user/password/reset/token"): _tenanted(logins.create_reset_token),
    ("POST", "/recipe/user/password/reset/token/consume"): _tenanted(
        logins.consume_reset_token
    ),
    ("PUT", "/recipe/user"): _update_user,
    ("GET", "/user/id"): _plain(logins.get_user),
    ("POST", "/user/remove"): _plain(logins.remove_user),
    ("GET", "/users/by-accountinfo"): _tenanted(logins.users_by_account_info),
    ("GET", "/users/count"): lambda ctx, tenant, _data, _rid: logins.count_users(
        ctx, tenant
    ),
    ("POST", "/recipe/signinup/code"): _tenanted(passwordless.create_code),
    ("POST", "/recipe/signinup/code/check"): _tenanted(passwordless.check_code),
    ("POST", "/recipe/signinup/code/consume"): _tenanted(passwordless.consume_code),
    ("POST", "/recipe/signinup/code/remove"): _tenanted(passwordless.remove_code),
    ("POST", "/recipe/signinup/codes/remove"): _tenanted(passwordless.remove_codes),
    ("GET", "/recipe/multitenancy/tenant/v2"): _tenanted(_tenant_config),
    ("POST", "/recipe/user/email/verify/token"): _tenanted(verification.create_token),
    ("POST", "/recipe/user/email/verify"): _tenanted(verification.verify),
    ("GET", "/recipe/user/email/verify"): _plain(verification.is_verified),
    ("POST", "/recipe/user/email/verify/token/remove"): _tenanted(
        verification.remove_tokens
    ),
    ("POST", "/recipe/user/email/verify/remove"): _plain(verification.unverify),
    ("GET", "/recipe/user/metadata"): _plain(metadata.get_metadata),
    ("PUT", "/recipe/user/metadata"): _plain(metadata.update_metadata),
    ("POST", "/recipe/user/metadata/remove"): _plain(metadata.remove_metadata),
}


def split_tenant(path: str) -> tuple[str, str]:
    """``/public/recipe/signup`` -> (``public``, ``/recipe/signup``).

    The SDK prefixes tenant-scoped paths with the tenant id and leaves the rest
    bare; every route above is matched without the prefix.
    """
    head, _, rest = path.lstrip("/").partition("/")
    if rest and head not in ("recipe", "user", "users", ".well-known"):
        return head, "/" + rest
    return "public", path


class EmbeddedCoreApp:
    def __init__(
        self,
        ctx: CoreContext,
        *,
        routes: Mapping[tuple[str, str], _Handler] | None = None,
        prepare_schema: Callable[
            [async_sessionmaker[AsyncSession]], Awaitable[None]
        ] = ensure_schema,
    ) -> None:
        """``routes`` and ``prepare_schema`` default to the real ones; a test
        passes its own to drive the request path without a database."""
        self._ctx = ctx
        self._routes = _ROUTES if routes is None else routes
        self._prepare_schema = prepare_schema
        self._schema_ready = False

    async def _ensure_schema(self) -> None:
        """Create or upgrade the core's own schema once per process (`schema.py`).

        No in-process lock: `ensure_schema` serialises on a Postgres advisory
        lock and is idempotent, so two first requests racing here both run it
        harmlessly -- and an asyncio lock would bind to whichever event loop
        first contended for it.
        """
        if not self._schema_ready:
            await self._prepare_schema(self._ctx.session_maker)
            self._schema_ready = True

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope, receive)
        # httpx's ASGI transport does not enforce the client's timeout, so the
        # querier's 30 s is enforced here: past it the call fails as a network
        # timeout would, rather than waiting on a lock without end.
        async with asyncio.timeout(REQUEST_DEADLINE_SECONDS):
            response = await self._respond(request)
        await response(scope, receive, send)

    async def _respond(self, request: Request) -> Response:
        path = request.url.path.rstrip("/") or "/"
        if path == "/apiversion":
            return JSONResponse({"versions": [CDI_VERSION]})
        if path == "/hello":
            return PlainTextResponse("Hello\n")
        if path == "/.well-known/jwks.json":
            return JSONResponse({"keys": [self._ctx.keys.public_jwk]})
        tenant_id, route = split_tenant(path)
        handler = self._routes.get((request.method, route))
        if handler is None:
            logger.warning(
                "identity.authcore.unsupported_path.degraded",
                method=request.method,
                route=route,
            )
            return PlainTextResponse("Not supported by the embedded auth core", 404)
        try:
            data = await _request_data(request)
            await self._ensure_schema()
            body = await handler(
                self._ctx, tenant_id, data, request.headers.get("rid", "")
            )
        except KeyError as missing:
            # A required field the request did not carry: refused, not a 500.
            refused = CoreRequestError(f"Missing field {missing}")
            logger.warning(
                "identity.authcore.request_refused.degraded",
                method=request.method,
                route=route,
                reason=str(refused),
            )
            return PlainTextResponse(str(refused), 400)
        except CoreRequestError as refused:
            logger.warning(
                "identity.authcore.request_refused.degraded",
                method=request.method,
                route=route,
                reason=str(refused),
            )
            return PlainTextResponse(str(refused), 400)
        return JSONResponse(body)


async def _request_data(request: Request) -> CoreJson:
    if request.method == "GET":
        return dict(request.query_params)
    # The only client is the SDK's querier in this process, whose request
    # bodies are a handful of fields: an email, a token, a session handle.
    if not await request.body():  # memory: bounded SDK-built core request
        return {}
    # A body that does not parse to an object is refused. Read as `{}`, it
    # would let `/user/remove` answer OK having removed nothing.
    try:
        data = await request.json()
    except ValueError as malformed:
        raise CoreRequestError("The request body is not JSON") from malformed
    if not isinstance(data, dict):
        raise CoreRequestError("The request body is not a JSON object")
    return data
