from __future__ import annotations

import email.utils
import json
import time
import warnings
from datetime import datetime, timezone
from typing import Any

import httpx
from attrs import evolve

from .errors import (
    LemmaAPIError,
    LemmaConnectionError,
    LemmaDeprecationWarning,
    LemmaTimeoutError,
    api_error,
)
from .openapi_client import AuthenticatedClient
from .openapi_client.types import Unset

MISSING = object()

# Conservative retry set: 429 is an explicit back-off, and 502/503/504 are
# gateway errors where the request may never have reached the handler. 500 is
# excluded (it may indicate a partial side effect).
#
# 401 is deliberately NOT in here. Replaying the same request with the same
# dead token just fails again, so it is not a retry -- it is a refresh followed
# by one replay, handled separately below. `tests/test_sdk_reliability.py`
# asserts this set by equality for exactly that reason, and the TypeScript SDK
# draws the same line ("401 means the session is gone -- 403 is a permission
# error").
_RETRYABLE_STATUS = frozenset({429, 502, 503, 504})

#: The endpoint that trades a refresh token for a fresh session. Same path the
#: CLI uses, on the API host rather than the auth host.
_REFRESH_PATH = "/auth/cli/refresh"

# 429 is refused by the rate limiter before the handler runs, so replaying it
# cannot repeat a side effect whatever the method. A gateway error carries no
# such promise -- a 504 usually means the handler is still running -- so those
# are retried only for methods that can be replayed safely.
_ALWAYS_RETRYABLE_STATUS = frozenset({429})

# GET/HEAD/OPTIONS only. PUT and DELETE are idempotent by HTTP semantics, but
# replaying one that in fact succeeded turns a success into a 404 or a lost
# update, which reads as a worse failure than the gateway error it replaced.
_REPLAYABLE_METHODS = frozenset({"get", "head", "options"})


# Callers that are something more specific than "a program using the SDK" say
# so through this variable, because the backend cannot tell them apart from the
# request alone. The CLI sets it; anything unrecognised is ignored server-side
# and read as a plain SDK call, which is the honest default -- an unknown caller
# must never be counted as a person in a browser.
_CLIENT_ENV_VAR = "LEMMA_CLIENT"
# The declared client's own version. A CLI is its own release, not the SDK's:
# the server compares the CLI's version with its own to suggest an upgrade, and
# the SDK's version would answer a question nobody asked.
_CLIENT_VERSION_ENV_VAR = "LEMMA_CLIENT_VERSION"
_KNOWN_CLIENTS = frozenset({"lemma-cli", "lemma-desktop", "lemma-web", "lemma-app"})


def _client_header() -> str:
    """Identify this SDK + version on every request so the backend can log which
    client hit an endpoint (read drift-free from installed package metadata)."""
    try:
        from importlib.metadata import PackageNotFoundError, version

        try:
            ver = version("lemma-sdk")
        except PackageNotFoundError:
            ver = "unknown"
    except Exception:  # pragma: no cover - importlib always present on Python 3.14
        ver = "unknown"
    import os

    declared = (os.environ.get(_CLIENT_ENV_VAR) or "").strip()
    if declared in _KNOWN_CLIENTS:
        declared_version = (os.environ.get(_CLIENT_VERSION_ENV_VAR) or "").strip()
        return f"{declared}/{declared_version or ver}"
    return f"lemma-sdk-py/{ver}"


def _refreshed_session(payload: object) -> tuple[str, str | None] | None:
    """The access token, and the rotated refresh token if there is one.

    ``None`` for anything that is not a refresh response: the caller turns that
    into "the session expired", which is what the user needs to hear whether the
    endpoint refused, returned something unexpected, or was not the endpoint at
    all.
    """
    if not isinstance(payload, dict):
        return None
    access_token = payload.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        return None
    rotated = payload.get("refresh_token")
    return access_token, rotated if isinstance(rotated, str) and rotated else None


#: Set by the server on requests from a ``lemma`` CLI older than its own
#: release; the value is that release. Advice, never a refusal, and only the CLI
#: is ever sent it.
_LATEST_CLI_HEADER = "x-lemma-latest-cli"
_suggested_cli: str | None = None


def _note_latest_cli(headers: Any) -> None:
    """Remember the newest CLI release a server has suggested this process.

    The SDK only records it: saying so is the CLI's job, because only the CLI
    knows how often it has already said it and whether ``lemma update`` can act
    here. Never raises -- a hint must not turn a successful call into a failure.
    """
    if not headers:
        return
    try:
        latest = headers.get(_LATEST_CLI_HEADER)
    except AttributeError:
        return
    if not latest:
        return
    global _suggested_cli
    _suggested_cli = str(latest)


