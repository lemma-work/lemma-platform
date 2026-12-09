"""Sessions, as SuperTokens Core keeps them (CDI 5.4 ``/recipe/session*``).

The rotation scheme is the core's, because the SDK's verification logic depends
on it:

* A session row stores ``hash2`` of its *current* refresh token.
* ``refresh`` with the current token mints a **child**: a new refresh token
  that names the current one as its parent, and an access token carrying
  ``parentRefreshTokenHash1``. The row is not changed yet, so a client that
  lost the response can refresh with the same token again.
* The child is **promoted** -- the row moves to it -- the first time it is
  used: on ``refresh`` with the child, or on ``verify`` of an access token that
  still carries a parent hash (the SDK sends exactly those to the core).
* Any other refresh token for the handle is a replay of a superseded token:
  ``TOKEN_THEFT_DETECTED``.

Access tokens are verified by the SDK itself against `CoreKeys.public_jwk`;
``verify`` is reached only for promotion.
"""

from __future__ import annotations

import uuid

import jwt
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.infrastructure.authcore.context import (
    CoreContext,
    CoreJson,
    CoreRequestError,
    CoreResponse,
    reject_unsupported_tenant,
)
from app.modules.identity.infrastructure.authcore.crypto import (
    refresh_hash1,
    refresh_hash2,
    sha256_hex,
)
from app.modules.identity.infrastructure.authcore.models import AuthCoreSession

_HANDLES_PAGE = 500

_UNAUTHORISED: CoreResponse = {
    "status": "UNAUTHORISED",
    "message": "Session does not exist or has expired",
}


def _reject_anti_csrf(body: CoreJson) -> None:
    # Lemma's cookies are SameSite, so the SDK resolves anti-CSRF to NONE and
    # never asks for a token. Minting one we then could not check on refresh
    # would be worse than refusing.
    if body.get("enableAntiCsrf"):
        raise CoreRequestError(
            "Anti-CSRF tokens are not supported by the embedded core"
        )


def _session_json(row: AuthCoreSession) -> CoreResponse:
    return {
        "handle": row.handle,
        "userId": row.user_id,
        "recipeUserId": row.user_id,
        "userDataInJWT": row.user_data_in_jwt,
        "tenantId": row.tenant_id,
    }


def _token_json(token: str, expiry: int, created: int) -> CoreResponse:
    return {"token": token, "expiry": expiry, "createdTime": created}


