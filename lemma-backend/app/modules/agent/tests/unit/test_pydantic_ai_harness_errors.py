from __future__ import annotations

from types import SimpleNamespace
from uuid import UUID

import pytest
from pydantic_ai.exceptions import (
    ModelHTTPError,
    UnexpectedModelBehavior,
    UsageLimitExceeded,
)

from app.modules.agent.domain.value_objects import AgentEventType
from app.modules.agent.infrastructure.harness.lemma.harness import PydanticAIHarness


@pytest.mark.asyncio
async def test_model_http_error_emits_sanitized_ui_message(monkeypatch) -> None:
    """A 404/500 from the provider must not leak keys or raw bodies to the UI."""
    harness = PydanticAIHarness()
    agent_run_id = UUID("00000000-0000-0000-0000-000000000001")

    async def fake_execute(**_kwargs):
        if False:  # pragma: no cover - makes this an async generator
            yield
        raise ModelHTTPError(
            status_code=404,
            model_name="deepseek-v4-flash",
            body={
                "message": "Model not found",
                "api_key": "sk-secret-should-not-appear",
            },
        )

    monkeypatch.setattr(harness, "_execute", fake_execute)

    events = [
        event
        async for event in harness.run(
            agent=SimpleNamespace(),
            conversation=SimpleNamespace(
                id=UUID("00000000-0000-0000-0000-0000000000aa")
            ),
            messages=[],
            ctx=SimpleNamespace(),
            options=SimpleNamespace(should_stop=None, runtime_profile=None, tools=[]),
            agent_run_id=agent_run_id,
        )
    ]

    assert len(events) == 1
    assert events[0].type == AgentEventType.ERROR
    assert isinstance(events[0].data, str)
    assert "HTTP 404" in events[0].data
    assert "deepseek-v4-flash" not in events[0].data
    assert "sk-secret-should-not-appear" not in events[0].data
    assert "Model not found" not in events[0].data
    assert "not available on this provider" in events[0].data


@pytest.mark.asyncio
async def test_unexpected_model_behavior_emits_sanitized_ui_message(
    monkeypatch,
) -> None:
    """Tool retry exhaustion should not forward the raw exception text."""
    harness = PydanticAIHarness()
    agent_run_id = UUID("00000000-0000-0000-0000-000000000002")

    async def fake_execute(**_kwargs):
        if False:  # pragma: no cover - makes this an async generator
            yield
        raise UnexpectedModelBehavior("Model returned garbage: api_key=super-secret")

    monkeypatch.setattr(harness, "_execute", fake_execute)

    events = [
        event
        async for event in harness.run(
            agent=SimpleNamespace(),
            conversation=SimpleNamespace(
                id=UUID("00000000-0000-0000-0000-0000000000aa")
            ),
            messages=[],
            ctx=SimpleNamespace(),
            options=SimpleNamespace(should_stop=None, runtime_profile=None, tools=[]),
            agent_run_id=agent_run_id,
        )
    ]

    assert len(events) == 1
    assert events[0].type == AgentEventType.ERROR
    assert "super-secret" not in events[0].data
    assert "Please check the agent configuration." in events[0].data


@pytest.mark.asyncio
async def test_usage_limit_exceeded_emits_sanitized_ui_message(monkeypatch) -> None:
    """Usage limit failures should not leak raw provider details."""
    harness = PydanticAIHarness()
    agent_run_id = UUID("00000000-0000-0000-0000-000000000003")

    async def fake_execute(**_kwargs):
        if False:  # pragma: no cover - makes this an async generator
            yield
        raise UsageLimitExceeded("token limit exceeded: secret=abc123")

    monkeypatch.setattr(harness, "_execute", fake_execute)

    events = [
        event
        async for event in harness.run(
            agent=SimpleNamespace(),
            conversation=SimpleNamespace(
                id=UUID("00000000-0000-0000-0000-0000000000aa")
            ),
            messages=[],
            ctx=SimpleNamespace(),
            options=SimpleNamespace(should_stop=None, runtime_profile=None, tools=[]),
            agent_run_id=agent_run_id,
        )
    ]

    assert len(events) == 1
    assert events[0].type == AgentEventType.ERROR
    assert "abc123" not in events[0].data
    assert (
        "Check the model settings for this Lemma (Settings \u2192 Models)."
        in events[0].data
    )