#: Set by the server on a response to a deprecated route or field: one line
#: naming it and what to call instead (``app/core/api/deprecation.py``).
_DEPRECATION_HEADER = "x-lemma-deprecation"
_warned_deprecations: set[str] = set()


def _note_deprecation(headers: Any) -> None:
    """Warn, once per deprecated use per process, that the server said so.

    Never raises: the call succeeded, and a warning must not change that.
    """
    if not headers:
        return
    try:
        message = headers.get(_DEPRECATION_HEADER)
    except AttributeError:
        return
    if not message or message in _warned_deprecations:
        return
    _warned_deprecations.add(message)
    warnings.warn(str(message), LemmaDeprecationWarning, stacklevel=4)


def suggested_cli_version() -> str | None:
    """The CLI release a server suggested during this process, if any."""
    return _suggested_cli


class LemmaTransport:
    def __init__(
        self,
        *,
        base_url: str,
        token: str,
        timeout: float = 30.0,
        verify_ssl: bool = True,
        max_retries: int = 2,
        refresh_token: str | None = None,
    ) -> None:
        self.generated = AuthenticatedClient(
            base_url=base_url.rstrip("/"),
            token=token,
            timeout=timeout,
            verify_ssl=verify_ssl,
            headers={"X-Lemma-Client": _client_header()},
        )
        self._timeout = timeout
        self._max_retries = max(0, max_retries)
        self._refresh_token = refresh_token

    def _send(
        self,
        endpoint: Any,
        path_args: tuple[Any, ...],
        kwargs: dict[str, Any],
        request_timeout: float | None,
    ) -> Any:
        if request_timeout is None or request_timeout <= self._timeout:
            return endpoint.sync_detailed(*path_args, client=self.generated, **kwargs)
        # A longer wait than the transport's own, for one request (a function
        # run that holds the connection until it finishes). The shared client
        # keeps its timeout; this one is built, used and closed here.
        with evolve(
            self.generated,
            timeout=httpx.Timeout(self._timeout, read=request_timeout),
        ) as client:
            return endpoint.sync_detailed(*path_args, client=client, **kwargs)

    @property
    def timeout(self) -> float:
        """The configured per-request timeout, in seconds."""
        return self._timeout

    def set_token(self, token: str) -> None:
        """Use ``token`` from now on, including on the client already built.

        The generated client bakes the Authorization header into its
        ``httpx.Client`` the first time it is asked for one and caches it, so
        setting ``generated.token`` alone changes what a *future* client would
        send and nothing about the one in hand.
        """
        self.generated.token = token
        client = getattr(self.generated, "_client", None)
        if client is not None:
            client.headers[self.generated.auth_header_name] = (
                f"{self.generated.prefix} {token}" if self.generated.prefix else token
            )

    def _refresh_session(self) -> bool:
        """Trade the refresh token for a new access token. One attempt, no raise.

        Over this transport's own ``httpx`` client rather than
        ``lemma_sdk.auth.refresh_cli_session``, which imports ``requests`` --
        about a second of import that the SDK keeps out of its hot path on
        purpose.

        Every failure is False rather than an exception: the caller is already
        holding a 401 to raise, and a refresh that did not work should surface
        as "your session expired", not as whatever went wrong while trying to
        renew it.
        """
        if not self._refresh_token:
            return False
        client = self.generated.get_httpx_client()
        url = f"{self.generated._base_url.rstrip('/')}{_REFRESH_PATH}"
        try:
            response = client.post(
                url,
                json={"refresh_token": self._refresh_token},
                headers={"Accept": "application/json"},
            )
            payload = response.json() if response.status_code < 400 else None
        except httpx.HTTPError, ValueError:
            return False
        session = _refreshed_session(payload)
        if session is None:
            return False
        access_token, rotated = session
        # The rotated refresh token, when the server sends one. Keeping the old
        # one works until it is invalidated, and then fails in a way that looks
        # like the refresh never happened at all.
        self._refresh_token = rotated or self._refresh_token
        self.set_token(access_token)
        return True

    def close(self) -> None:
        if getattr(self.generated, "_client", None) is not None:
            self.generated.get_httpx_client().close()

    def call(
        self,
        endpoint: Any,
        *path_args: Any,
        body: Any = MISSING,
        body_model: Any = None,
        request_timeout: float | None = None,
        **kwargs: Any,
    ) -> Any:
        if body is not MISSING:
            kwargs["body"] = (
                body_model.from_dict(body)
                if body_model and isinstance(body, dict)
                else body
            )
        _settle_unset_body(endpoint, path_args, kwargs)

        attempt = 0
        refreshed = False
        while True:
            try:
                response = self._send(endpoint, path_args, kwargs, request_timeout)
            except httpx.TimeoutException as exc:
                raise LemmaTimeoutError(str(exc) or "Request timed out") from exc
            except httpx.TransportError as exc:
                raise LemmaConnectionError(
                    str(exc) or "Network request failed"
                ) from exc

            status_code = int(response.status_code)
            headers = getattr(response, "headers", {}) or {}
            _note_latest_cli(headers)
            _note_deprecation(headers)
            # Short-circuit order matters: reading the verb rebuilds the
            # request, so it only happens on the rare path where a retry is
            # otherwise on the table.
            if (
                status_code in _RETRYABLE_STATUS
                and attempt < self._max_retries
                and _should_retry(
                    status_code, _endpoint_method(endpoint, *path_args, **kwargs)
                )
            ):
                time.sleep(_retry_delay(attempt, headers.get("retry-after")))
                attempt += 1
                continue
            # Once, and only once. The CLI shipped this exact loop as a spin
            # (`test_datastore_watch.py`): a refresh that returns a token the
            # server still rejects would otherwise retry forever, and every
            # attempt is a round trip against an endpoint that is already
            # saying no.
            if status_code == 401 and not refreshed and self._refresh_session():
                refreshed = True
                continue
            if status_code >= 400:
                raise self.error_from_response(
                    status_code, response.parsed, response.content, headers
                )
            return response.parsed

    def stream(
        self,
        endpoint: Any,
        *path_args: Any,
        read_timeout: float | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        """Open a generated endpoint as a stream, without buffering the body.

        Returns the live ``httpx.Response`` for the caller to iterate and close;
        an error status is drained and raised as the same typed error every
        other call raises.

        ``read_timeout`` is the deadline between two reads, and defaults to none
        because the caller is usually reading Server-Sent Events. A download,
        whose bytes arrive continuously, should pass ``transport.timeout`` so a
        dead connection is not waited on forever.

        Never retried. A streaming endpoint here either starts an agent or
        workflow run -- where a replay would start a second one -- or is a
        download whose partial body the caller already holds.
        """
        request_kwargs = endpoint._get_kwargs(*path_args, **kwargs)
        if isinstance(request_kwargs.get("json"), Unset):
            request_kwargs.pop("json")
        client = self.generated.get_httpx_client()
        request = client.build_request(
            **request_kwargs, timeout=self._stream_timeout(read_timeout)
        )
        try:
            response = client.send(request, stream=True)
        except httpx.TimeoutException as exc:
            raise LemmaTimeoutError(str(exc) or "Request timed out") from exc
        except httpx.TransportError as exc:
            raise LemmaConnectionError(str(exc) or "Network request failed") from exc

        _note_latest_cli(response.headers)
        _note_deprecation(response.headers)
        if response.status_code >= 400:
            content = response.read()
            response.close()
            raise self.error_from_response(
                response.status_code, None, content, response.headers
            )
        return response

    def _stream_timeout(self, read_timeout: float | None) -> httpx.Timeout:
        """Connect/write/pool keep the configured timeout; read is the caller's.

        An SSE stream is paced by the server -- the gap between two events is an
        agent thinking, not a stalled socket -- so a read deadline would cut
        every run longer than it short, which is what the buffered path did.
        """
        return httpx.Timeout(self._timeout, read=read_timeout)

    def error_from_response(
        self,
        status_code: int,
        parsed: Any | None,
        content: bytes | bytearray | str | None,
        headers: Any | None = None,
    ) -> LemmaAPIError:
        """Map a failed response onto the SDK's typed error hierarchy.

        Public so the few facades that call httpx directly raise the same
        subclasses (and carry the same `code` / `details` / `X-Request-Id`) as
        every typed call, instead of a bare LemmaAPIError no `except
        LemmaNotFoundError` can catch.
        """
        payload = _to_plain(parsed) if parsed is not None else _parse_content(content)
        message = "Request failed"
        code = None
        details = None
        if isinstance(payload, dict):
            code = payload.get("code")
            details = payload.get("details")
            detail = payload.get("detail")
            if details is None and isinstance(detail, list):
                # FastAPI validation error (422): keep the structured field list in
                # `details` (so clients can render `field: msg`) and use a clean
                # summary message instead of dumping the raw list into the message.
                details = detail
                message = str(payload.get("message") or "Validation error")
            else:
                message = str(payload.get("message") or detail or message)
        elif payload is not None:
            message = str(payload)
        retry_after = None
        request_id = None
        if headers:
            request_id = headers.get("x-request-id")
            if status_code == 429:
                retry_after = _retry_after_seconds(headers.get("retry-after"))
        return api_error(
            status_code,
            message,
            code=code,
            details=details,
            raw_response=payload,
            retry_after=retry_after,
            request_id=request_id,
        )

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: Any = MISSING,
        headers: dict[str, str] | None = None,
    ) -> Any:
        """Raw authenticated request escape hatch (base_url + auth applied).

        Retries and error mapping match the typed resources -- which means a
        gateway error is only replayed for a method that can be replayed
        safely. Returns parsed JSON when the response is JSON, otherwise the
        response text.
        """
        client = self.generated.get_httpx_client()
        kwargs: dict[str, Any] = {}
        if params is not None:
            kwargs["params"] = params
        if json_body is not MISSING:
            kwargs["json"] = json_body
        if headers:
            kwargs["headers"] = headers

        attempt = 0
        while True:
            try:
                response = client.request(method, path, **kwargs)
            except httpx.TimeoutException as exc:
                raise LemmaTimeoutError(str(exc) or "Request timed out") from exc
            except httpx.TransportError as exc:
                raise LemmaConnectionError(
                    str(exc) or "Network request failed"
                ) from exc

            status_code = response.status_code
            _note_latest_cli(response.headers)
            _note_deprecation(response.headers)
            if _should_retry(status_code, method) and attempt < self._max_retries:
                time.sleep(_retry_delay(attempt, response.headers.get("retry-after")))
                attempt += 1
                continue
            if status_code >= 400:
                raise self.error_from_response(
                    status_code, None, response.content, response.headers
                )
            content_type = response.headers.get("content-type", "")
            if "application/json" in content_type:
                return response.json()
            return response.text


