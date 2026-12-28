"""User metadata, as SuperTokens Core answers it (CDI 5.4 ``/recipe/user/metadata*``).

Lemma keeps one thing here -- an Apple sign-in's refresh token, to revoke it
when the account is deleted -- but account deletion reads it for *every*
account, so the embedded core must answer even where Apple is never used.

An update is a shallow merge in which a ``null`` value removes its key, as in
the core.
"""

from __future__ import annotations


from sqlalchemy import delete

from app.modules.identity.infrastructure.authcore.context import (
    CoreContext,
    CoreJson,
    CoreResponse,
)
from app.modules.identity.infrastructure.authcore.models import AuthCoreUserMetadata


async def get_metadata(ctx: CoreContext, params: CoreJson) -> CoreResponse:
    async with ctx.session_maker() as db:
        row = await db.get(AuthCoreUserMetadata, str(params.get("userId") or ""))
    return {"status": "OK", "metadata": row.metadata_json if row is not None else {}}


async def update_metadata(ctx: CoreContext, body: CoreJson) -> CoreResponse:
    user_id = str(body["userId"])
    update = dict(body.get("metadataUpdate") or {})
    async with ctx.session_maker() as db, db.begin():
        row = await db.get(AuthCoreUserMetadata, user_id, with_for_update=True)
        merged = {**(row.metadata_json if row is not None else {}), **update}
        merged = {key: value for key, value in merged.items() if value is not None}
        if row is None:
            db.add(AuthCoreUserMetadata(user_id=user_id, metadata_json=merged))
        else:
            row.metadata_json = merged
    return {"status": "OK", "metadata": merged}


async def remove_metadata(ctx: CoreContext, body: CoreJson) -> CoreResponse:
    async with ctx.session_maker() as db, db.begin():
        await db.execute(
            delete(AuthCoreUserMetadata).where(
                AuthCoreUserMetadata.user_id == str(body["userId"])
            )
        )
    return {"status": "OK"}
