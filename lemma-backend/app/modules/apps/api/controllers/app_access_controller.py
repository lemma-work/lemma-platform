"""Open a private app on its own host: a ticket from the API, a cookie on the host.

Only the app host's sign-in page calls these, so neither is in the API schema.
See ``services/app_access.py`` for why two signed tokens are enough.
"""

import time
from dataclasses import replace
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from app.core.api.dependencies import CurrentUser
from app.core.authorization.delegation import DelegationClaims, WorkloadPrincipalType
from app.core.domain.errors import DomainError
from app.modules.apps.api.app_access import (
    PRIVATE_NO_STORE,
    private_app_host,
    private_error,
)
from app.modules.apps.api.dependencies import AppUseCasesDep
from app.modules.apps.domain.errors import (
    AppAccessInvalidError,
    AppAgentAccessDeniedError,
    AppNotFoundError,
)
from app.modules.apps.services.app_access import (
    TICKET_TTL_SECONDS,
    AppAccessClaims,
    AppAccessPurpose,
    mint_app_access_token,
    verify_app_access_token,
)

router = APIRouter(tags=["Apps"], redirect_slashes=False)


class AppAccessRedeemRequest(BaseModel):
    ticket: str = Field(min_length=1, max_length=2048)
    embedded: bool = False
    """Redeemed by an app framed inside an AI tool (see
    ``contracts/embedded_access.py``), for a ticket minted from that tool's
    connection and for no other."""


@router.post(
    "/apps/access/tickets",
    operation_id="app.access.ticket.create",
    include_in_schema=False,
)
async def create_app_access_ticket(
    request: Request, user: CurrentUser, use_cases: AppUseCasesDep
) -> Response:
    """A one-minute ticket for the app host this request comes from.

    The app is named by the browser's ``Origin`` and nothing else, so one app's
    page cannot obtain a ticket for another. Every refusal of a person -- a
    foreign origin, a missing app, a forbidden one -- is the same 404, so the
    answer does not confirm that a guessed slug exists.

    An agent's token (``lemma apps open`` in its browser) gets a ticket too,
    narrower than its person's: only for an app in the pod it was delegated
    to, only as far as the agent's own grants reach, and carrying the
    delegation so the cookie is checked the same way on every request and
    lasts minutes, not hours. Its refusals are one answer of their own, which
    says that rule instead of "not shared with you".
    """
    origin = request.headers.get("origin", "")
    host = private_app_host(urlsplit(origin).netloc)
    session = getattr(request.state, "session", None)
    if host is None or host.origin != origin or session is None:
        return private_error(AppNotFoundError())
    delegation: DelegationClaims | None = getattr(
        request.state, "delegation_claims", None
    )
    refusal: DomainError = (
        AppNotFoundError() if delegation is None else AppAgentAccessDeniedError()
    )
    # A function has no browser to open an app in; only agents are let through.
    if delegation is not None and delegation.actor_type != WorkloadPrincipalType.AGENT:
        return private_error(refusal)
    try:
        app_id = await use_cases.authorize_host_access(
            slug=host.slug,
            release_ref=host.release_ref,
            request=request,
            user_id=user.id,
            delegation=delegation,
        )
    except DomainError as error:
        if error.status_code not in {401, 403, 404, 410}:
            raise
        return private_error(refusal)
    claims = AppAccessClaims(
        user_id=user.id,
        app_id=app_id,
        origin=origin,
        session_handle=session.get_handle(),
        expires_at=int(time.time()) + TICKET_TTL_SECONDS,
        delegation=delegation,
    )
    return JSONResponse(
        {
            "ticket": mint_app_access_token(AppAccessPurpose.TICKET, claims),
            "expires_in_seconds": TICKET_TTL_SECONDS,
        },
        headers=PRIVATE_NO_STORE,
    )


@router.post("/public/apps/_lemma/app-access/redeem", include_in_schema=False)
async def redeem_app_access(request: Request, data: AppAccessRedeemRequest) -> Response:
    """Trade a ticket for this app host's access cookie.

    Reached as ``/_lemma/app-access/redeem`` on the app host, which host routing
    maps here. The ticket must have been issued to this exact origin, and the
    request must come from a page on it.
    """
    host = private_app_host(request.headers.get("host", ""))
    claims = (
        verify_app_access_token(
            data.ticket, purpose=AppAccessPurpose.TICKET, origin=host.origin
        )
        if host is not None and request.headers.get("origin") == host.origin
        else None
    )
    # A connection's ticket only opens a framed app, and a framed app only
    # takes a connection's ticket: the two cookies are not interchangeable.
    if host is None or claims is None or data.embedded != (claims.grant_id is not None):
        return private_error(AppAccessInvalidError())
    ttl = claims.cookie_ttl_seconds
    cookie = replace(claims, expires_at=int(time.time()) + ttl)
    response = JSONResponse({"expires_in_seconds": ttl}, headers=PRIVATE_NO_STORE)
    response.set_cookie(
        host.cookie,
        mint_app_access_token(AppAccessPurpose.COOKIE, cookie),
        max_age=ttl,
        # Not Secure only on a local HTTP stack (`private_app_host`). A framed
        # one keeps it: SameSite=None is refused without Secure.
        secure=host.secure or data.embedded,
        httponly=True,
        # Framed in another site's page, a Lax cookie is never sent. None is,
        # and Partitioned keeps it to that one embedding: the same app opened
        # anywhere else does not see it.
        samesite="none" if data.embedded else "lax",
        partitioned=data.embedded,
        path="/",
    )
    return response