def _settle_unset_body(
    endpoint: Any, path_args: tuple[Any, ...], kwargs: dict[str, Any]
) -> None:
    """Send no body, rather than ``UNSET``, when an optional body was left out.

    The generator writes ``_kwargs["json"] = body`` for an optional *nullable*
    body, so an omitted one reaches httpx as the ``UNSET`` sentinel and fails to
    serialise before any request is made (``workflows.create_run`` without
    ``about`` was the reported case). ``None`` is the value those endpoints
    already accept for "no body": httpx sends nothing, and the server reads a
    missing body. Asking ``_get_kwargs`` decides it from what the module would
    actually send, so an endpoint whose generated code already skips an unset
    body is left alone.
    """
    body = kwargs.get("body", MISSING)
    if body is not MISSING and not isinstance(body, Unset):
        return
    build = getattr(endpoint, "_get_kwargs", None)
    if build is None:
        return
    try:
        built = build(*path_args, **kwargs)
    except TypeError:
        # Not this endpoint's signature (a test double, or an argument the
        # real call will reject on its own); the call reports that, not us.
        return
    if isinstance(built, dict) and isinstance(built.get("json"), Unset):
        kwargs["body"] = None


def _endpoint_method(endpoint: Any, *path_args: Any, **kwargs: Any) -> str | None:
    """The HTTP verb a generated endpoint issues, or None when it cannot be read.

    Every generated module builds its request through ``_get_kwargs``, whose
    result carries the verb; the retry loop calls it once per attempt anyway, so
    asking it again on the attempt that failed costs no more than the attempt
    did. ``None`` means "assume not replayable", which only ever costs a retry.
    """
    build = getattr(endpoint, "_get_kwargs", None)
    if build is None:
        return None
    method = build(*path_args, **kwargs).get("method")
    return method if isinstance(method, str) else None