@pytest.mark.asyncio
async def test_generic_exception_emits_sanitized_ui_message(monkeypatch) -> None:
    """Any other exception must not forward raw error text that may contain keys."""
    harness = PydanticAIHarness()
    agent_run_id = UUID("00000000-0000-0000-0000-000000000004")

    async def fake_execute(**_kwargs):
        if False:  # pragma: no cover - makes this an async generator
            yield
        raise RuntimeError("Authorization: Bearer sk-secret-key")

    monkeypatch.setattr(harness, "_execute", fake_execute)

    events = [
        event
        async for event in harness.run(
            agent=SimpleNamespace(),
            conversation=SimpleNamespace(
                id=UUID("00000000-0000-0000-0000-0000000000aa")
            ),
            messages=[],
            ctx=SimpleNamespace(),
            options=SimpleNamespace(should_stop=None, runtime_profile=None, tools=[]),
            agent_run_id=agent_run_id,
        )
    ]

    assert len(events) == 1
    assert events[0].type == AgentEventType.ERROR
    assert "sk-secret-key" not in events[0].data
    assert "Authorization" not in events[0].data
    assert (
        "Check the model settings for this Lemma (Settings \u2192 Models)."
        in events[0].data
    )


def test_provider_error_identifiers_extract_the_code_not_the_prose() -> None:
    """A 400 is undiagnosable without knowing *which* 400 it was.

    The logging contract forbids logging bodies, so only the short enum-like
    identifiers are pulled out — never the message, which echoes the request.
    """
    from app.modules.agent.infrastructure.harness.lemma.provider_error_log import (
        provider_error_identifiers,
    )

    # OpenAI-compatible shape (Fireworks, OpenAI, most gateways).
    kind, code = provider_error_identifiers(
        {
            "error": {
                "type": "invalid_request_error",
                "code": "context_length_exceeded",
                "message": "This model's maximum context length is 128000 tokens",
            }
        }
    )
    assert (kind, code) == ("invalid_request_error", "context_length_exceeded")

    # Anthropic shape puts the envelope type at the top level.
    kind, code = provider_error_identifiers(
        {"type": "error", "error": {"type": "overloaded_error"}}
    )
    assert kind == "overloaded_error"


def test_provider_error_identifiers_refuse_prose_and_secrets() -> None:
    """Anything long enough to be prose is dropped rather than truncated."""
    from app.modules.agent.infrastructure.harness.lemma.provider_error_log import (
        provider_error_identifiers,
    )

    kind, code = provider_error_identifiers(
        {
            "error": {
                "type": "Incorrect API key provided: sk-secret-should-not-appear",
                "code": "a b c",
            }
        }
    )
    assert kind is None
    assert code is None
    assert provider_error_identifiers("not a dict") == (None, None)
    assert provider_error_identifiers(None) == (None, None)


def test_quota_exhaustion_reads_as_a_limit_not_a_misconfiguration() -> None:
    """154 runs a week hit this; "check the configuration" sent people hunting
    a bug in a system that was working exactly as designed."""
    import httpx2

    from app.modules.agent.services.run_finalizer import run_failure_message
    from app.modules.usage.domain.errors import UsageLimitExceededError

    quota = run_failure_message(UsageLimitExceededError("over limit"))
    assert "usage allowance" in quota
    assert "runtime configuration" not in quota

    dropped = run_failure_message(httpx2.ReadError("connection reset"))
    assert "Nothing you sent was lost" in dropped

    generic = run_failure_message(ValueError("something else"))
    assert "The run failed" in generic


def test_a_fault_in_lemma_itself_does_not_blame_the_model_settings() -> None:
    """A package missing from the install failed every Desktop turn and every
    plugin import with "check the model settings" -- on a Claude Code runtime
    that has no model settings to check."""
    from app.modules.agent.services.run_finalizer import run_failure_message

    missing = run_failure_message(
        ImportError("DOCUMENT_PROCESSOR is set to 'xberg' but it is not installed")
    )
    assert "inside Lemma itself" in missing
    assert "model settings" not in missing
    assert "xberg" not in missing

    unknown = run_failure_message(RuntimeError("Authorization: Bearer sk-secret"))
    assert "model settings" in unknown


