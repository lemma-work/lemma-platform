"""Open a private app on its own host: a ticket from the API, a cookie on the host.

Only the app host's sign-in page calls these, so neither is in the API schema.
See ``services/app_access.py`` for why two signed tokens are enough.
"""

import time
from dataclasses import replace
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from redis.exceptions import RedisError

from app.core.api.dependencies import CurrentUser
from app.core.authorization.app_sessions import telegram_app_session_id
from app.core.domain.errors import DomainError
from app.core.infrastructure.redis.client import get_redis
from app.core.infrastructure.redis.counters import incr_with_ttl
from app.core.log.log import get_logger
from app.modules.agent_surfaces.contracts.telegram_mini_app import (
    MAX_INIT_DATA_LENGTH,
    MiniAppViewerOutcome,
)
from app.modules.apps.api.app_access import (
    PRIVATE_NO_STORE,
    AppHost,
    private_app_host,
    private_error,
)
from app.modules.apps.api.dependencies import AppUseCasesDep
from app.modules.apps.domain.errors import (
    AppAccessInvalidError,
    AppNotFoundError,
    TelegramAccountNotLinkedError,
)
from app.modules.apps.services.app_access import (
    COOKIE_TTL_SECONDS,
    TICKET_TTL_SECONDS,
    AppAccessClaims,
    AppAccessPurpose,
    mint_app_access_token,
    verify_app_access_token,
)
from app.modules.identity.contracts.delegated_tokens import mint_pod_agent_session

logger = get_logger(__name__)

router = APIRouter(tags=["Apps"], redirect_slashes=False)

