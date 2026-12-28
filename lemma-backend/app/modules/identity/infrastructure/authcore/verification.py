"""Email verification, as SuperTokens Core answers it (CDI 5.4 ``/recipe/user/email/verify*``).

A verification is a fact about a (login, address) pair, so changing a login's
address leaves it unverified without anything to clear. Lemma Desktop runs
without the email-verification recipe; this exists so the embedded core
answers the SDK exactly as the real one does wherever the recipe *is* on --
which is also what lets the backend's identity suite run against it unchanged.
"""

from __future__ import annotations

import secrets
from collections.abc import Iterable

from sqlalchemy import delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.infrastructure.authcore.context import (
    CoreContext,
    CoreJson,
    CoreResponse,
    reject_unsupported_tenant,
)
from app.modules.identity.infrastructure.authcore.models import (
    AuthCoreEmailVerification,
    AuthCoreEmailVerificationToken,
)

#: The core's default email-verification token lifetime: one day.
_TOKEN_VALIDITY_MS = 24 * 3600 * 1000


async def verified_pairs(
    db: AsyncSession, pairs: Iterable[tuple[str, str]]
) -> set[tuple[str, str]]:
    """Which of these (user id, address) pairs are verified, addresses lowercased."""
    wanted = {(user_id, email.lower()) for user_id, email in pairs}
    if not wanted:
        return set()
    rows = await db.execute(
        select(
            AuthCoreEmailVerification.user_id, AuthCoreEmailVerification.email
        ).where(
            tuple_(
                AuthCoreEmailVerification.user_id, AuthCoreEmailVerification.email
            ).in_(list(wanted))
        )
    )
    return {(user_id, email) for user_id, email in rows}


async def mark_verified(db: AsyncSession, user_id: str, email: str) -> None:
    await db.execute(
        insert(AuthCoreEmailVerification)
        .values(user_id=user_id, email=email.lower())
        .on_conflict_do_nothing()
    )


async def create_token(
    ctx: CoreContext, tenant_id: str, body: CoreJson
) -> CoreResponse:
    reject_unsupported_tenant(tenant_id)
    user_id, email = str(body["userId"]), str(body["email"])
    token = secrets.token_urlsafe(96)
    async with ctx.session_maker() as db, db.begin():
        if await verified_pairs(db, [(user_id, email)]):
            return {"status": "EMAIL_ALREADY_VERIFIED_ERROR"}
        db.add(
            AuthCoreEmailVerificationToken(
                token_hash=ctx.keys.lookup_hash(token),
                user_id=user_id,
                email=email,
                expires_at=ctx.now_ms() + _TOKEN_VALIDITY_MS,
            )
        )
    return {"status": "OK", "token": token}


async def verify(ctx: CoreContext, tenant_id: str, body: CoreJson) -> CoreResponse:
    reject_unsupported_tenant(tenant_id)
    invalid: CoreResponse = {"status": "EMAIL_VERIFICATION_INVALID_TOKEN_ERROR"}
    if body.get("method") != "token":
        return invalid
    token_hash = ctx.keys.lookup_hash(str(body.get("token") or ""))
    async with ctx.session_maker() as db, db.begin():
        row = await db.get(
            AuthCoreEmailVerificationToken, token_hash, with_for_update=True
        )
        if row is None:
            return invalid
        await _delete_tokens(db, row.user_id, row.email)
        if row.expires_at < ctx.now_ms():
            return invalid
        await mark_verified(db, row.user_id, row.email)
        return {"status": "OK", "userId": row.user_id, "email": row.email}


async def is_verified(ctx: CoreContext, params: CoreJson) -> CoreResponse:
    pair = (str(params.get("userId") or ""), str(params.get("email") or ""))
    async with ctx.session_maker() as db:
        verified = bool(await verified_pairs(db, [pair]))
    return {"status": "OK", "isVerified": verified}


async def remove_tokens(
    ctx: CoreContext, tenant_id: str, body: CoreJson
) -> CoreResponse:
    reject_unsupported_tenant(tenant_id)
    async with ctx.session_maker() as db, db.begin():
        await _delete_tokens(db, str(body["userId"]), str(body["email"]))
    return {"status": "OK"}


async def unverify(ctx: CoreContext, body: CoreJson) -> CoreResponse:
    async with ctx.session_maker() as db, db.begin():
        await db.execute(
            delete(AuthCoreEmailVerification).where(
                AuthCoreEmailVerification.user_id == str(body["userId"]),
                AuthCoreEmailVerification.email == str(body["email"]).lower(),
            )
        )
    return {"status": "OK"}


async def _delete_tokens(db: AsyncSession, user_id: str, email: str) -> None:
    await db.execute(
        delete(AuthCoreEmailVerificationToken).where(
            AuthCoreEmailVerificationToken.user_id == user_id,
            func.lower(AuthCoreEmailVerificationToken.email) == email.lower(),
        )
    )