def _access_token(
    ctx: CoreContext,
    row: AuthCoreSession,
    *,
    refresh_token_hash1: str,
    parent_hash1: str | None = None,
    issued_at_s: int | None = None,
    expires_at_s: int | None = None,
) -> CoreResponse:
    iat = issued_at_s if issued_at_s is not None else ctx.now_ms() // 1000
    exp = (
        expires_at_s
        if expires_at_s is not None
        else iat + ctx.access_token_validity_ms // 1000
    )
    # No access token outlives its session, whatever the two lifetimes are set
    # to: verification is local, so an over-long `exp` would keep working after
    # the session row has expired. With the defaults this never bites.
    exp = min(exp, row.expires_at // 1000)
    payload: CoreJson = {
        **row.user_data_in_jwt,
        "iat": iat,
        "exp": exp,
        "sub": row.user_id,
        "rsub": row.user_id,
        "tId": row.tenant_id,
        "sessionHandle": row.handle,
        "refreshTokenHash1": refresh_token_hash1,
    }
    if parent_hash1 is not None:
        payload["parentRefreshTokenHash1"] = parent_hash1
    token = jwt.encode(
        payload,
        ctx.keys.signing_key,
        algorithm="ES256",
        headers={"kid": ctx.keys.kid, "version": "5", "typ": "JWT"},
    )
    return _token_json(token, exp * 1000, iat * 1000)


def _decode(ctx: CoreContext, token: str, *, verify_exp: bool) -> CoreJson | None:
    try:
        return jwt.decode(
            token,
            ctx.keys.signing_key.public_key(),
            algorithms=["ES256"],
            options={"verify_exp": verify_exp},
        )
    except jwt.PyJWTError:
        return None


async def _live_row(
    db: AsyncSession, ctx: CoreContext, handle: str, *, lock: bool = False
) -> AuthCoreSession | None:
    query = select(AuthCoreSession).where(AuthCoreSession.handle == handle)
    if lock:
        query = query.with_for_update()
    row = await db.scalar(query)
    if row is None or row.expires_at < ctx.now_ms():
        return None
    return row


async def create(ctx: CoreContext, tenant_id: str, body: CoreJson) -> CoreResponse:
    reject_unsupported_tenant(tenant_id)
    _reject_anti_csrf(body)
    now = ctx.now_ms()
    handle = str(uuid.uuid4())
    refresh_token = ctx.keys.mint_refresh_token(handle, None, tenant_id)
    row = AuthCoreSession(
        handle=handle,
        user_id=str(body["userId"]),
        tenant_id=tenant_id,
        refresh_hash2=refresh_hash2(refresh_token),
        user_data_in_jwt=dict(body.get("userDataInJWT") or {}),
        user_data_in_database=dict(body.get("userDataInDatabase") or {}),
        created_at=now,
        expires_at=now + ctx.refresh_token_validity_ms,
    )
    async with ctx.session_maker() as db, db.begin():
        db.add(row)
    return {
        "status": "OK",
        "session": _session_json(row),
        "accessToken": _access_token(
            ctx, row, refresh_token_hash1=refresh_hash1(refresh_token)
        ),
        "refreshToken": _token_json(refresh_token, row.expires_at, now),
    }


async def refresh(ctx: CoreContext, body: CoreJson) -> CoreResponse:
    _reject_anti_csrf(body)
    presented = str(body.get("refreshToken") or "")
    claims = ctx.keys.parse_refresh_token(presented)
    if claims is None:
        return _UNAUTHORISED
    presented_hash2 = refresh_hash2(presented)
    async with ctx.session_maker() as db, db.begin():
        row = await _live_row(db, ctx, claims.handle, lock=True)
        if row is None:
            return _UNAUTHORISED
        if row.refresh_hash2 != presented_hash2:
            if claims.parent_hash2 != row.refresh_hash2:
                return {"status": "TOKEN_THEFT_DETECTED", "session": _session_json(row)}
            row.refresh_hash2 = presented_hash2  # the child's first use: promote it
        now = ctx.now_ms()
        row.expires_at = now + ctx.refresh_token_validity_ms
        child = ctx.keys.mint_refresh_token(row.handle, presented_hash2, row.tenant_id)
        return {
            "status": "OK",
            "session": _session_json(row),
            "accessToken": _access_token(
                ctx,
                row,
                refresh_token_hash1=refresh_hash1(child),
                parent_hash1=refresh_hash1(presented),
            ),
            "refreshToken": _token_json(child, row.expires_at, now),
        }


async def verify(ctx: CoreContext, body: CoreJson) -> CoreResponse:
    if body.get("doAntiCsrfCheck") and body.get("enableAntiCsrf"):
        raise CoreRequestError(
            "Anti-CSRF tokens are not supported by the embedded core"
        )
    payload = _decode(ctx, str(body.get("accessToken") or ""), verify_exp=True)
    if payload is None or not isinstance(payload.get("sessionHandle"), str):
        return {"status": "TRY_REFRESH_TOKEN", "message": "Invalid access token"}
    current_hash1 = str(payload.get("refreshTokenHash1"))
    parent_hash1 = payload.get("parentRefreshTokenHash1")
    async with ctx.session_maker() as db, db.begin():
        row = await _live_row(db, ctx, payload["sessionHandle"], lock=True)
        if row is None:
            return _UNAUTHORISED
        response: CoreResponse = {"status": "OK", "session": _session_json(row)}
        if not isinstance(parent_hash1, str):
            return response
        if row.refresh_hash2 == sha256_hex(parent_hash1):
            # Promotion is a use of the session, so it slides the expiry as a
            # refresh does; an already-promoted retry (below) does not.
            row.refresh_hash2 = sha256_hex(current_hash1)
            row.expires_at = ctx.now_ms() + ctx.refresh_token_validity_ms
        elif row.refresh_hash2 != sha256_hex(current_hash1):
            return {
                "status": "TRY_REFRESH_TOKEN",
                "message": "Refresh token superseded",
            }
        response["accessToken"] = _access_token(
            ctx, row, refresh_token_hash1=current_hash1
        )
        return response


async def regenerate(ctx: CoreContext, body: CoreJson) -> CoreResponse:
    payload = _decode(ctx, str(body.get("accessToken") or ""), verify_exp=False)
    if payload is None or not isinstance(payload.get("sessionHandle"), str):
        return _UNAUTHORISED
    async with ctx.session_maker() as db, db.begin():
        row = await _live_row(db, ctx, payload["sessionHandle"], lock=True)
        if row is None:
            return _UNAUTHORISED
        row.user_data_in_jwt = dict(body.get("userDataInJWT") or {})
        response: CoreResponse = {"status": "OK", "session": _session_json(row)}
        if int(payload.get("exp", 0)) * 1000 > ctx.now_ms():
            parent = payload.get("parentRefreshTokenHash1")
            response["accessToken"] = _access_token(
                ctx,
                row,
                refresh_token_hash1=str(payload.get("refreshTokenHash1")),
                parent_hash1=parent if isinstance(parent, str) else None,
                issued_at_s=int(payload["iat"]),
                expires_at_s=int(payload["exp"]),
            )
        return response


async def information(ctx: CoreContext, params: CoreJson) -> CoreResponse:
    async with ctx.session_maker() as db:
        row = await _live_row(db, ctx, str(params.get("sessionHandle") or ""))
    if row is None:
        return _UNAUTHORISED
    return {
        "status": "OK",
        "sessionHandle": row.handle,
        "userId": row.user_id,
        "recipeUserId": row.user_id,
        "userDataInDatabase": row.user_data_in_database,
        "userDataInJWT": row.user_data_in_jwt,
        "expiry": row.expires_at,
        "timeCreated": row.created_at,
        "tenantId": row.tenant_id,
    }


async def handles_for_user(ctx: CoreContext, params: CoreJson) -> CoreResponse:
    """Every live handle: the SDK cannot page, so this reads in pages itself."""
    user_id = str(params.get("userId") or "")
    now = ctx.now_ms()
    handles: list[str] = []
    async with ctx.session_maker() as db:
        while True:
            page = list(
                await db.scalars(
                    select(AuthCoreSession.handle)
                    .where(
                        AuthCoreSession.user_id == user_id,
                        AuthCoreSession.expires_at >= now,
                        AuthCoreSession.handle > (handles[-1] if handles else ""),
                    )
                    .order_by(AuthCoreSession.handle)
                    .limit(_HANDLES_PAGE)
                )
            )
            handles.extend(page)
            if len(page) < _HANDLES_PAGE:
                return {"status": "OK", "sessionHandles": handles}


async def remove(ctx: CoreContext, body: CoreJson) -> CoreResponse:
    query = delete(AuthCoreSession).returning(AuthCoreSession.handle)
    if "sessionHandles" in body:
        query = query.where(AuthCoreSession.handle.in_(list(body["sessionHandles"])))
    elif "userId" in body:
        query = query.where(AuthCoreSession.user_id == str(body["userId"]))
    else:
        raise CoreRequestError("Name sessionHandles or userId")
    async with ctx.session_maker() as db, db.begin():
        revoked = list(await db.scalars(query))
    return {"status": "OK", "sessionHandlesRevoked": revoked}


async def update_data(
    ctx: CoreContext, body: CoreJson, *, column: str, field: str
) -> CoreResponse:
    async with ctx.session_maker() as db, db.begin():
        row = await _live_row(db, ctx, str(body.get("sessionHandle") or ""), lock=True)
        if row is None:
            return _UNAUTHORISED
        setattr(row, column, dict(body.get(field) or {}))
    return {"status": "OK"}