#: Telegram app sessions one person may be given in a quarter of an hour. A page
#: asks once on opening and once per access token after that; more is somebody
#: replaying a launch.
_TELEGRAM_SESSIONS_PER_WINDOW = 30
_TELEGRAM_SESSION_WINDOW_SECONDS = 900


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
    page cannot obtain a ticket for another. Every refusal -- a foreign origin,
    a delegated token, a missing app, a forbidden one -- is the same 404, so
    the answer does not confirm that a guessed slug exists.
    """
    origin = request.headers.get("origin", "")
    host = private_app_host(urlsplit(origin).netloc)
    session = getattr(request.state, "session", None)
    if (
        host is None
        or host.origin != origin
        or session is None
        or getattr(request.state, "delegation_claims", None) is not None
    ):
        return private_error(AppNotFoundError())
    try:
        app_id = await use_cases.authorize_host_access(
            slug=host.slug,
            release_ref=host.release_ref,
            request=request,
            user_id=user.id,
        )
    except DomainError as error:
        if error.status_code not in {401, 403, 404, 410}:
            raise
        return private_error(AppNotFoundError())
    claims = AppAccessClaims(
        user_id=user.id,
        app_id=app_id,
        origin=origin,
        session_handle=session.get_handle(),
        expires_at=int(time.time()) + TICKET_TTL_SECONDS,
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
    cookie = replace(claims, expires_at=int(time.time()) + COOKIE_TTL_SECONDS)
    response = JSONResponse(
        {"expires_in_seconds": COOKIE_TTL_SECONDS}, headers=PRIVATE_NO_STORE
    )
    _set_access_cookie(response, host, cookie, embedded=data.embedded)
    return response


def _set_access_cookie(
    response: Response, host: AppHost, claims: AppAccessClaims, *, embedded: bool
) -> None:
    response.set_cookie(
        host.cookie,
        mint_app_access_token(AppAccessPurpose.COOKIE, claims),
        max_age=COOKIE_TTL_SECONDS,
        # Not Secure only on a local HTTP stack (`private_app_host`). A framed
        # one keeps it: SameSite=None is refused without Secure.
        secure=host.secure or embedded,
        httponly=True,
        # Framed in another site's page, a Lax cookie is never sent. None is,
        # and Partitioned keeps it to that one embedding: the same app opened
        # anywhere else does not see it.
        samesite="none" if embedded else "lax",
        partitioned=embedded,
        path="/",
    )


class TelegramAppAccessRequest(BaseModel):
    init_data: str = Field(min_length=1, max_length=MAX_INIT_DATA_LENGTH)
    embedded: bool = False
    """Telegram Web shows a Mini App in a frame on its own site, where only a
    cookie made for a frame is sent; the phone and desktop apps open it in a
    browser of their own."""


async def _within_telegram_session_budget(user_id: UUID) -> bool:
    key = f"apps:telegram-access:{user_id}"
    try:
        redis = get_redis()
        count = await incr_with_ttl(redis, key, _TELEGRAM_SESSION_WINDOW_SECONDS)
    except RedisError:
        # The budget bounds a replayed launch; it is not what makes one valid.
        logger.warning(
            "apps.telegram_access.budget_unavailable.degraded", exc_info=True
        )
        return True
    return count <= _TELEGRAM_SESSIONS_PER_WINDOW


@router.post("/public/apps/_lemma/app-access/telegram", include_in_schema=False)
async def telegram_app_access(
    request: Request, data: TelegramAppAccessRequest, use_cases: AppUseCasesDep
) -> Response:
    # Reached as ``/_lemma/app-access/telegram`` on the app host. Telegram's
    # own browser holds no Lemma session, but Telegram tells the page who
    # opened it (``agent_surfaces/contracts/telegram_mini_app``). For a member
    # who proved that Telegram account is theirs, this sets the host's access
    # cookie and hands the page a token to call the API with -- the pod's own
    # agent acting for them, in this pod only, as for an app framed inside an
    # AI tool. Never a Lemma session of their own: ``initData`` is readable by
    # the page's script, and nothing it trades for should reach past the pod.
    #
    # The live host only: a preview host shows an unpublished build, which
    # takes edit permission and a real session to see.
    host = private_app_host(request.headers.get("host", ""))
    if (
        host is None
        or host.release_ref is not None
        or request.headers.get("origin") != host.origin
    ):
        return private_error(AppAccessInvalidError())
    app, viewer = await use_cases.telegram_viewer(
        slug=host.slug, init_data=data.init_data
    )
    if viewer.outcome is MiniAppViewerOutcome.UNLINKED:
        return private_error(TelegramAccountNotLinkedError())
    if (
        app is None
        or viewer.outcome is not MiniAppViewerOutcome.KNOWN
        or viewer.user_id is None
        or viewer.bot_id is None
    ):
        return private_error(AppAccessInvalidError())
    try:
        authorized = await use_cases.authorize_person_for_app(
            slug=host.slug, user_id=viewer.user_id
        )
    except AppNotFoundError as error:
        return private_error(error)
    if authorized.id is None or authorized.id != app.id:
        return private_error(AppNotFoundError())
    if not await _within_telegram_session_budget(viewer.user_id):
        return JSONResponse(
            {"message": "Too many requests. Try again later.", "code": "RATE_LIMITED"},
            status_code=429,
            headers={
                **PRIVATE_NO_STORE,
                "Retry-After": str(_TELEGRAM_SESSION_WINDOW_SECONDS),
            },
        )
    session = await mint_pod_agent_session(
        user_id=viewer.user_id,
        pod_id=authorized.pod_id,
        session_id=telegram_app_session_id(viewer.bot_id),
    )
    claims = AppAccessClaims(
        user_id=viewer.user_id,
        app_id=authorized.id,
        origin=host.origin,
        # The cookie lasts no longer than the session behind the token, as one
        # redeemed from a ticket lasts no longer than the person's session.
        session_handle=session.session_handle,
        expires_at=int(time.time()) + COOKIE_TTL_SECONDS,
    )
    response = JSONResponse(
        {
            "access_token": session.value,
            "expires_at": session.expires_at.isoformat(),
            "expires_in_seconds": COOKIE_TTL_SECONDS,
        },
        headers=PRIVATE_NO_STORE,
    )
    _set_access_cookie(response, host, claims, embedded=data.embedded)
    logger.info(
        "apps.telegram_access.granted.observed",
        app_id=str(authorized.id),
        pod_id=str(authorized.pod_id),
    )
    return response
