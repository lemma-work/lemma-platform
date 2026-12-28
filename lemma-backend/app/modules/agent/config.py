"""Agent module configuration.

Field names are unchanged from the former monolithic ``Settings`` so the
environment variables resolve identically (``WIDGET_URL_SECRET``,
``DEEPGRAM_API_KEY``, …).

NOTE: the server-provided system LLM *model profile* (``LEMMA_*``), web search
(``WEB_SEARCH_*``) and embeddings (``EMBEDDING_*``) stay in core config — they
are cross-cutting platform capabilities consumed by ``app/core/*``, scripts and
the test harness, not purely agent-internal.
"""

from pathlib import Path
from typing import Literal, Optional

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from app.core.domain.generation import ReasoningEffort
from app.core.settings_env import dotenv_path
from app.modules.agent.domain.tool_profile import ToolProfile


def _default_local_runtime_config_path() -> str:
    return str(
        Path(__file__).resolve().parents[4] / ".local" / "lemma" / "agent-runtime.json"
    )


class AgentSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=dotenv_path(),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Run budget -------------------------------------------------------
    # Backstops for a run that has stopped making progress, not a schedule for
    # one that is working. Long work is wanted: a run that spends an hour and
    # comes back with the thing asked for is a success, and nothing here should
    # hurry it. So these sit far out — where only a run going round in circles
    # arrives — rather than anywhere an ordinary long task would reach.
    #
    # Contract numbers, so they live here rather than in a comment. A deployment
    # whose work is longer still raises them; setting one to 0 switches that
    # dimension off entirely. Cost control is not their job: spend is capped per
    # organization, and these exist so a stuck run does not sit there burning
    # that cap with nothing to show.
    agent_run_budget_model_requests: int = Field(
        default=500,
        description=(
            "Model requests one run may make before pausing to ask whether to "
            "continue. 0 disables the check. Compaction is excluded: harness "
            "bookkeeping must not spend the agent's allowance."
        ),
    )
    agent_run_budget_wall_clock_seconds: float = Field(
        default=7200.0,
        description=(
            "Seconds one run may take before pausing to ask whether to continue. "
            "Catches the run that waits rather than loops, where every call is "
            "cheap and a request count never trips. 0 disables the check."
        ),
    )
    agent_run_budget_tool_failures: int = Field(
        default=15,
        description=(
            "Consecutive failing tool calls before pausing to ask. Counted "
            "consecutively, so a success anywhere clears it — and set well above "
            "the friction of ordinary exploration, where a run legitimately "
            "probes several paths that are not there before finding the one "
            "that is. 0 disables the check."
        ),
    )
    agent_run_budget_repeated_calls: int = Field(
        default=10,
        description=(
            "The same tool call, with the same arguments and the same result, "
            "this many times in a row before pausing to ask; the run is told at "
            "the warning fraction first. Above the few repeats of polling work "
            "that is still going, far below the request ceiling a loop otherwise "
            "runs to. 0 disables the check."
        ),
    )
    agent_run_budget_unattended_wall_clock_seconds: float = Field(
        default=7200.0,
        description=(
            "The wall-clock ceiling for a run nobody is watching — a schedule, a "
            "surface, an automation. Its own setting because nobody is waiting "
            "on it, so a deployment may want to let it run longer; the default "
            "matches the interactive one rather than assuming that. 0 disables "
            "the check."
        ),
    )
    agent_run_warn_at: float = Field(
        default=0.8,
        description=(
            "Fraction of a run ceiling at which the run is told it is getting "
            "close — each budget dimension, and the history size that triggers "
            "compaction. Warned once each. Arriving unannounced turns a "
            "backstop into a trap: the run is cut off, or quietly loses detail, "
            "instead of landing what it has. Outside (0, 1) switches the "
            "warnings off."
        ),
    )

    # A remote harness cannot end its turn from inside a tool call, so an
    # `ask_user` or approval it raises is parked: the run stays RUNNING, and its
    # worker job with it, while the person decides. Pauses never expire and
    # nothing reminds anyone, so that wait can last hours -- holding a worker
    # slot, swallowing every message typed meanwhile into a turn that cannot
    # read them, and dying as "interrupted" at the next deploy. A person who
    # answers within minutes is still answered inside the turn; past this, the
    # turn is ended as WAITING and the answer resumes a fresh run.
    agent_host_parked_window_seconds: float = Field(
        default=600.0,
        description=(
            "Seconds an Agent Host run may hold its turn open on a question or "
            "approval before it is ended as WAITING and the answer is left to "
            "resume a new run. Kept well inside the host's own 30-minute "
            "permission timeout. 0 disables it."
        ),
    )

    agent_run_stop_poll_interval_seconds: float = Field(
        default=1.0,
        description="Minimum interval between database polls of an agent run's stop flag.",
    )
    agent_run_control_backstop_seconds: float = Field(
        default=15.0,
        description=(
            "How often a run looks for a stop or a steered message nobody "
            "signalled to it (a lost live signal): the pushed path's backstop."
        ),
    )
    agent_context_brief_cache_ttl_seconds: int = Field(
        default=60,
        description="TTL for cached rendered agent runtime-context briefs; zero disables caching.",
    )
    agent_memory_index_max_chars: int = Field(
        default=2000,
        description=(
            "Per-scope cap on the AGENTS.md text spliced into the runtime "
            "brief; the rest is truncated at a line boundary with a marker."
        ),
    )
    agent_attached_document_max_chars: int = Field(
        default=24000,
        description=(
            "Cap on the text of the doc a conversation is attached to, placed "
            "in the prompt each run so the agent need not read it first; zero "
            "disables the section."
        ),
    )
    agent_memory_section_max_chars: int = Field(
        default=6000,
        description=(
            "Cap on the whole rendered memory section of the runtime brief, "
            "spent narrowest-scope-first."
        ),
    )
    agent_memory_file_max_chars: int = Field(
        default=8000,
        description=(
            "Size past which a write to a memory topic or journal file is "
            "answered with a warning to condense it. Memory files are read back "
            "into later runs, so their size is paid again every time."
        ),
    )
    agent_memory_brief_cache_ttl_seconds: int = Field(
        default=60,
        description=(
            "TTL for the cached memory section of the runtime brief; zero "
            "disables caching. Writes invalidate it, so this is only the "
            "backstop for an invalidation that never arrived."
        ),
    )
    agent_tool_profile: ToolProfile = Field(
        default=ToolProfile.TODAY,
        description=(
            "Toolset experiment scaffolding: the tool surface the pod's own "
            "assistant gets -- today, direct, core_cli or core_native "
            "(domain/tool_profile). Recorded on each run that gets another one. "
            "Deleted once the experiment picks the default."
        ),
    )
    agent_memory_after_turn: bool = Field(
        default=True,
        description=(
            "Whether a run a person is waiting on leaves memory to a pass after "
            "it ends instead of saving it before answering. Off, every run "
            "saves memory in the turn again and no pass is queued."
        ),
    )
    agent_memory_pass_model: str | None = Field(
        default=None,
        description=(
            "Optional model, on the system provider, for the memory pass that "
            "follows a turn. Defaults to the run's own model, so the turn goes "
            "to no provider it had not already gone to -- and the pass, which "
            "reads the whole turn plus the memory brief to usually conclude "
            "nothing, costs a multiple of a short turn on an expensive model. "
            "A small model is cheaper; it may also keep less."
        ),
    )
    function_run_poll_interval_seconds: float = Field(
        default=0.5,
        description="Interval an agent tool waits between function-run status polls.",
    )
    conversation_title_model: str | None = Field(
        default=None,
        description="Optional model used to generate conversation titles.",
    )
    vision_model: str | None = Field(
        default=None,
        description=(
            "Model used to look at images on behalf of agents whose own model "
            "cannot. Must be a model this deployment lists as accepting images. "
            "Unset means agents on text-only models cannot see images at all."
        ),
    )
    image_model: str | None = Field(
        default=None,
        description=(
            "Model the generate_image tool draws with, on the system provider. "
            "Must be one the deployment lists as an image model "
            "(LEMMA_GOOGLE_IMAGE_MODEL_NAMES). Unset uses the first such model; "
            "with no system provider, a workspace provider's image model."
        ),
    )
    history_summarization_model: str | None = Field(
        default=None,
        description=(
            "Optional model used to compact conversation history. Defaults to "
            "the run's own model, which makes every compaction a large request "
            "on the most expensive model in play. A smaller model is cheaper, "
            "but weigh it knowing what it buys: past the first compaction the "
            "summary is the only memory the run has of its early work, a long "
            "run rewrites it repeatedly, and whatever a weaker model drops on "
            "one pass is gone from every pass after it."
        ),
    )
    agent_history_compaction_timeout_seconds: float = Field(
        default=120.0,
        description=(
            "How long one attempt at summarizing a run's history may take. The "
            "summary is requested without streaming, so nothing else bounds the "
            "wait for its answer but the per-chunk read timeout, and the run "
            "waits on it. An attempt that times out is tried once more; if that "
            "fails too, the history is left as it was while it still fits, and "
            "replaced by a notice only past the hard ceiling. 0 disables it."
        ),
    )
    agent_model_context_windows: str = Field(
        default="",
        description=(
            "Per-model context windows an operator declares, as comma-separated "
            "`name=tokens` pairs (e.g. 'claude-sonnet-4=200000,kimi-k3=131072'). "
            "Used where a provider's /models payload does not advertise one, "
            "which is most of them. Unlisted models use the default below."
        ),
    )
    agent_default_context_window_tokens: int = Field(
        default=128_000,
        description=(
            "Context window assumed for a model whose catalog entry does not "
            "declare one. Compaction triggers at 80% of the window and the hard "
            "ceiling sits at 92%, so this is what an agent may actually work "
            "within. Per-model `metadata.context_window` overrides it."
        ),
    )

    # Model-request resilience. A provider that drops the SSE stream mid-response
    # used to fail the whole conversation run; the harness now resumes from the
    # messages already recorded instead.
    agent_model_stream_max_attempts: int = Field(
        default=3,
        ge=1,
        description=(
            "How many times a single agent run may re-enter the model graph after "
            "a transient transport failure. 1 disables retrying."
        ),
    )
    agent_model_http_connect_timeout_seconds: float = Field(
        default=10.0,
        description="Connect timeout for provider HTTP calls.",
    )
    agent_model_http_read_timeout_seconds: float = Field(
        default=180.0,
        description=(
            "Per-chunk read timeout for provider HTTP calls. This is the 'the "
            "provider has gone away' threshold, not a budget for the whole turn: "
            "httpx resets it on every chunk of a streamed response."
        ),
    )
    agent_model_stream_first_chunk_timeout_seconds: float = Field(
        default=60.0,
        description=(
            "How long a provider may take to send the first chunk of a response "
            "body before the request is abandoned and retried. Unlike the "
            "per-chunk read timeout above, a provider cannot reset this one, so "
            "it is what catches a request that was accepted and never started. "
            "0 disables it."
        ),
    )
    agent_model_stream_total_timeout_seconds: float = Field(
        default=900.0,
        description=(
            "Runaway backstop on one whole model exchange, from the moment the "
            "request is sent to its last byte. The only bound that catches a "
            "provider trickling a token at a time: the per-chunk timeout never "
            "fires while chunks keep arriving. Far out on purpose, because a "
            "reasoning model thinking at length and then writing a long answer "
            "is working, not stuck. An exchange that does run past it is "
            "retried at most once, with a smaller answer budget, and the reader "
            "is told the model took too long. 0 disables it."
        ),
    )
    agent_model_stream_idle_timeout_seconds: float = Field(
        default=60.0,
        description=(
            "How long a model response, once it has started, may go without a "
            "content, reasoning or tool-call delta before the attempt is "
            "abandoned and retried. The per-chunk read timeout cannot see this: "
            "a provider sending empty keep-alive chunks resets it forever. "
            "Counted only after the first delta, so a model that thinks "
            "silently before answering is not cut off. 0 disables it."
        ),
    )
    agent_model_http_max_connections: int = Field(
        default=100,
        description="Connection-pool ceiling per provider endpoint.",
    )
    local_agent_runtime_config_path: str = Field(
        default_factory=_default_local_runtime_config_path,
        description="Local file containing the persisted system agent runtime default.",
    )

    # Conversation-widget embed URL signing.
    # Tokens are signed by the unified app/core/crypto signer (HKDF off the
    # required SECRET_ENCRYPTION_KEY) — no per-feature secret is configured here.
    widget_url_expiry_seconds: int = Field(
        default=1800,
        description="Lifetime (seconds) of a signed conversation-widget embed URL.",
    )

    # Speech (STT/TTS) toolset
    speech_provider: Literal["auto", "deepgram"] = Field(
        default="auto",
        description=(
            "Speech (STT/TTS) backend for the agent speech toolset. Currently "
            "only deepgram; auto selects the first available provider."
        ),
    )
    deepgram_api_key: Optional[SecretStr] = Field(
        default=None,
        description="Deepgram API key for the speech toolset (listen/say).",
    )
    speech_stt_language: str = Field(
        default="multi",
        description=(
            "Default language for transcription when the caller names none. "
            "'multi' uses Nova-3 multilingual code-switching, which reads a "
            "voice note that mixes languages (Hinglish, Spanglish) word by "
            "word instead of forcing the whole file into one language. 'auto' "
            "uses Deepgram's whole-file language detection, which reaches more "
            "languages but commits to a single one. A BCP-47 code pins it."
        ),
    )
    speech_tts_voice: str = Field(
        default="aura-2-thalia-en",
        description=(
            "Default Aura-2 voice. Used when neither the caller nor the "
            "spoken language selects one."
        ),
    )
    speech_tts_bitrate: int = Field(
        default=48000,
        description=(
            "Bitrate (bits/sec) for compressed TTS output. Deepgram's own "
            "default for Opus is 12000, which is what a native voice note is "
            "encoded at on WhatsApp and Telegram, and it sounds like it."
        ),
    )

    # Web research
    web_fetch_impersonate_browser: bool = Field(
        default=True,
        description=(
            "Read pages for `web_fetch` through a client that replays a real "
            "Chrome TLS fingerprint. On, because sites fingerprint the handshake "
            "before reading User-Agent, and a refusal costs a browser render in "
            "the sandbox. Turn it off to fall back to the plain HTTP client "
            "without redeploying — the SSRF guard applies either way. Env: "
            "``WEB_FETCH_IMPERSONATE_BROWSER``."
        ),
    )

    # Moved out of `app/core/config.py`. Every production reader is in
    # `mod:agent`; two are also read by the e2e worker-subprocess environment,
    # repointed with them.
    #
    # `lemma_openai_api_key` and `lemma_openai_base_url` are deliberately NOT
    # here: core's embeddings, datastore's reranker and
    # `scripts/import_connector_catalog.py` read them too, so they are shared
    # credentials rather than agent's. Nor are the six `llm_otel_*`, which only
    # `core/observability/telemetry.py` reads despite the name.
    lemma_anthropic_api_key: Optional[SecretStr] = Field(
        default=None,
        description="API key for the server-provided Anthropic-compatible Lemma model profile.",
    )
    lemma_anthropic_base_url: str = Field(
        default="https://api.anthropic.com",
        description="Base URL for the server-provided Anthropic-compatible Lemma model profile.",
    )
    lemma_anthropic_default_model: str = Field(
        default="claude-sonnet-4-5",
        description="Default public model name for the server-provided Anthropic-compatible Lemma profile.",
    )
    lemma_anthropic_model_names: str = Field(
        default="claude-sonnet-4-5,claude-haiku-4-5",
        description="Comma-separated public model names for the server-provided Anthropic-compatible Lemma profile.",
    )
    lemma_default_model_type: Literal[
        "openai_compat", "anthropic_compat", "google_genai"
    ] = Field(
        default="openai_compat",
        description="Server-provided Lemma system model profile provider type.",
    )
    lemma_additional_system_model_types: str = Field(
        default="",
        description=(
            "Comma-separated model types offered as built-in profiles of their "
            "own beside the default one (LEMMA_DEFAULT_MODEL_TYPE), so agents "
            "can pick from both. Only google_genai is supported: it adds "
            "`system:google` from the LEMMA_GOOGLE_* settings. Opt-in, because "
            "LEMMA_GOOGLE_API_KEY alone also serves other features."
        ),
    )
    lemma_google_api_key: Optional[SecretStr] = Field(
        default=None,
        description=(
            "Gemini API key for the server-provided Google Gen AI profile "
            "(LEMMA_DEFAULT_MODEL_TYPE=google_genai). Used when "
            "LEMMA_GOOGLE_VERTEX_PROJECT is unset; with it set, Vertex AI is "
            "used and this key is not."
        ),
    )
    lemma_google_vertex_project: str | None = Field(
        default=None,
        description=(
            "Google Cloud project for the server-provided Google Gen AI profile. "
            "Set, the profile calls Vertex AI as a service account: "
            "LEMMA_GOOGLE_SERVICE_ACCOUNT_JSON if given, else the identity the "
            "server runs as (Application Default Credentials -- Workload "
            "Identity on GKE). The account needs roles/aiplatform.user."
        ),
    )
    lemma_google_vertex_location: str = Field(
        default="global",
        description="Vertex AI location for the server-provided Google Gen AI profile.",
    )
    lemma_google_service_account_json: Optional[SecretStr] = Field(
        default=None,
        description=(
            "A service account key file's JSON, for Vertex AI where the server "
            "has no ambient Google identity. Prefer Workload Identity."
        ),
    )
    lemma_google_default_model: str = Field(
        default="gemini-4-hydrogen",
        description="Default model for the server-provided Google Gen AI profile.",
    )
    lemma_google_model_names: str = Field(
        default="gemini-4-hydrogen,gemini-4-argon,gemini-4-carbon,gemini-3.8-flash",
        description=(
            "Comma-separated chat models for the server-provided Google Gen AI "
            "profile. Gemini chat models read images and reason, so each is "
            "declared both."
        ),
    )
    lemma_google_image_model_names: str = Field(
        default="gemini-3.1-flash-image",
        description=(
            "Comma-separated image-generation models for the server-provided "
            "Google Gen AI profile. Declared IMAGE_OUTPUT: they draw for the "
            "generate_image tool and are never an agent's chat model."
        ),
    )
    lemma_llm_caching_enabled: bool = Field(
        default=True,
        description=(
            "Ask providers to reuse the cached prompt prefix. On "
            "OPENAI_COMPATIBLE profiles this sends the baseline `user` field, "
            "keyed on the pod and agent so a provider can route requests that "
            "share a prompt start together; on ANTHROPIC_COMPATIBLE profiles it "
            "marks cache breakpoints after the tool definitions, the system "
            "prompt and the message history. Both are part of each protocol's "
            "standard request, so turning this off only gives up the reuse."
        ),
    )
    lemma_openai_default_model: str = Field(
        default="",
        description=(
            "Default model name for the OpenAI-compatible system model profile. "
            "No built-in default: when LEMMA_OPENAI_API_KEY is set the model(s) "
            "must be provided via LEMMA_OPENAI_MODEL_NAMES / "
            "LEMMA_OPENAI_DEFAULT_MODEL, otherwise the profile build fails loudly."
        ),
    )
    lemma_openai_model_names: str = Field(
        default="",
        description=(
            "Comma-separated model names for the OpenAI-compatible system model "
            "profile. Required (via env) when LEMMA_OPENAI_API_KEY is set; there "
            "is no built-in model default."
        ),
    )
    lemma_openai_vision_model_names: str = Field(
        default="",
        description=(
            "Comma-separated subset of LEMMA_OPENAI_MODEL_NAMES whose models accept "
            "image input. Gates the image-returning tools (view_image): a text-only "
            "model breaks when image content enters its history, so those tools are "
            "withheld unless a model is listed here. The standard OpenAI /models "
            "endpoint does not report modalities, so vision must be declared "
            "explicitly here; leave empty if no configured model supports vision. "
            "(Provider-discovered profiles can additionally auto-detect image input "
            "when the provider advertises it.)"
        ),
    )

    lemma_openai_reasoning_effort: ReasoningEffort | None = Field(
        default=None,
        description=(
            "Default reasoning effort (none, minimal, low, medium, high) for the "
            "reasoning models of the OpenAI-compatible system model profile. It "
            "is the catalog default: a profile, agent or workflow step that sets "
            "its own wins. Unset keeps the provider's default. Setting it "
            "declares the profile's models reasoning models unless "
            "LEMMA_OPENAI_REASONING_MODEL_NAMES narrows that."
        ),
    )
    lemma_openai_reasoning_model_names: str = Field(
        default="",
        description=(
            "Comma-separated subset of LEMMA_OPENAI_MODEL_NAMES that are reasoning "
            "models. Only these are sent a reasoning effort: OpenAI-compatible "
            "endpoints reject the field on a model that does not reason. Empty "
            "with LEMMA_OPENAI_REASONING_EFFORT set means every configured model."
        ),
    )

    @field_validator("lemma_openai_reasoning_effort", mode="before")
    @classmethod
    def _blank_effort_is_unset(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip().lower()
            return value or None
        return value


agent_settings = AgentSettings()
