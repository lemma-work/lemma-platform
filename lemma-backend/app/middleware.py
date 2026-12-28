"""The ASGI middlewares the application installs.

Split out of `app.py`, which was 999 lines holding the lifespan, these
classes, the OpenAPI post-processing and a 382-line `create_app`. They are
self-contained: each takes the ASGI app and a little configuration, and none of
them touches the rest of that file.
"""

import asyncio
import re
import time
import uuid
from collections.abc import Mapping
from types import TracebackType
from opentelemetry import metrics, trace
from opentelemetry.trace import SpanKind
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.cors import CORSMiddleware
from starlette.routing import BaseRoute, Match, Route

from app.core.api.exception_handlers import ERROR_CORS_HEADERS, ERROR_REQUEST_ID
from app.core.domain.errors import PayloadTooLargeError
from starlette.types import Receive, Scope, Send

from app.core.config import settings
from app.version import API_VERSION
from app.core.observability.edge import annotate_server_span
from app.core.origin import origin_for_path, origin_scope, resolve_client_identity
from app.core.log.log import get_logger

from app.core.request_context import (
    bind_request_context,
)

logger = get_logger(__name__)
meter = metrics.get_meter(__name__)
http_request_count = meter.create_counter("lemma.http.server.requests")
http_request_duration = meter.create_histogram("lemma.http.server.duration_ms")

OPENAPI_SCHEMA_RENAMES = {
    "fastapi___compat__v2__Body_file__upload": "DatastoreFileUploadRequest",
    "fastapi___compat__v2__Body_icon__upload": "IconUploadRequest",
    "fastapi___compat__v2__Body_app__bundle__upload": "AppBundleUploadRequest",
}


_UNMATCHED_ROUTE = "unmatched"


