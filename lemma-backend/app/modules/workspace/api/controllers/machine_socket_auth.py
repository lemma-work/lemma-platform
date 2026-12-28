"""Who opened a machine socket, and whether they may use the machine it names.

A browser cannot set headers on a WebSocket handshake, so these sockets
authenticate themselves, in the same order as the browser view: the page's
origin first -- browsers send cookies to WebSockets regardless of origin, so
without it any page could open a terminal as the signed-in person -- then the
session from a bearer, the cookie, or ``access_token``.

Every refusal accepts the socket before closing it, so the close code reaches
page script: a close before ``accept()`` is a rejected handshake, which a
browser reports only as 1006.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from time import monotonic
from uuid import UUID

from fastapi import WebSocket

from app.core.authorization.delegation import AppOrigin
from app.core.config import settings
from app.core.cors import get_allowed_cors_origin_regex
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.log.log import get_logger
from app.modules.workspace.services.ws_bridge import origins_from
from app.modules.workspace.domain.machine_access import (
    CallerKind,
    MachineAccess,
    MachineCaller,
)
from app.modules.workspace.domain.machine_errors import (
    MachineAccessDenied,
    MachineNotFound,
)
from app.modules.workspace.services.machine_resolver import (
    MachineResolver,
    ResolvedMachine,
)

logger = get_logger(__name__)

CLOSE_ENDED = 1000
CLOSE_UNAUTHENTICATED = 4401
CLOSE_ORIGIN_REFUSED = 4403
CLOSE_NOT_FOUND = 4404

#: How long an app goes on reading a stream on one decision. What it sends is
#: decided each time, as each request is.
APP_RECHECK_SECONDS = 5.0


class SocketMachine:
    """The machine a socket was opened on, and whether it may still be used.

    A request is decided and over; a stream stays open for hours. An app
    opened to every account, or whose publisher or viewer lost their place,
    would go on typing into the machine through a stream it opened before, so
    for an app the decision is made again as the stream is used.
    """

    def __init__(
        self, resolved: ResolvedMachine, caller: MachineCaller, need: MachineAccess
    ) -> None:
        self.machine = resolved.machine
        self._caller = caller
        self._need = need
        self._allowed = True
        self._decided_at = monotonic()

    async def still_allowed(self, *, sending: bool = False) -> bool:
        """``sending`` for something the app asks of the machine -- typing, a
        new size -- which is decided now, never on an earlier answer."""
        if self._caller.kind is not CallerKind.APP or not self._allowed:
            return self._allowed
        recent = monotonic() - self._decided_at < APP_RECHECK_SECONDS
        if recent and not sending:
            return True
        from app.core.api.dependencies import get_uow_factory

        async with get_uow_factory()() as uow:
            access = await MachineResolver(uow).decide(self._caller, self.machine)
        self._decided_at = monotonic()
        self._allowed = access >= self._need
        return self._allowed

    @property
    def close_code(self) -> int:
        """What an ended stream is closed with: refused, as a new one would
        be, or simply over."""
        return CLOSE_ENDED if self._allowed else CLOSE_NOT_FOUND


async def _hang_up(websocket: WebSocket, code: int) -> None:
    try:
        await websocket.accept()
        await websocket.close(code=code)
    except (RuntimeError, AttributeError, OSError) as exc:
        logger.debug(
            "workspace.machine_socket.close_not_delivered.observed",
            close_code=code,
            error_type=type(exc).__name__,
        )


async def authorize_socket(
    websocket: WebSocket,
    ref: str,
    *,
    need: MachineAccess = MachineAccess.USE,
) -> SocketMachine | None:
    """The machine, or None after closing the socket with the reason."""
    from app.core.api.dependencies import get_uow_factory
    from app.modules.workspace.api.controllers.browser_view_session import (
        resolve_user_id,
        session_user_id,
    )
    from app.modules.workspace.services.ws_bridge import origin_is_allowed

    sent = websocket.headers.get("origin")
    if sent is not None and not origin_is_allowed(
        sent, allowed=allowed_origins(), pattern=allowed_origin_pattern()
    ):
        await _hang_up(websocket, CLOSE_ORIGIN_REFUSED)
        return None
    session_user = await session_user_id(
        websocket,
        resolve_user_id,
        socket="machine",
    )
    if session_user is None:
        await _hang_up(websocket, CLOSE_UNAUTHENTICATED)
        return None
    user_id = UUID(session_user)
    try:
        async with get_uow_factory()() as uow:
            caller = await _caller(websocket, user_id, uow)
            resolved = await MachineResolver(uow).resolve(ref, caller, need=need)
            await uow.commit()
    except MachineNotFound, MachineAccessDenied:
        await _hang_up(websocket, CLOSE_NOT_FOUND)
        return None
    return SocketMachine(resolved, caller, need)


async def _caller(
    websocket: WebSocket, user_id: UUID, uow: SqlAlchemyUnitOfWork
) -> MachineCaller:
    """A socket's caller, built exactly as an HTTP request's is.

    The token's delegation was resolved when its session was read
    (``browser_view_session``); an agent's or function's token is that
    workload here too, never the person it acts for. A socket whose principal
    was not resolved is refused rather than read as the person. A person's
    own session from an app's page is the app, recognised the way
    ``core/app_pin`` recognises a request.
    """
    from app.core.app_pin import (
        UnknownAppHost,
        app_of_connection,
        app_publisher,
    )
    from app.modules.workspace.api.controllers.browser_view_session import (
        socket_principal,
    )
    from app.modules.workspace.api.controllers.machine_dependencies import (
        caller_from_principal,
    )

    principal = socket_principal(websocket, user_id)
    if principal is None:
        raise MachineNotFound("me")
    caller = caller_from_principal(
        user_id=principal.user_id, delegation_claims=principal.delegation_claims
    )
    if caller.kind is not CallerKind.USER:
        return caller
    try:
        app = await app_of_connection(websocket)
    except UnknownAppHost:
        # An app host naming no app keeps nothing of its viewer's.
        return MachineCaller(CallerKind.APP, user_id=user_id)
    if app is None:
        return caller
    return MachineCaller(
        CallerKind.APP,
        user_id=user_id,
        pod_id=app.pod_id,
        app=AppOrigin(
            app_id=app.app_id,
            publisher_id=await app_publisher(uow.session, websocket, app),
        ),
    )


def allowed_origins() -> tuple[str, ...]:
    """Where a browser may legitimately open this socket from.

    **`cors_origins` is the list, and that is the fix.** This used to name
    three settings of its own -- `frontend_url`, `api_url`,
    `auth_frontend_url` -- and a deployment that serves the app on more than
    one hostname then had a browser-view allowlist narrower than the
    allowlist every other request in the process is checked against. Watched
    in production: the app was served on an apex and a `www.` host, both in
    `cors_origins`, while this permitted only the `frontend_url` host. A
    person handed the wheel for a sign-in had their socket refused six times
    and never saw a screen, and the agent reported that they had chosen not
    to sign in.

    The three settings stay in, because one of them can legitimately be
    absent from `cors_origins` on a single-host deployment, and dropping a
    door somebody is already coming through is not a fix. They go through
    `_origin_of` now, so a configured URL that carries a path contributes
    the origin it is on rather than a string no browser can match.

    A dependency rather than a module function so a test can supply its own,
    which is injection rather than reaching into the module under test and
    replacing part of it.
    """
    return origins_from(
        settings.cors_origins,
        settings.frontend_url,
        settings.api_url,
        getattr(settings, "auth_frontend_url", None),
    )


def allowed_origin_pattern() -> str | None:
    """The pattern HTTP CORS uses, for deployments whose frontends are
    per-tenant.

    `get_allowed_cors_origin_regex`, not `settings.cors_origin_regex`: the
    helper combines the configured pattern with the generated app-subdomain
    one, and taking only the configured half would recreate this whole
    change one layer down -- HTTP accepting an origin while the browser-view
    socket refuses it with 4403. Two allowlists that disagree is the fault
    being fixed here, not a shape to repeat.

    Kept a separate dependency so a test can supply one without also
    supplying the list.
    """
    return get_allowed_cors_origin_regex()


async def machine_for_view(
    websocket: WebSocket,
    ref: str,
    user_id: UUID,
    *,
    need: MachineAccess,
    refuse: Callable[[WebSocket, int], Awaitable[None]],
):
    """The machine this socket names, or None after refusing it.

    Driving needs use of the machine; watching, only sight of it -- a pod
    viewer may watch a pod machine's agent work and may not take the wheel.
    Never an app: the browser and its logins are the person's own, also from
    what the app's page started.
    """
    from app.core.api.dependencies import get_uow_factory

    try:
        async with get_uow_factory()() as uow:
            caller = await _caller(websocket, user_id, uow)
            if caller.kind is CallerKind.APP:
                raise MachineAccessDenied(ref, "use the browser of")
            resolved = await MachineResolver(uow).resolve(ref, caller, need=need)
            await uow.commit()
    except MachineNotFound, MachineAccessDenied:
        await refuse(websocket, CLOSE_NOT_FOUND)
        return None
    return resolved


ViewMachineResolver = Callable[..., Awaitable["ResolvedMachine | None"]]


def view_machine_resolver() -> ViewMachineResolver:
    """The lookup the browser view socket uses, as something a test supplies --
    the same shape as `user_id_resolver`."""
    return machine_for_view
