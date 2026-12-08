"""Email-code sign-in, as SuperTokens Core answers it (CDI 5.4 ``/recipe/signinup/*``).

Lemma uses it with ``USER_INPUT_CODE``: the person types a short code from an
email; chat-surface onboarding also finishes accounts through it
(`services/verified_accounts.py`). The core's scheme is kept so the SDK's
results mean the same thing:

* a **device** is one sign-in attempt; ``deviceId`` is a random secret the
  client holds, and ``preAuthSessionId`` is ``base64url(sha256(deviceId))``;
* each **code** on it is identified by ``linkCode = base64url(HMAC(deviceId,
  userInputCode))``, stored hashed, so a typed code is checked by recomputing
  the link code rather than by storing the code;
* wrong codes count against the device; at the limit the device is deleted and
  the flow must restart.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.infrastructure.authcore.context import (
    CoreContext,
    CoreJson,
    CoreRequestError,
    CoreResponse,
    reject_unsupported_tenant,
)
from app.modules.identity.infrastructure.authcore.crypto import b64u, b64u_decode
from app.modules.identity.infrastructure.authcore.logins import (
    PASSWORDLESS,
    find_login,
    new_login,
    user_json,
)
from app.modules.identity.infrastructure.authcore.verification import mark_verified
from app.modules.identity.infrastructure.authcore.models import (
    AuthCorePasswordlessCode,
    AuthCorePasswordlessDevice,
)

_RESTART: CoreResponse = {"status": "RESTART_FLOW_ERROR"}


def _device_id_hash(device_id: str) -> str:
    return b64u(hashlib.sha256(device_id.encode("utf-8")).digest())


def _link_code(device_id: str, user_input_code: str) -> str:
    key = b64u_decode(device_id)
    return b64u(hmac.new(key, user_input_code.encode("utf-8"), "sha256").digest())


def _new_user_input_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


async def _add_code(
    ctx: CoreContext,
    db: AsyncSession,
    device: AuthCorePasswordlessDevice,
    device_id: str,
    user_input_code: str,
) -> CoreResponse:
    link_code = _link_code(device_id, user_input_code)
    code = AuthCorePasswordlessCode(
        code_id=str(uuid.uuid4()),
        device_id_hash=device.device_id_hash,
        link_code_hash=ctx.keys.lookup_hash(link_code),
        created_at=ctx.now_ms(),
    )
    db.add(code)
    await db.flush()
    return {
        "status": "OK",
        "preAuthSessionId": device.device_id_hash,
        "codeId": code.code_id,
        "deviceId": device_id,
        "userInputCode": user_input_code,
        "linkCode": link_code,
        "codeLifetime": ctx.passwordless_code_lifetime_ms,
        "timeCreated": code.created_at,
    }


async def create_code(ctx: CoreContext, tenant_id: str, body: CoreJson) -> CoreResponse:
    reject_unsupported_tenant(tenant_id)
    if body.get("phoneNumber"):
        raise CoreRequestError(
            "Phone-number logins are not supported by the embedded core"
        )
    user_input_code = str(body.get("userInputCode") or _new_user_input_code())
    try:
        async with ctx.session_maker() as db, db.begin():
            if "deviceId" in body:
                device_id = str(body["deviceId"])
                device = await db.get(
                    AuthCorePasswordlessDevice, _device_id_hash(device_id)
                )
                if device is None:
                    return _RESTART
            else:
                device_id = b64u(secrets.token_bytes(32))
                device = AuthCorePasswordlessDevice(
                    device_id_hash=_device_id_hash(device_id),
                    email=str(body["email"]),
                    failed_attempts=0,
                )
                db.add(device)
                # No ORM relationship joins the two tables, so the unit of work
                # does not order the inserts: the device must exist first.
                await db.flush()
            return await _add_code(ctx, db, device, device_id, user_input_code)
    except IntegrityError:
        return {"status": "USER_INPUT_CODE_ALREADY_USED_ERROR"}


async def _find_code(
    ctx: CoreContext, db: AsyncSession, body: CoreJson
) -> tuple[AuthCorePasswordlessDevice | None, AuthCorePasswordlessCode | None]:
    """The device the request names, and its code if the request's code is right."""
    pre_auth_session_id = str(body.get("preAuthSessionId") or "")
    if "linkCode" in body:
        link_code = str(body["linkCode"])
    else:
        device_id = str(body.get("deviceId") or "")
        if _device_id_hash(device_id) != pre_auth_session_id:
            return None, None
        link_code = _link_code(device_id, str(body.get("userInputCode") or ""))
    device = await db.get(
        AuthCorePasswordlessDevice, pre_auth_session_id, with_for_update=True
    )
    if device is None:
        return None, None
    code = await db.scalar(
        select(AuthCorePasswordlessCode).where(
            AuthCorePasswordlessCode.link_code_hash == ctx.keys.lookup_hash(link_code),
            AuthCorePasswordlessCode.device_id_hash == device.device_id_hash,
        )
    )
    return device, code


