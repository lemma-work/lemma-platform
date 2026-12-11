"""Logins and users, as SuperTokens Core answers them (CDI 5.4).

Email/password (``/recipe/signup``, ``/recipe/signin``, password reset and
``PUT /recipe/user``) and the recipe-independent user lookups the SDK makes
(``/user/id``, ``/users/by-accountinfo``, ``/users/count``, ``/user/remove``).

Account linking is off, so every login is its own user and the user object
the SDK parses has exactly one login method. Whether its address is verified
comes from `verification.py`; consuming an email code verifies it, as the core
does.
"""

from __future__ import annotations

import secrets
import uuid
from collections.abc import Iterable

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.concurrency.offload import run_blocking
from app.modules.identity.infrastructure.authcore.context import (
    CoreContext,
    CoreJson,
    CoreRequestError,
    CoreResponse,
    reject_unsupported_tenant,
)
from app.modules.identity.infrastructure.authcore.crypto import (
    hash_password,
    verify_password,
)
from app.modules.identity.infrastructure.authcore.verification import verified_pairs
from app.modules.identity.infrastructure.authcore.models import (
    AuthCoreEmailVerification,
    AuthCoreEmailVerificationToken,
    AuthCoreLogin,
    AuthCorePasswordResetToken,
    AuthCoreSession,
    AuthCoreUserMetadata,
)

EMAILPASSWORD = "emailpassword"
PASSWORDLESS = "passwordless"


def user_json(login: AuthCoreLogin, *, verified: bool) -> CoreResponse:
    user_id = str(login.id)
    return {
        "id": user_id,
        "isPrimaryUser": False,
        "tenantIds": ["public"],
        "emails": [login.email],
        "phoneNumbers": [],
        "thirdParty": [],
        "webauthn": {"credentialIds": []},
        "timeJoined": login.time_joined,
        "loginMethods": [
            {
                "recipeId": login.recipe_id,
                "recipeUserId": user_id,
                "tenantIds": ["public"],
                "email": login.email,
                "timeJoined": login.time_joined,
                "verified": verified,
            }
        ],
    }


async def users_json(
    db: AsyncSession, logins: Iterable[AuthCoreLogin]
) -> list[CoreResponse]:
    logins = list(logins)
    verified = await verified_pairs(db, [(str(lg.id), lg.email) for lg in logins])
    return [
        user_json(lg, verified=(str(lg.id), lg.email.lower()) in verified)
        for lg in logins
    ]


def _ok_with_user(login: AuthCoreLogin, user: CoreResponse) -> CoreResponse:
    return {"status": "OK", "user": user, "recipeUserId": str(login.id)}


async def find_login(
    db: AsyncSession, recipe_id: str, email: str
) -> AuthCoreLogin | None:
    return await db.scalar(
        select(AuthCoreLogin).where(
            AuthCoreLogin.recipe_id == recipe_id,
            func.lower(AuthCoreLogin.email) == email.lower(),
        )
    )


async def _login_by_id(db: AsyncSession, raw_id: object) -> AuthCoreLogin | None:
    try:
        login_id = uuid.UUID(str(raw_id))
    except ValueError:
        return None
    return await db.get(AuthCoreLogin, login_id)


def new_login(
    ctx: CoreContext, recipe_id: str, email: str, password_hash: str | None
) -> AuthCoreLogin:
    return AuthCoreLogin(
        id=uuid.uuid4(),
        recipe_id=recipe_id,
        email=email,
        password_hash=password_hash,
        time_joined=ctx.now_ms(),
    )


async def sign_up(ctx: CoreContext, tenant_id: str, body: CoreJson) -> CoreResponse:
    reject_unsupported_tenant(tenant_id)
    email = str(body["email"])
    password_hash = await run_blocking(hash_password, str(body["password"]))
    login = new_login(ctx, EMAILPASSWORD, email, password_hash)
    try:
        async with ctx.session_maker() as db, db.begin():
            db.add(login)
    except IntegrityError:
        return {"status": "EMAIL_ALREADY_EXISTS_ERROR"}
    return _ok_with_user(login, user_json(login, verified=False))


async def sign_in(ctx: CoreContext, tenant_id: str, body: CoreJson) -> CoreResponse:
    reject_unsupported_tenant(tenant_id)
    async with ctx.session_maker() as db:
        login = await find_login(db, EMAILPASSWORD, str(body["email"]))
    # The ~50 ms hash runs with no pooled connection held.
    stored = login.password_hash if login is not None else None
    if not await run_blocking(verify_password, str(body["password"]), stored):
        return {"status": "WRONG_CREDENTIALS_ERROR"}
    assert login is not None  # verify_password is False for a missing hash
    async with ctx.session_maker() as db:
        (user,) = await users_json(db, [login])
    return _ok_with_user(login, user)