def _should_retry(status_code: int, method: str | None) -> bool:
    """Whether a failed request may be sent again.

    Retrying a write the server is still processing is how one
    ``records.create`` becomes two rows, so a gateway error is replayed only for
    a method that carries no side effect.
    """
    if status_code not in _RETRYABLE_STATUS:
        return False
    if status_code in _ALWAYS_RETRYABLE_STATUS:
        return True
    return method is not None and method.lower() in _REPLAYABLE_METHODS


def _retry_after_seconds(value: Any) -> float | None:
    """Parse a Retry-After header (delta-seconds or HTTP-date) into seconds."""
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except TypeError, ValueError:
        pass
    try:
        parsed = email.utils.parsedate_to_datetime(str(value))
    except TypeError, ValueError:
        return None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return max(0.0, (parsed - datetime.now(timezone.utc)).total_seconds())


def _retry_delay(attempt: int, retry_after: Any = None) -> float:
    """Backoff for retry ``attempt`` (0-based), honoring Retry-After when given."""
    seconds = _retry_after_seconds(retry_after)
    if seconds is not None:
        return min(seconds, 30.0)
    return min(0.5 * (2**attempt), 6.0)


def _to_plain(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, list):
        return [_to_plain(item) for item in value]
    if isinstance(value, dict):
        return {key: _to_plain(item) for key, item in value.items()}
    if hasattr(value, "to_dict"):
        return _to_plain(value.to_dict())
    return value


def _parse_content(content: bytes | bytearray | str | None) -> Any | None:
    if content is None:
        return None
    raw = (
        content.decode("utf-8", errors="replace")
        if isinstance(content, (bytes, bytearray))
        else str(content)
    )
    raw = raw.strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw
