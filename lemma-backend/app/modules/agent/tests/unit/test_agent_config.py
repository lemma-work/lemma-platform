"""Golden test for agent config: env-var names + defaults preserved."""

from __future__ import annotations

import pytest

from app.core.domain.generation import ReasoningEffort

from app.core.config import reveal_secret
from app.modules.agent.domain.tool_profile import ToolProfile
from app.modules.agent.config import AgentSettings

pytestmark = pytest.mark.unit

EXPECTED = [
    # The run budget: the backstop a run stops at, not a schedule it works to.
    # Pinned here like every other setting because these are contract numbers a
    # deployment tunes, not internal constants — and pinned especially because
    # lowering one quietly is how a limit meant for a runaway starts cutting off
    # ordinary long work instead.
    ("agent_run_budget_model_requests", "AGENT_RUN_BUDGET_MODEL_REQUESTS", 500),
    (
        "agent_run_budget_wall_clock_seconds",
        "AGENT_RUN_BUDGET_WALL_CLOCK_SECONDS",
        7200.0,
    ),
    ("agent_run_budget_tool_failures", "AGENT_RUN_BUDGET_TOOL_FAILURES", 15),
    ("agent_run_budget_repeated_calls", "AGENT_RUN_BUDGET_REPEATED_CALLS", 10),
    (
        "agent_run_budget_unattended_wall_clock_seconds",
        "AGENT_RUN_BUDGET_UNATTENDED_WALL_CLOCK_SECONDS",
        7200.0,
    ),
    ("agent_run_warn_at", "AGENT_RUN_WARN_AT", 0.8),
    # How often a run looks for a stop or a steer nobody signalled to it.
    (
        "agent_run_control_backstop_seconds",
        "AGENT_RUN_CONTROL_BACKSTOP_SECONDS",
        15.0,
    ),
    # How long an Agent Host turn may hold its worker parked on a person.
    (
        "agent_host_parked_window_seconds",
        "AGENT_HOST_PARKED_WINDOW_SECONDS",
        600.0,
    ),
    (
        "agent_run_stop_poll_interval_seconds",
        "AGENT_RUN_STOP_POLL_INTERVAL_SECONDS",
        1.0,
    ),
    (
        "agent_context_brief_cache_ttl_seconds",
        "AGENT_CONTEXT_BRIEF_CACHE_TTL_SECONDS",
        60,
    ),
    ("agent_memory_index_max_chars", "AGENT_MEMORY_INDEX_MAX_CHARS", 2000),
    ("agent_attached_document_max_chars", "AGENT_ATTACHED_DOCUMENT_MAX_CHARS", 24000),
    ("agent_memory_section_max_chars", "AGENT_MEMORY_SECTION_MAX_CHARS", 6000),
    ("agent_memory_file_max_chars", "AGENT_MEMORY_FILE_MAX_CHARS", 8000),
    (
        "agent_memory_brief_cache_ttl_seconds",
        "AGENT_MEMORY_BRIEF_CACHE_TTL_SECONDS",
        60,
    ),
    ("agent_tool_profile", "AGENT_TOOL_PROFILE", ToolProfile.TODAY),
    ("agent_memory_after_turn", "AGENT_MEMORY_AFTER_TURN", True),
    ("agent_memory_pass_model", "AGENT_MEMORY_PASS_MODEL", None),
    ("function_run_poll_interval_seconds", "FUNCTION_RUN_POLL_INTERVAL_SECONDS", 0.5),
    ("conversation_title_model", "CONVERSATION_TITLE_MODEL", None),
    ("vision_model", "VISION_MODEL", None),
    ("image_model", "IMAGE_MODEL", None),
    ("history_summarization_model", "HISTORY_SUMMARIZATION_MODEL", None),
    ("agent_model_context_windows", "AGENT_MODEL_CONTEXT_WINDOWS", ""),
    (
        "agent_default_context_window_tokens",
        "AGENT_DEFAULT_CONTEXT_WINDOW_TOKENS",
        128_000,
    ),
    ("agent_model_stream_max_attempts", "AGENT_MODEL_STREAM_MAX_ATTEMPTS", 3),
    (
        "agent_model_http_connect_timeout_seconds",
        "AGENT_MODEL_HTTP_CONNECT_TIMEOUT_SECONDS",
        10.0,
    ),
    (
        "agent_model_http_read_timeout_seconds",
        "AGENT_MODEL_HTTP_READ_TIMEOUT_SECONDS",
        180.0,
    ),
    (
        "agent_model_stream_first_chunk_timeout_seconds",
        "AGENT_MODEL_STREAM_FIRST_CHUNK_TIMEOUT_SECONDS",
        60.0,
    ),
    (
        "agent_model_stream_idle_timeout_seconds",
        "AGENT_MODEL_STREAM_IDLE_TIMEOUT_SECONDS",
        60.0,
    ),
    (
        "agent_history_compaction_timeout_seconds",
        "AGENT_HISTORY_COMPACTION_TIMEOUT_SECONDS",
        120.0,
    ),
    (
        "agent_model_stream_total_timeout_seconds",
        "AGENT_MODEL_STREAM_TOTAL_TIMEOUT_SECONDS",
        900.0,
    ),
    ("agent_model_http_max_connections", "AGENT_MODEL_HTTP_MAX_CONNECTIONS", 100),
    ("widget_url_expiry_seconds", "WIDGET_URL_EXPIRY_SECONDS", 1800),
    ("speech_provider", "SPEECH_PROVIDER", "auto"),
    ("deepgram_api_key", "DEEPGRAM_API_KEY", None),
    ("speech_stt_language", "SPEECH_STT_LANGUAGE", "multi"),
    ("speech_tts_voice", "SPEECH_TTS_VOICE", "aura-2-thalia-en"),
    ("speech_tts_bitrate", "SPEECH_TTS_BITRATE", 48000),
    ("web_fetch_impersonate_browser", "WEB_FETCH_IMPERSONATE_BROWSER", True),
]
FACTORY_FIELDS = {"local_agent_runtime_config_path"}
# An enum, so the generic "sentinel" override cannot exercise it; read from
# its environment variable in `test_reasoning_effort_reads_its_env_var`.
ENUM_FIELDS = {"lemma_openai_reasoning_effort"}


def _clear(monkeypatch):
    for _, env, _default in EXPECTED:
        monkeypatch.delenv(env, raising=False)


# Moved out of `app/core/config.py`. Listed here for the same reason as
# everything above: the field set is exact, so a field arriving or leaving
# has to be a decision. Defaults transcribed from core before the move and
# checked against it -- all nine came across unchanged.
#
# `lemma_openai_api_key` and `lemma_openai_base_url` are NOT here: core
# embeddings, datastore's reranker and a catalog script read them too, so
# they are shared credentials rather than the agent module's.
MOVED_FROM_CORE = [
    ("lemma_anthropic_api_key", "LEMMA_ANTHROPIC_API_KEY", None),
    (
        "lemma_anthropic_base_url",
        "LEMMA_ANTHROPIC_BASE_URL",
        "https://api.anthropic.com",
    ),
    (
        "lemma_anthropic_default_model",
        "LEMMA_ANTHROPIC_DEFAULT_MODEL",
        "claude-sonnet-4-5",
    ),
    (
        "lemma_anthropic_model_names",
        "LEMMA_ANTHROPIC_MODEL_NAMES",
        "claude-sonnet-4-5,claude-haiku-4-5",
    ),
    ("lemma_default_model_type", "LEMMA_DEFAULT_MODEL_TYPE", "openai_compat"),
    ("lemma_additional_system_model_types", "LEMMA_ADDITIONAL_SYSTEM_MODEL_TYPES", ""),
    ("lemma_llm_caching_enabled", "LEMMA_LLM_CACHING_ENABLED", True),
    ("lemma_openai_default_model", "LEMMA_OPENAI_DEFAULT_MODEL", ""),
    ("lemma_openai_model_names", "LEMMA_OPENAI_MODEL_NAMES", ""),
    ("lemma_openai_vision_model_names", "LEMMA_OPENAI_VISION_MODEL_NAMES", ""),
    ("lemma_openai_reasoning_model_names", "LEMMA_OPENAI_REASONING_MODEL_NAMES", ""),
    ("lemma_google_api_key", "LEMMA_GOOGLE_API_KEY", None),
    ("lemma_google_vertex_project", "LEMMA_GOOGLE_VERTEX_PROJECT", None),
    ("lemma_google_vertex_location", "LEMMA_GOOGLE_VERTEX_LOCATION", "global"),
    (
        "lemma_google_service_account_json",
        "LEMMA_GOOGLE_SERVICE_ACCOUNT_JSON",
        None,
    ),
    ("lemma_google_default_model", "LEMMA_GOOGLE_DEFAULT_MODEL", "gemini-4-hydrogen"),
    (
        "lemma_google_model_names",
        "LEMMA_GOOGLE_MODEL_NAMES",
        "gemini-4-hydrogen,gemini-4-argon,gemini-4-carbon,gemini-3.8-flash",
    ),
    (
        "lemma_google_image_model_names",
        "LEMMA_GOOGLE_IMAGE_MODEL_NAMES",
        "gemini-3.1-flash-image",
    ),
]


def test_agent_settings_defaults():
    # Declared defaults only — immune to a developer's local .env / os.environ.
    for field, _env, default in EXPECTED:
        assert AgentSettings.model_fields[field].default == default, field


def test_agent_settings_field_set_is_exact():
    assert set(AgentSettings.model_fields) == {
        *(f for f, _e, _d in EXPECTED),
        *(f for f, _e, _d in MOVED_FROM_CORE),
        *FACTORY_FIELDS,
        *ENUM_FIELDS,
    }


@pytest.mark.parametrize(
    "raw,expected",
    [("low", ReasoningEffort.LOW), (" HIGH ", ReasoningEffort.HIGH), ("", None)],
)
def test_reasoning_effort_reads_its_env_var(monkeypatch, raw, expected):
    """Blank is unset, as an empty variable in a deployment manifest means."""
    monkeypatch.setenv("LEMMA_OPENAI_REASONING_EFFORT", raw)
    assert AgentSettings().lemma_openai_reasoning_effort == expected


def test_an_unknown_reasoning_effort_fails_at_startup(monkeypatch):
    monkeypatch.setenv("LEMMA_OPENAI_REASONING_EFFORT", "extreme")
    with pytest.raises(ValueError):
        AgentSettings()


def test_agent_runtime_config_path_default_and_env(monkeypatch):
    field = AgentSettings.model_fields["local_agent_runtime_config_path"]
    assert field.default_factory is not None
    assert field.default_factory().endswith("/.local/lemma/agent-runtime.json")
    monkeypatch.setenv("LOCAL_AGENT_RUNTIME_CONFIG_PATH", "/tmp/runtime.json")
    assert AgentSettings().local_agent_runtime_config_path == "/tmp/runtime.json"


def _override_for(default, field) -> tuple[str, object]:
    """An env value that differs from the declared default.

    Differing is the point: if the override matched the default, the assertion
    would pass just as well when the variable was never consulted at all.
    """
    # Before the numeric case, because `isinstance(True, int)` is True in
    # Python — a flag would otherwise be handed "123" to parse.
    if isinstance(default, bool):
        return "false", False
    if isinstance(default, (int, float)):
        return "123", float(123) if isinstance(default, float) else 123
    if field == "speech_provider":
        return "deepgram", "deepgram"
    if field == "agent_tool_profile":
        return "core_cli", ToolProfile.CORE_CLI
    return "sentinel", "sentinel"


@pytest.mark.parametrize("field,env,default", EXPECTED)
def test_agent_settings_reads_legacy_env_var(monkeypatch, field, env, default):
    _clear(monkeypatch)
    raw, expected = _override_for(default, field)
    monkeypatch.setenv(env, raw)
    # Secret settings (provider API keys) are SecretStr so a traceback or repr
    # cannot print them; compare what they hold.
    assert reveal_secret(getattr(AgentSettings(), field)) == expected


def test_the_deepgram_key_never_prints(monkeypatch):
    monkeypatch.setenv("DEEPGRAM_API_KEY", "do-not-print-me")

    loaded = AgentSettings()

    assert reveal_secret(loaded.deepgram_api_key) == "do-not-print-me"
    assert "do-not-print-me" not in repr(loaded)