async def create_reset_token(
    ctx: CoreContext, tenant_id: str, body: CoreJson
) -> CoreResponse:
    reject_unsupported_tenant(tenant_id)
    token = secrets.token_urlsafe(96)
    async with ctx.session_maker() as db, db.begin():
        login = await _login_by_id(db, body.get("userId"))
        if login is None or login.recipe_id != EMAILPASSWORD:
            return {"status": "UNKNOWN_USER_ID_ERROR"}
        db.add(
            AuthCorePasswordResetToken(
                token_hash=ctx.keys.lookup_hash(token),
                user_id=login.id,
                email=str(body.get("email") or login.email),
                expires_at=ctx.now_ms() + ctx.password_reset_token_validity_ms,
            )
        )
    return {"status": "OK", "token": token}


async def consume_reset_token(
    ctx: CoreContext, tenant_id: str, body: CoreJson
) -> CoreResponse:
    """Spends the token and every other one for the same login, as the core does.

    It does not change the password: the SDK follows with ``PUT /recipe/user``.
    """
    reject_unsupported_tenant(tenant_id)
    invalid: CoreResponse = {"status": "RESET_PASSWORD_INVALID_TOKEN_ERROR"}
    token_hash = ctx.keys.lookup_hash(str(body.get("token") or ""))
    async with ctx.session_maker() as db, db.begin():
        row = await db.get(AuthCorePasswordResetToken, token_hash, with_for_update=True)
        if row is None:
            return invalid
        await db.execute(
            delete(AuthCorePasswordResetToken).where(
                AuthCorePasswordResetToken.user_id == row.user_id
            )
        )
        if row.expires_at < ctx.now_ms():
            return invalid
        return {"status": "OK", "userId": str(row.user_id), "email": row.email}


async def update_login(ctx: CoreContext, rid: str, body: CoreJson) -> CoreResponse:
    if body.get("phoneNumber") is not None or (
        rid == PASSWORDLESS and "email" in body and body["email"] is None
    ):
        raise CoreRequestError(
            "Phone-number logins are not supported by the embedded core"
        )
    password = body.get("password")
    password_hash = (
        await run_blocking(hash_password, str(password))
        if password is not None
        else None
    )
    try:
        async with ctx.session_maker() as db, db.begin():
            login = await _login_by_id(db, body.get("recipeUserId"))
            if login is None or login.recipe_id != rid:
                return {"status": "UNKNOWN_USER_ID_ERROR"}
            if body.get("email") is not None:
                login.email = str(body["email"])
            if password_hash is not None:
                login.password_hash = password_hash
            if body.get("email") is not None or password_hash is not None:
                # A reset link issued before the change must not outlive it,
                # as in the core: it would reset the new password, or reach
                # an address the login no longer has.
                await db.execute(
                    delete(AuthCorePasswordResetToken).where(
                        AuthCorePasswordResetToken.user_id == login.id
                    )
                )
    except IntegrityError:
        return {"status": "EMAIL_ALREADY_EXISTS_ERROR"}
    return {"status": "OK"}


async def get_user(ctx: CoreContext, params: CoreJson) -> CoreResponse:
    async with ctx.session_maker() as db:
        login = await _login_by_id(db, params.get("userId"))
        if login is None:
            return {"status": "UNKNOWN_USER_ID_ERROR"}
        (user,) = await users_json(db, [login])
    return {"status": "OK", "user": user}


async def users_by_account_info(
    ctx: CoreContext, tenant_id: str, params: CoreJson
) -> CoreResponse:
    reject_unsupported_tenant(tenant_id)
    if params.get("phoneNumber") or params.get("thirdPartyId"):
        return {"status": "OK", "users": []}
    email = str(params.get("email") or "")
    async with ctx.session_maker() as db:
        logins = await db.scalars(
            select(AuthCoreLogin)
            .where(func.lower(AuthCoreLogin.email) == email.lower())
            .order_by(AuthCoreLogin.time_joined)
            # One login per recipe per address (a unique index): two today.
            .limit(len((EMAILPASSWORD, PASSWORDLESS)))
        )
        return {"status": "OK", "users": await users_json(db, logins)}


async def count_users(ctx: CoreContext, tenant_id: str) -> CoreResponse:
    reject_unsupported_tenant(tenant_id)
    async with ctx.session_maker() as db:
        count = await db.scalar(select(func.count()).select_from(AuthCoreLogin))
    return {"status": "OK", "count": int(count or 0)}


async def remove_user(ctx: CoreContext, body: CoreJson) -> CoreResponse:
    async with ctx.session_maker() as db, db.begin():
        login = await _login_by_id(db, body.get("userId"))
        if login is not None:
            # Everything the core keeps for the user goes with it, as in the core.
            user_id = str(login.id)
            # Reset tokens go by the foreign key; the rest are keyed by id only.
            for model in (
                AuthCoreSession,
                AuthCoreEmailVerification,
                AuthCoreEmailVerificationToken,
                AuthCoreUserMetadata,
            ):
                await db.execute(delete(model).where(model.user_id == user_id))
            await db.delete(login)
    return {"status": "OK"}