class TestAProviderRefusalSaysWhichRefusalItWas:
    """401, 404 and a context overflow all read as one sentence telling the
    reader to check the runtime configuration, which is the right action for
    none of them. The identifiers that separate them are already pulled out of
    the body for the log line and were then discarded.
    """

    def _message(self, status_code: int, body: object) -> str:
        from app.modules.agent.infrastructure.harness.lemma.run_failure_classification import (
            classify_run_failure,
        )

        return classify_run_failure(
            ModelHTTPError(status_code=status_code, model_name="m", body=body)
        ).message

    def test_a_rejected_credential_says_so(self) -> None:
        message = self._message(401, {"error": {"type": "authentication_error"}})

        assert "rejected" in message
        assert "API key" in message
        # Where the key is fixed, not a term of art for it.
        assert "Settings \u2192 Models" in message

    def test_a_forbidden_credential_reads_the_same_way(self) -> None:
        assert "rejected this model's API key" in self._message(403, {})

    def test_an_unknown_model_names_the_choice_to_change(self) -> None:
        message = self._message(404, {"error": {"type": "not_found_error"}})

        assert "not available on this provider" in message
        assert "Pick another model" in message

    def test_a_context_overflow_says_the_conversation_is_too_long(self) -> None:
        message = self._message(
            400,
            {
                "error": {
                    "type": "invalid_request_error",
                    "code": "context_length_exceeded",
                }
            },
        )

        assert "too long for the model's context window" in message
        assert "Start a new conversation" in message

    def test_an_unrecognised_400_still_falls_back(self) -> None:
        """The generic sentence is right when nothing identifies the failure."""
        message = self._message(400, {"error": {"type": "invalid_request_error"}})

        assert "HTTP 400" in message
        assert (
            "Check the model settings for this Lemma (Settings \u2192 Models)."
            in message
        )

    def test_no_provider_prose_reaches_the_reader(self) -> None:
        message = self._message(
            401,
            {
                "error": {
                    "type": "authentication_error",
                    "message": "Incorrect API key provided: sk-secret",
                }
            },
        )

        assert "sk-secret" not in message


class TestAFailureMessageNamesOnlyControlsThatWork:
    """Retry accepts a failed run only while it holds nothing but user
    messages, and `last_run_retryable` answers the same question -- so on the
    two failures that used to advertise it, the button is both refused and not
    offered. Naming it sent people to a control that answers 409.
    """

    def _message(self, exc: Exception) -> str:
        from app.modules.agent.infrastructure.harness.lemma.run_failure_classification import (
            classify_run_failure,
        )

        return classify_run_failure(exc).message

    def test_a_dropped_stream_does_not_advertise_retry(self) -> None:
        import httpx2

        message = self._message(httpx2.ReadError("connection reset"))

        assert "Retry" not in message
        assert "send another message" in message

    def test_a_part_way_cancellation_does_not_advertise_retry(self) -> None:
        from app.modules.agent.infrastructure.harness.lemma.retry import (
            HarnessDriverCancelled,
        )

        message = self._message(HarnessDriverCancelled("driver went away"))

        assert "Retry" not in message
        assert "send another message" in message

    def test_the_finalizer_says_the_same_thing(self) -> None:
        """Two modules write this sentence for the same failure; only one of
        them having been softened is how they drift back apart."""
        import httpx2

        from app.modules.agent.services.run_finalizer import run_failure_message

        message = run_failure_message(httpx2.ReadError("connection reset"))

        assert "Retry" not in message
        assert "send another message" in message


def test_a_switched_off_linux_sandbox_says_so_rather_than_blaming_the_model() -> None:
    """With Desktop's VM off, the refusal read "check the model settings", with
    a button to them, on a run whose model was fine."""
    from app.modules.agent.services.run_finalizer import (
        run_failure_code,
        run_failure_message,
    )
    from app.modules.workspace.contracts.linux_sandbox import LinuxSandboxOff

    message = run_failure_message(LinuxSandboxOff())
    assert "Linux sandbox" in message
    assert "Settings → Models" not in message
    assert run_failure_code(LinuxSandboxOff()) == "MACHINE_LINUX_SANDBOX_OFF"