async def _check(
    ctx: CoreContext, db: AsyncSession, body: CoreJson
) -> tuple[CoreResponse, AuthCorePasswordlessDevice | None]:
    device, code = await _find_code(ctx, db, body)
    if device is None or (code is None and "linkCode" in body):
        return _RESTART, None
    expired = code is not None and (
        code.created_at + ctx.passwordless_code_lifetime_ms < ctx.now_ms()
    )
    if code is not None and not expired:
        consumed = {
            "preAuthSessionId": device.device_id_hash,
            "failedCodeInputAttemptCount": device.failed_attempts,
            "email": device.email,
        }
        return {"status": "OK", "consumedDevice": consumed}, device
    if "linkCode" in body:
        return _RESTART, None
    device.failed_attempts += 1
    if device.failed_attempts >= ctx.passwordless_max_attempts:
        await db.delete(device)
        return _RESTART, None
    status = (
        "EXPIRED_USER_INPUT_CODE_ERROR"
        if expired
        else "INCORRECT_USER_INPUT_CODE_ERROR"
    )
    return {
        "status": status,
        "failedCodeInputAttemptCount": device.failed_attempts,
        "maximumCodeInputAttempts": ctx.passwordless_max_attempts,
    }, None


async def check_code(ctx: CoreContext, tenant_id: str, body: CoreJson) -> CoreResponse:
    reject_unsupported_tenant(tenant_id)
    async with ctx.session_maker() as db, db.begin():
        response, _ = await _check(ctx, db, body)
        return response


async def consume_code(
    ctx: CoreContext, tenant_id: str, body: CoreJson
) -> CoreResponse:
    reject_unsupported_tenant(tenant_id)
    async with ctx.session_maker() as db, db.begin():
        response, device = await _check(ctx, db, body)
        if device is None:
            return response
        await db.delete(device)
        login = await find_login(db, PASSWORDLESS, device.email)
        created = login is None
        if login is None:
            login = new_login(ctx, PASSWORDLESS, device.email, None)
            db.add(login)
            await db.flush()
        await mark_verified(db, str(login.id), login.email)
        return {
            **response,
            "createdNewUser": created,
            "user": user_json(login, verified=True),
            "recipeUserId": str(login.id),
        }


async def remove_code(ctx: CoreContext, tenant_id: str, body: CoreJson) -> CoreResponse:
    reject_unsupported_tenant(tenant_id)
    async with ctx.session_maker() as db, db.begin():
        await db.execute(
            delete(AuthCorePasswordlessCode).where(
                AuthCorePasswordlessCode.code_id == str(body.get("codeId") or "")
            )
        )
    return {"status": "OK"}


async def remove_codes(
    ctx: CoreContext, tenant_id: str, body: CoreJson
) -> CoreResponse:
    reject_unsupported_tenant(tenant_id)
    query = delete(AuthCorePasswordlessDevice)
    if body.get("email"):
        query = query.where(AuthCorePasswordlessDevice.email == str(body["email"]))
    elif body.get("preAuthSessionId"):
        query = query.where(
            AuthCorePasswordlessDevice.device_id_hash == str(body["preAuthSessionId"])
        )
    else:
        raise CoreRequestError("Name email or preAuthSessionId")
    async with ctx.session_maker() as db, db.begin():
        await db.execute(query)
    return {"status": "OK"}
