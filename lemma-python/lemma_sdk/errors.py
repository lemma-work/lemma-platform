from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class LemmaError(Exception):
    """Base exception for the Lemma SDK."""


class LemmaDeprecationWarning(UserWarning):
    """A call the server still serves but will stop serving.

    A ``UserWarning``, not a ``DeprecationWarning``: Python hides the latter
    outside ``__main__``, and the code calling a deprecated route is nearly
    always a pod function or an agent's script, which is exactly who has to
    see it. The message says what to call instead.
    """


class LemmaConfigError(LemmaError):
    """Raised when SDK configuration is missing or invalid."""


class LemmaInvalidIdError(LemmaError, ValueError):
    """An id that is not one: Lemma's ids are UUIDs.

    Raised before any request is made. Still a ``ValueError``, so code that
    caught the bare ``UUID()`` failure keeps working; the message says what was
    given and what an id looks like, where Python's said "badly formed
    hexadecimal UUID string"."""

    def __init__(self, value: object) -> None:
        self.value = value
        super().__init__(
            f"{str(value)!r} is not an id: Lemma ids are UUIDs, "
            "like 0190f2c4-6a1e-7b3d-9c2a-4e5f6a7b8c9d."
        )


@dataclass
class LemmaAPIError(LemmaError):
    status_code: int
    message: str
    code: str | None = None
    details: Any | None = None
    raw_response: Any | None = None
    request_id: str | None = None

    @property
    def connect_url(self) -> str | None:
        """Where to connect or reconnect the account a connector needs.

        Set on ``CONNECTION_REQUIRED`` and ``REAUTH_REQUIRED`` refusals (the
        latter only for the account's owner, the one person who can fix it).
        """
        if isinstance(self.details, dict):
            url = self.details.get("connect_url")
            if isinstance(url, str) and url:
                return url
        return None

    def __str__(self) -> str:
        prefix = f"[{self.status_code}]"
        code = f" {self.code}:" if self.code else ""
        link = f" Connect at {self.connect_url}" if self.connect_url else ""
        suffix = f" (request_id={self.request_id})" if self.request_id else ""
        return f"{prefix}{code} {self.message}{link}{suffix}"


# Typed subclasses so callers can `except LemmaNotFoundError` / `except
# LemmaRateLimitError` instead of switching on status_code. Every one is still a
# LemmaAPIError, so existing `except LemmaAPIError` handlers keep working.
class LemmaAuthError(LemmaAPIError):
    """401 — session missing or expired."""


class LemmaPermissionError(LemmaAPIError):
    """403 — authenticated but not permitted (often an RLS/grant denial)."""


class LemmaNotFoundError(LemmaAPIError):
    """404 — resource not found."""


class LemmaConflictError(LemmaAPIError):
    """409 — conflict (e.g. duplicate name)."""


@dataclass
class LemmaRateLimitError(LemmaAPIError):
    """429 — rate limited. ``retry_after`` is the server-advised wait in seconds.

    A real dataclass field (not a bare class attribute) so it participates in the
    generated ``__init__``/``__repr__``/``__eq__`` like the inherited fields."""

    retry_after: float | None = None


class LemmaServerError(LemmaAPIError):
    """5xx — server-side error."""


class LemmaConnectionError(LemmaError):
    """Transport-level failure (connection refused, DNS, reset) — no HTTP status."""


class LemmaTimeoutError(LemmaConnectionError):
    """Request exceeded the configured timeout."""


_STATUS_ERRORS: dict[int, type[LemmaAPIError]] = {
    401: LemmaAuthError,
    403: LemmaPermissionError,
    404: LemmaNotFoundError,
    409: LemmaConflictError,
    429: LemmaRateLimitError,
}


def api_error(
    status_code: int,
    message: str,
    *,
    code: str | None = None,
    details: Any | None = None,
    raw_response: Any | None = None,
    retry_after: float | None = None,
    request_id: str | None = None,
) -> LemmaAPIError:
    """Build the most specific LemmaAPIError subclass for an HTTP status."""
    cls = _STATUS_ERRORS.get(status_code)
    if cls is None:
        cls = LemmaServerError if status_code >= 500 else LemmaAPIError
    fields: dict[str, Any] = {
        "status_code": status_code,
        "message": message,
        "code": code,
        "details": details,
        "raw_response": raw_response,
        "request_id": request_id,
    }
    # Only LemmaRateLimitError carries the extra dataclass field; the other
    # subclasses inherit the base __init__ and don't accept retry_after.
    if cls is LemmaRateLimitError:
        return cls(**fields, retry_after=retry_after)
    return cls(**fields)


class FunctionRunFailed(LemmaError):
    """A function run finished FAILED (or CANCELLED).

    Raised by ``functions.run`` and ``functions.runs.wait`` instead of handing
    back a run the caller must remember to check. ``run`` is the whole run;
    ``logs`` is what the function printed before it failed -- kept when a run
    is stopped at its deadline.
    """

    def __init__(self, run: Any) -> None:
        self.run = run
        self.run_id = str(getattr(run, "id", "") or "")
        status = getattr(run, "status", None)
        self.status = str(getattr(status, "value", status) or "")
        self.error: str | None = getattr(run, "error", None) or None
        self.logs: str | None = getattr(run, "logs", None) or None
        super().__init__(
            f"function run {self.run_id} {self.status or 'FAILED'}: "
            f"{self.error or 'no error was recorded'}"
        )
