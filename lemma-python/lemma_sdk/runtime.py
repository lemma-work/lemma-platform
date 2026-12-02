from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from datetime import datetime, timezone
import os
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, PrivateAttr


@dataclass(slots=True)
class FunctionInvocationBinding:
    base_url: str
    token: str
    pod_id: UUID
    organization_id: UUID | None = None
    run_id: UUID | None = None
    _resources: list[Any] = field(default_factory=list, repr=False)

    def register(self, resource: Any) -> Any:
        self._resources.append(resource)
        return resource

    def close(self) -> None:
        while self._resources:
            resource = self._resources.pop()
            close = getattr(resource, "close", None)
            if close is not None:
                close()


_FUNCTION_INVOCATION: ContextVar[FunctionInvocationBinding | None] = ContextVar(
    "lemma_function_invocation",
    default=None,
)


def current_function_invocation() -> FunctionInvocationBinding | None:
    return _FUNCTION_INVOCATION.get()


@contextmanager
def function_invocation_scope(binding: FunctionInvocationBinding):
    token: Token[FunctionInvocationBinding | None] = _FUNCTION_INVOCATION.set(binding)
    try:
        yield binding
    finally:
        try:
            binding.close()
        finally:
            _FUNCTION_INVOCATION.reset(token)


class FunctionContext(BaseModel):
    """Runtime context passed to Lemma functions."""

    pod_id: UUID
    function_id: str
    #: The member the run acts for. ``None`` when the function runs for one of
    #: the pod's contacts, as its own workload with no member behind it.
    user_id: UUID | None = None
    user_email: str | None = None
    #: The member's name as Lemma shows it ("Ada Lovelace"). ``None`` when the
    #: run has no member behind it or the member gave no name -- greet by
    #: ``user_email`` then.
    user_name: str | None = None
    #: The contact the run serves, when a contact's conversation called it.
    contact_id: UUID | None = None
    config: Any = None
    #: When the run is stopped: cancelled (``CancelledError`` in async code,
    #: ``TimeoutError`` raised where it stands otherwise) so it can still report
    #: what it logged. Finish, or save progress, before it. A run that keeps
    #: going is killed a few seconds later. ``None`` on a runtime too old to say.
    deadline: datetime | None = None
    model_config = ConfigDict(arbitrary_types_allowed=True)
    _pod: Any = PrivateAttr(default=None)

    def model_post_init(self, _context: Any) -> None:
        if self.deadline is None:
            # A runtime that sets only the environment still has a deadline.
            self.deadline = _deadline_from_env()

    def remaining_seconds(self) -> float | None:
        """Seconds until :attr:`deadline`, never negative; ``None`` with none."""
        if self.deadline is None:
            return None
        deadline = self.deadline
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        return max(0.0, (deadline - datetime.now(timezone.utc)).total_seconds())

    @property
    def pod(self) -> Any:
        if self._pod is not None:
            return self._pod
        binding = current_function_invocation()
        if binding is None:
            raise RuntimeError("ctx.pod is available only during function execution")
        if binding.pod_id != self.pod_id:
            raise RuntimeError("function invocation pod does not match its context")
        from .pod import Pod

        self._pod = binding.register(
            Pod(
                pod_id=str(binding.pod_id),
                org_id=(
                    str(binding.organization_id)
                    if binding.organization_id is not None
                    else None
                ),
                base_url=binding.base_url,
                token=binding.token,
            )
        )
        return self._pod

    @property
    def machines(self) -> Any:
        """The machines this run may use, as the run's own identity.

        ``pod:<name>`` refers to this function's pod. The same object as
        ``ctx.pod.machines``, and closed with the invocation like :attr:`pod`.
        """
        if self._pod is None and current_function_invocation() is None:
            raise RuntimeError(
                "ctx.machines is available only during function execution"
            )
        return self.pod.machines


def _deadline_from_env() -> datetime | None:
    """``LEMMA_FUNCTION_DEADLINE`` as an ISO timestamp or epoch seconds."""
    raw = os.environ.get("LEMMA_FUNCTION_DEADLINE", "").strip()
    if not raw:
        return None
    try:
        return datetime.fromtimestamp(float(raw), tz=timezone.utc)
    except ValueError:
        pass
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


__all__ = [
    "FunctionContext",
    "FunctionInvocationBinding",
    "current_function_invocation",
    "function_invocation_scope",
]
