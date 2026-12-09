"""Persistent Python sessions inside a host sandbox.

The ``python.*`` ops of docs/architecture/desktop-host-execution.md §4. The
exec-server on the Mac holds each session: a worker process running the host
pack's own Python (``providers/host_tools``), its namespace kept between calls,
its answers kept by operation id so a retried call is not run twice.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sandbox_runtime.errors import SandboxCapabilityUnsupported, SandboxRejected
from sandbox_runtime.protocol import (
    CreatePythonSessionRequest,
    ExecutePythonRequest,
    PythonExecutionState,
    PythonResult,
    PythonSessionRef,
)

from app.modules.workspace.providers.agent_host_ops import INLINE_DATA_BYTES, _inline
from app.modules.workspace.providers.base import ProviderInstance
from app.modules.workspace.providers.host_tools import host_python_interpreter

#: What an agent is told when it reaches for a persistent Python session on a
#: backend that ships no Python for the Mac (a development backend without a
#: host pack).
PYTHON_ON_HOST_SENTENCE = (
    "Persistent Python sessions are not available when commands run on this "
    "Mac: this Lemma ships no Python runtime for it. Run `python3` "
    "through `exec_command` instead, writing the script to a file if it is "
    "longer than a line."
)

#: The most output one ``python.execute`` answers with: it rides the link
#: inline. Mirrors the exec-server's ``python::MAX_OUTPUT_LIMIT``.
PYTHON_OUTPUT_LIMIT_BYTES = INLINE_DATA_BYTES

#: How long before the op's deadline the Mac stops the code, so its
#: ``timed_out`` answer still arrives before the op itself times out.
_PYTHON_ANSWER_MARGIN_MS = 3_000
#: Less time than this for the code itself is not worth sending the Mac.
_PYTHON_MIN_RUN_MS = 100


def python_timeout_ms(remaining_ms: int) -> int | None:
    """How long the Mac may let the code run, inside ``remaining_ms`` of op.

    Always shorter than the op, so the Mac's ``timed_out`` answer lands before
    the op's own deadline cancels the exchange: the full margin when the
    budget allows, half the budget when it is short. ``None`` when too little
    is left to run anything.
    """
    margin = min(_PYTHON_ANSWER_MARGIN_MS, remaining_ms // 2)
    timeout = remaining_ms - margin
    return timeout if timeout >= _PYTHON_MIN_RUN_MS else None


class AgentHostPythonMixin:
    """Mixed into ``AgentHostSandboxProvider``, which supplies ``_instance_op``."""

    async def _instance_op(
        self,
        instance: ProviderInstance,
        method: str,
        params: dict[str, object],
        *,
        deadline_at: datetime,
    ) -> dict[str, object]:
        raise NotImplementedError

    async def ensure_python_session(
        self, instance: ProviderInstance, request: CreatePythonSessionRequest
    ) -> None:
        await self._instance_op(
            instance,
            "python.ensure",
            {
                "session_id": str(request.session_id),
                "cwd": request.cwd,
                "interpreter": list(_python_interpreter()),
            },
            deadline_at=request.deadline_at,
        )

    async def execute_python(
        self,
        instance: ProviderInstance,
        session: PythonSessionRef,
        request: ExecutePythonRequest,
    ) -> PythonResult:
        """One run of code in the session's interpreter on the Mac.

        The session's folder and interpreter ride along every call, so a Mac
        that lost the session -- the Agent Host restarted -- starts it again
        rather than refusing. The code may run until a moment before the op's
        own deadline; the Mac then stops it and answers ``timed_out`` in time.
        """
        code = request.code.encode("utf-8")
        _inline("the code", code)
        remaining_ms = int(
            (request.deadline_at - datetime.now(timezone.utc)).total_seconds() * 1000
        )
        timeout_ms = python_timeout_ms(remaining_ms)
        if timeout_ms is None:
            return PythonResult(
                operation_id=request.operation_id,
                state=PythonExecutionState.TIMED_OUT,
                stdout="",
                stderr="",
                result=None,
                error_name="TimeoutError",
                error_message="no time was left to run the code",
                traceback=None,
                output_truncated=False,
            )
        result = await self._instance_op(
            instance,
            "python.execute",
            {
                "session_id": str(session.session_id),
                "cwd": session.cwd,
                "interpreter": list(_python_interpreter()),
                "operation_id": str(request.operation_id),
                "code": request.code,
                "environment": [
                    {"name": item.name, "value": item.value}
                    for item in request.environment
                ],
                "output_limit_bytes": min(
                    request.output_limit_bytes, PYTHON_OUTPUT_LIMIT_BYTES
                ),
                "timeout_ms": timeout_ms,
            },
            deadline_at=request.deadline_at,
        )
        return python_result(result, request.operation_id)

    async def delete_python_session(
        self, instance: ProviderInstance, *, session_id: str, deadline_at: datetime
    ) -> None:
        await self._instance_op(
            instance,
            "python.delete",
            {"session_id": session_id},
            deadline_at=deadline_at,
        )


def _python_interpreter() -> tuple[str, ...]:
    """The pack's session command, or the sentence for a backend without one."""
    interpreter = host_python_interpreter()
    if interpreter is None:
        error = SandboxCapabilityUnsupported("python_sessions", kind="Host")
        error.args = (PYTHON_ON_HOST_SENTENCE,)
        raise error
    return interpreter


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def python_result(raw: dict[str, object], operation_id: UUID) -> PythonResult:
    """A ``PythonResult`` from the worker's answer, as the Mac relayed it."""
    try:
        state = PythonExecutionState(str(raw.get("state")))
    except ValueError:
        raise SandboxRejected(
            f"the Mac answered an unknown Python state {raw.get('state')!r}"
        ) from None
    return PythonResult(
        operation_id=operation_id,
        state=state,
        stdout=_text(raw.get("stdout")) or "",
        stderr=_text(raw.get("stderr")) or "",
        result=_text(raw.get("result")),
        error_name=_text(raw.get("error_name")),
        error_message=_text(raw.get("error_message")),
        traceback=_text(raw.get("traceback")),
        output_truncated=raw.get("output_truncated") is True,
    )