class TrailingSlashMiddleware:
    """Treat ``/things/`` as ``/things`` so a stray slash is not a 404.

    Mutates the scope in place rather than copying it, for the same reason
    documented in ``apps/api/host_routing.py``: the router records the matched
    route by writing ``scope["route"]``, and :class:`RequestObserverMiddleware`
    reads it from *outside* this middleware. With a copy the router wrote to an
    object the observer never saw, so every request whose path ended in a slash
    was logged as ``route: "unmatched"`` regardless of what it actually matched
    or returned -- silently seeding the bucket that a fixed-cost class of slow
    "unmatched" 404s was being investigated in.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if path != "/" and path.endswith("/"):
            scope["path"] = path.rstrip("/")

        await self.app(scope, receive, send)


def _is_older_cli(client: str | None, version: str | None) -> bool:
    """Whether a caller is a ``lemma`` CLI older than this server's release.

    An unparsable version is not flagged: the header is advice, and advice
    built on a guess would tell a dev build to downgrade.
    """
    if client != "lemma-cli" or not version:
        return False
    current = _release_parts(version)
    latest = _release_parts(API_VERSION)
    if current is None or latest is None:
        return False
    return current < latest


_RELEASE_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)")


def _release_parts(version: str) -> tuple[int, int, int] | None:
    """``MAJOR.MINOR.PATCH`` as integers; a suffix (``.dev1``, ``+local``) is
    ignored, and anything else is unparsable. ``packaging`` is not a declared
    dependency of this service, and the header needs no more than this."""
    match = _RELEASE_RE.match(version)
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


class ErrorReadableCORSMiddleware(CORSMiddleware):
    """The CORS policy, also for the errors that are written outside it.

    Starlette answers an exception nothing handled from its outermost layer,
    past every middleware. Without these headers the page is told of a CORS
    failure, with the status, the body and ``Retry-After`` withheld. So they
    are left on the request, where that answer's builder picks them up.
    """

    async def simple_response(
        self, scope: Scope, receive: Receive, send: Send, request_headers: Headers
    ) -> None:
        origin = request_headers.get("origin")
        if origin is not None and self.is_allowed_origin(origin):
            headers = MutableHeaders(self.simple_headers)
            self.allow_explicit_origin(headers, origin)
            scope.setdefault("state", {})[ERROR_CORS_HEADERS] = dict(headers)
        await super().simple_response(scope, receive, send, request_headers)


class RequestObserverMiddleware:
    """Bind HTTP correlation, emit bounded terminal signals, and record metrics."""

    HEADER = b"x-request-id"
    # How the work arrived, per docs/design/product-analytics.md. Resolved once
    # here so every downstream emit reads it from context rather than guessing.
    CLIENT_HEADER = b"x-lemma-client"
    # Advice for an older ``lemma`` CLI, never a refusal: the value is the
    # release this server runs, which the CLI may suggest upgrading to.
    LATEST_CLI_HEADER = b"x-lemma-latest-cli"
    REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
    SLOW_SECONDS = 2.0
    QUIET_PATHS = frozenset(
        {"/health", "/health/live", "/health/ready", "/health/capabilities", "/livez"}
    )

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = list(scope.get("headers") or [])
        existing = next((v for k, v in headers if k.lower() == self.HEADER), None)
        inbound = existing.decode("latin-1") if existing is not None else ""
        if self.REQUEST_ID_RE.fullmatch(inbound):
            request_id = inbound
        else:
            request_id = uuid.uuid4().hex

        correlation_id = uuid.uuid7()
        # Set on the scope the server handed in, not only on the copy below: an
        # unhandled exception becomes its 500 in Starlette's outermost layer,
        # which reads that scope -- so the id this layer chose is otherwise
        # invisible to the one error response that most needs it.
        scope.setdefault("state", {})[ERROR_REQUEST_ID] = request_id
        scope = dict(scope)
        scope["headers"] = [
            (key, value) for key, value in headers if key.lower() != self.HEADER
        ] + [(self.HEADER, request_id.encode("ascii"))]

        started_at = time.perf_counter()
        response_started_at: float | None = None
        status_code = 500
        content_type = ""

        async def send_with_request_id(message):
            nonlocal response_started_at, status_code, content_type
            if message["type"] == "http.response.start":
                response_started_at = time.perf_counter()
                status_code = int(message.get("status", 500))
                raw_headers = [
                    (key, value)
                    for key, value in list(message.get("headers") or [])
                    if key.lower() != self.HEADER
                ]
                content_type = next(
                    (
                        value.decode("latin-1").lower()
                        for key, value in raw_headers
                        if key.lower() == b"content-type"
                    ),
                    "",
                )
                raw_headers.append((self.HEADER, request_id.encode("ascii")))
                if older_cli:
                    raw_headers.append(
                        (self.LATEST_CLI_HEADER, API_VERSION.encode("ascii"))
                    )
                message = {**message, "headers": raw_headers}
            await send(message)

        client_header = next(
            (v for k, v in headers if k.lower() == self.CLIENT_HEADER), None
        )
        # The mount point wins over the header where the route itself settles
        # the question: an MCP caller sends no Lemma client header.
        identity = resolve_client_identity(
            client_header.decode("latin-1", "replace") if client_header else None
        )
        older_cli = _is_older_cli(identity.client, identity.version)
        resolved_origin = origin_for_path(scope.get("path") or "") or identity.origin

        caught: Exception | None = None
        cancelled = False
        with (
            bind_request_context(request_id=request_id, correlation_id=correlation_id),
            origin_scope(resolved_origin),
        ):
            try:
                await self.app(scope, receive, send_with_request_id)
            except asyncio.CancelledError:
                cancelled = True
                raise
            except Exception as exc:
                caught = exc
                raise
            finally:
                finished_at = time.perf_counter()
                duration_ms = round((finished_at - started_at) * 1000, 1)
                route = self._route_template(scope)
                _name_server_span_route(route)
                annotate_server_span(
                    trace.get_current_span(),
                    scope,
                    headers=headers,
                )
                attributes = {
                    "http.request.method": str(scope.get("method", "UNKNOWN")),
                    "http.route": route,
                    # The exact code, not the class. The FastAPI instrumentation's
                    # own histogram records exact codes but no route, and this
                    # counter records the route -- matching the vocabularies is
                    # what lets a dashboard join them into per-route error rate.
                    # Cardinality is bounded by the codes we actually return.
                    "http.response.status_code": status_code,
                }
                http_request_count.add(1, attributes)
                http_request_duration.record(duration_ms, attributes)

                if str(scope.get("path", "")) in self.QUIET_PATHS:
                    continue_logging = False
                else:
                    continue_logging = True
                if continue_logging and not cancelled:
                    state = scope.get("state") or {}
                    recorded = state.get("lemma_exception")
                    failure = caught or recorded
                    fields = {
                        "method": str(scope.get("method", "UNKNOWN")),
                        "route": route,
                        "status_code": status_code,
                        "duration_ms": duration_ms,
                    }
                    # "unmatched" names no request, so a slow or failing one in
                    # that bucket cannot be investigated at all: two separate
                    # passes at a fixed-cost class of slow `unmatched` 404s
                    # failed for exactly this reason. Populated only for that
                    # bucket -- a real route template is already the identity,
                    # and raw paths are unbounded.
                    fields["path"] = (
                        str(scope.get("path", ""))[:120]
                        if route == _UNMATCHED_ROUTE
                        else ""
                    )
                    if status_code >= 500 or caught is not None:
                        fields["error_type"] = state.get(
                            "lemma_error_type",
                            type(failure).__name__ if failure else "HTTPError",
                        )
                        fields["error_code"] = state.get(
                            "lemma_error_code", "INTERNAL_ERROR"
                        )
                        exc_info = _failure_exc_info(failure, caught, state)
                        logger.error(
                            "http.request.failed",
                            method=fields["method"],
                            route=fields["route"],
                            status_code=fields["status_code"],
                            duration_ms=fields["duration_ms"],
                            error_type=fields["error_type"],
                            error_code=fields["error_code"],
                            exc_info=exc_info,
                            path=fields["path"],
                        )
                    elif status_code == 429:
                        logger.warning(
                            "http.request.rate_limited",
                            method=fields["method"],
                            route=fields["route"],
                            status_code=fields["status_code"],
                            duration_ms=fields["duration_ms"],
                        )
                    else:
                        streaming = content_type.startswith("text/event-stream")
                        elapsed = (
                            (response_started_at - started_at)
                            if streaming and response_started_at is not None
                            else (finished_at - started_at)
                        )
                        if elapsed >= self.SLOW_SECONDS:
                            fields["duration_ms"] = round(elapsed * 1000, 1)
                            fields["latency_kind"] = (
                                "time_to_first_byte" if streaming else "total"
                            )
                            logger.warning(
                                "http.request.slow",
                                method=fields["method"],
                                route=fields["route"],
                                status_code=fields["status_code"],
                                duration_ms=fields["duration_ms"],
                                latency_kind=fields["latency_kind"],
                                path=fields["path"],
                            )
                        elif settings.local_http_access_logs_enabled:
                            logger.info(
                                "http.request.local_completed",
                                method=fields["method"],
                                route=fields["route"],
                                status_code=fields["status_code"],
                                duration_ms=fields["duration_ms"],
                            )
                        else:
                            logger.debug(
                                "http.request.completed",
                                method=fields["method"],
                                route=fields["route"],
                                status_code=fields["status_code"],
                                duration_ms=fields["duration_ms"],
                            )

    @staticmethod
    def _route_template(scope: Scope) -> str:
        route = scope.get("route")
        value = getattr(route, "path_format", None) or getattr(route, "path", None)
        if isinstance(value, str):
            return value
        return _template_for_unrouted(scope)


def _failure_exc_info(
    failure: object, caught: BaseException | None, state: Mapping[str, object]
) -> tuple[type[BaseException], BaseException, TracebackType | None] | None:
    """The ``exc_info`` to log a failed request with.

    One raised through the middleware carries its own traceback. One an
    exception handler answered does not by now: Starlette (1.10+) clears
    ``__traceback__`` once the handler returns, so the handler's copy is read.
    """
    if not isinstance(failure, BaseException):
        return None
    tb = failure.__traceback__
    kept = state.get("lemma_exception_traceback")
    if failure is not caught and isinstance(kept, TracebackType):
        tb = kept
    return (type(failure), failure, tb)


def _template_for_unrouted(scope: Scope) -> str:
    """The route a request was headed for, when it never reached the router.

    A request refused before routing -- a 401 from an auth middleware, a 413
    from the body limit -- has no ``scope["route"]``, so it was counted, logged
    and traced as ``unmatched`` even though its path names a real endpoint.
    Matching the path against the app's routes recovers the template, which is
    as bounded as any other route label. Only plain routes are tried: a
    mount's template is its prefix, which would name the wrong thing. A path
    nothing matches stays ``unmatched``.

    Only the routes sharing the path's first segment are tried, from an index
    built once per route table: these are the cheapest requests to send, and
    a scan of every route on each would add work exactly where it is least
    affordable.
    """
    router = getattr(scope.get("app"), "router", None)
    routes = getattr(router, "routes", None)
    if not routes:
        return _UNMATCHED_ROUTE
    by_segment = _routes_by_first_segment(routes)
    first = _first_segment(str(scope.get("path") or ""))
    partial: str | None = None
    # Back in registration order across both buckets: the router takes the
    # first route that matches, so a `/{account}` registered before `/health`
    # is what `/health` reaches, and the label has to agree.
    candidates = sorted(
        (*by_segment.get(first, ()), *by_segment.get(None, ())),
        key=lambda entry: entry[0],
    )
    for _, candidate in candidates:
        match, _ = candidate.matches(scope)
        if match is Match.FULL:
            return candidate.path_format
        if match is Match.PARTIAL and partial is None:
            partial = candidate.path_format
    return partial or _UNMATCHED_ROUTE


#: Route index per route table, keyed by the list's identity and length so a
#: route added after start-up rebuilds it.
_ROUTE_INDEX: dict[
    tuple[int, int], dict[str | None, list[tuple[int, Route]]]
] = {}  # memory: bounded cleared to one route table on every rebuild


def _first_segment(path: str) -> str:
    return path.lstrip("/").split("/", 1)[0]


def _routes_by_first_segment(
    routes: list[BaseRoute],
) -> dict[str | None, list[tuple[int, Route]]]:
    """Plain routes, with their registration position, by their literal first
    segment; ``None`` for a parameter."""
    key = (id(routes), len(routes))
    index = _ROUTE_INDEX.get(key)
    if index is None:
        index = {}
        for position, route in enumerate(routes):
            if not isinstance(route, Route):
                continue
            first = _first_segment(route.path_format)
            index.setdefault(None if first.startswith("{") else first, []).append(
                (position, route)
            )
        _ROUTE_INDEX.clear()
        _ROUTE_INDEX[key] = index
    return index


def _name_server_span_route(route: str) -> None:
    """Give the request's server span an ``http.route`` if it has none.

    The span is named ``{METHOD} {route}`` at export (see the span sanitizer),
    so a span without a route is named for nothing. The instrumentation's own
    value wins when it found one.
    """
    span = trace.get_current_span()
    if not span.is_recording() or getattr(span, "kind", None) is not SpanKind.SERVER:
        return
    if "http.route" in (getattr(span, "attributes", None) or {}):
        return
    span.set_attribute("http.route", route)


# Compatibility name retained for imports and generated SDK tests.
RequestIdMiddleware = RequestObserverMiddleware


class RequestBodyLimitMiddleware:
    """Enforce a byte ceiling without trusting the Content-Length header."""

    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or self.max_bytes <= 0:
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers") or [])
        request_id = headers.get(b"x-request-id", b"").decode("latin-1") or None
        content_length = headers.get(b"content-length")
        if content_length is not None:
            try:
                if int(content_length) > self.max_bytes:
                    await self._send_too_large(scope, receive, send, request_id)
                    return
            except ValueError:
                # A `Content-Length` that is not a number is not a size to
                # enforce a limit against. The body is still read below and
                # counted as it arrives, so an unparseable header costs the
                # early rejection, not the limit itself.
                pass

        received = 0

        async def receive_limited():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise PayloadTooLargeError(max_bytes=self.max_bytes)
            return message

        try:
            await self.app(scope, receive_limited, send)
        except PayloadTooLargeError:
            await self._send_too_large(scope, receive, send, request_id)

    async def _send_too_large(self, scope, receive, send, request_id):
        response = JSONResponse(
            status_code=413,
            content={
                "message": "request exceeds the maximum allowed size",
                "code": "UPLOAD_TOO_LARGE",
                "request_id": request_id,
                "details": {"field": "request", "max_bytes": self.max_bytes},
            },
        )
        await response(scope, receive, send)
