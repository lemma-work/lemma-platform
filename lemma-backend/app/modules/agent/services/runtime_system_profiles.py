"""The runtime profiles LEMMA ships with, and the model catalogs behind them.

A "system" profile is one nobody created: it exists because the deployment has
credentials in its environment, so `system:lemma` appears in every pod without a
row anywhere. That makes this the deployment's front door -- what these
functions read out of the environment is exactly what a new pod can talk to on
day one.

Split from the profile service because none of it touches the database: it is
configuration read into value objects, and the service is storage.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from dotenv import dotenv_values
from pydantic import HttpUrl, SecretStr

from app.modules.agent.config import agent_settings
from app.core.config import reveal_secret, settings
from app.core.domain.errors import DomainError
from app.core.log.log import get_logger
from app.modules.identity.contracts.installation import is_desktop_installation
from app.modules.agent.services.context_budget import (
    catalog_metadata_for,
)
from app.modules.agent.domain.runtime_profiles import (
    AnthropicCompatibleRuntimeConfig,
    AgentRuntimeProfile,
    ApiKeyRuntimeCredentials,
    OpenAICompatibleRuntimeConfig,
    RuntimeModelCapability,
    RuntimeModelCatalogEntry,
    RuntimeProfileKind,
    RuntimeProfileProtocol,
    RuntimeProfileScope,
    SYSTEM_GOOGLE_PROFILE_ID as SYSTEM_GOOGLE_PROFILE_ID,
    SYSTEM_LEMMA_PROFILE_ID as SYSTEM_LEMMA_PROFILE_ID,
)

logger = get_logger(__name__)

DEFAULT_SYSTEM_AGENT_RUNTIME_PROFILE_ID = SYSTEM_LEMMA_PROFILE_ID

SystemOpenAICatalogCustomizer = Callable[
    [list[RuntimeModelCatalogEntry]], list[RuntimeModelCatalogEntry]
]

#: Not dead, whatever an in-repo grep says. A deployment's provider overlay
#: registers it at startup -- lemma-cloud maps short public names onto
#: Fireworks' provider ids (`deepseek-v4.1-flash` ->
#: `accounts/fireworks/models/deepseek-v4p1-flash-1017`) and declares vision
#: here. #1112 removed it as registered only by tests; without it every system
#: model is sent to the provider under its public name, which the provider
#: rejects, and every run on the system profile fails.
_system_openai_catalog_customizer: SystemOpenAICatalogCustomizer | None = None


def register_system_openai_catalog_customizer(
    customizer: SystemOpenAICatalogCustomizer | None,
) -> None:
    """Register (or clear with ``None``) the system OpenAI catalog customizer.

    Call once at application startup from an extension module. The customizer
    receives the env-built catalog -- each entry with ``provider_model_name ==
    name`` and the TEXT+TOOLS baseline (plus any env-declared vision) -- and
    returns a rewritten catalog. This is the supported seam for a provider
    overlay to keep short public model names user-facing while sending the real
    provider model ID to the API and declaring per-model vision, without the
    operator hand-configuring provider IDs in the environment.
    """
    global _system_openai_catalog_customizer
    _system_openai_catalog_customizer = customizer


def _load_runtime_env() -> None:
    """Make the operator's ``LEMMA_*`` runtime-profile variables readable here.

    Only those. `load_dotenv` on the whole file writes every variable in a
    developer's `.env` into `os.environ` for the life of the process, and a
    pydantic `Settings` reads `os.environ` even when told to ignore env files —
    so a local `DEBUG=true` made `Settings(environment="production").debug` come
    back true, and the test asserting that cannot happen failed on a developer's
    machine while passing in CI, where there is no `.env`. A local run that
    disagrees with CI is worse than either being wrong on its own.

    Every value this module reads is `LEMMA_`-prefixed, so nothing else needs to
    be in scope. `setdefault` keeps `override=False`: a variable already in the
    environment wins.

    Skipped on a desktop install. There the only model configuration is what
    the app itself writes into the server's environment, and a source-mode run
    of the app sits inside a checkout whose `.env` names a developer's keys --
    which quietly answered "is a model set up?" with yes, so the first-run path
    where nothing is configured could not be exercised at all.
    """
    if is_desktop_installation():
        return
    root = Path(__file__).resolve().parents[5]
    backend = Path(__file__).resolve().parents[4]
    for path in (backend / ".env", root / ".env"):
        for key, value in dotenv_values(path).items():
            if key.startswith("LEMMA_") and value is not None:
                os.environ.setdefault(key, value)


_runtime_env_loaded = False


def _ensure_runtime_env_loaded() -> None:
    """Read the ``.env`` files once per process, not once per profile build.

    The system profile is built for every run and every listing; reading two
    files from disk each time bought nothing, since a running process does not
    pick up an edited ``.env`` anywhere else either.
    """
    global _runtime_env_loaded
    if _runtime_env_loaded:
        return
    _load_runtime_env()
    _runtime_env_loaded = True


def _declare_reasoning_models(
    catalog: list[RuntimeModelCatalogEntry],
) -> list[RuntimeModelCatalogEntry]:
    """Mark the deployment's reasoning models, and give them its effort.

    The effort becomes each model's
    catalog default -- the lowest layer, which a profile, agent or step
    overrides -- and is sent only to a model marked here, because an
    OpenAI-compatible endpoint rejects the field on one that does not reason.
    """
    effort = agent_settings.lemma_openai_reasoning_effort
    named = set(
        _csv_setting_or_empty(agent_settings.lemma_openai_reasoning_model_names)
    )
    if not named and effort is None:
        return catalog
    declared: list[RuntimeModelCatalogEntry] = []
    for entry in catalog:
        if named and entry.name not in named:
            declared.append(entry)
            continue
        capabilities = list(entry.capabilities)
        if RuntimeModelCapability.REASONING not in capabilities:
            capabilities.append(RuntimeModelCapability.REASONING)
        defaults = dict(entry.default_model_settings)
        if effort is not None:
            defaults.setdefault("reasoning_effort", effort.value)
        declared.append(
            entry.model_copy(
                update={
                    "capabilities": capabilities,
                    "default_model_settings": defaults,
                }
            )
        )
    return declared


def _openai_compat_vision_model_names() -> set[str]:
    """Model names the operator declared as image-capable for the system
    OpenAI-compatible profile (``LEMMA_OPENAI_VISION_MODEL_NAMES``).

    The standard OpenAI ``/models`` endpoint does not report modalities, so the
    image-returning tools (``view_image``) can only be enabled safely when the
    operator opts a model in here. A text-only model that receives image content
    breaks the conversation, so the default is empty (no vision).
    """
    raw = os.getenv("LEMMA_OPENAI_VISION_MODEL_NAMES")
    if raw is None:
        raw = agent_settings.lemma_openai_vision_model_names
    return {name.strip() for name in (raw or "").split(",") if name.strip()}


def _build_system_openai_catalog(
    *, require_models: bool = True
) -> list[RuntimeModelCatalogEntry]:
    """Build the configured system OpenAI catalog."""
    _ensure_runtime_env_loaded()
    raw_model_names = (
        os.getenv("LEMMA_OPENAI_MODEL_NAMES") or agent_settings.lemma_openai_model_names
    )
    model_names = _csv_setting_or_empty(raw_model_names)
    default_model_name = (
        os.getenv("LEMMA_OPENAI_DEFAULT_MODEL")
        or agent_settings.lemma_openai_default_model
    ).strip()
    # Folded in before the emptiness check, not after it: a deployment that
    # names only a default model has named a model, and the error below offers
    # that setting as a way out, so it has to actually be one.
    if default_model_name and default_model_name not in model_names:
        model_names.insert(0, default_model_name)
    if require_models and not model_names:
        raise _no_models_configured(
            credential_setting="LEMMA_OPENAI_API_KEY",
            names_setting="LEMMA_OPENAI_MODEL_NAMES",
            default_setting="LEMMA_OPENAI_DEFAULT_MODEL",
        )
    vision_model_names = _openai_compat_vision_model_names()
    catalog = [
        RuntimeModelCatalogEntry(
            name=model_name,
            display_name=_display_model_name(model_name),
            # The public name is the provider name unless a customizer remaps it.
            provider_model_name=model_name,
            capabilities=_openai_compat_model_capabilities(
                model_name, vision_model_names
            ),
            # These names come from configuration, not discovery, so nothing
            # else can know their window -- see `catalog_metadata_for`.
            metadata=catalog_metadata_for(model_name),
        )
        for model_name in model_names
    ]
    # Before the reasoning declaration, so a customizer that rebuilds entries
    # cannot quietly drop what the operator configured.
    if _system_openai_catalog_customizer is not None:
        catalog = _system_openai_catalog_customizer(catalog)
    return _declare_reasoning_models(catalog)


def system_lemma_openai_catalog_model_names() -> list[tuple[str, str | None]]:
    """Return public/provider model pairs for pricing coverage checks."""
    return [
        (entry.name, entry.provider_model_name)
        for entry in _build_system_openai_catalog(require_models=False)
    ]


def _openai_compat_model_capabilities(
    model_name: str,
    vision_model_names: set[str],
) -> list[RuntimeModelCapability]:
    capabilities = [RuntimeModelCapability.TEXT, RuntimeModelCapability.TOOLS]
    if model_name in vision_model_names:
        capabilities.append(RuntimeModelCapability.VISION)
    return capabilities


def default_system_model_type() -> str:
    """The protocol `system:lemma` speaks (``LEMMA_DEFAULT_MODEL_TYPE``)."""
    _ensure_runtime_env_loaded()
    return (
        os.getenv("LEMMA_DEFAULT_MODEL_TYPE") or agent_settings.lemma_default_model_type
    ).strip()


#: The model types that can be offered as a built-in profile of their own,
#: beside `system:lemma`, and the id each is offered under.
_ADDITIONAL_SYSTEM_PROFILE_IDS = {"google_genai": SYSTEM_GOOGLE_PROFILE_ID}
_REPORTED_UNKNOWN_TYPES: set[str] = set()  # memory: bounded by one setting's values


def additional_system_model_types() -> list[str]:
    """The model types offered beside `system:lemma`
    (``LEMMA_ADDITIONAL_SYSTEM_MODEL_TYPES``), unknown ones dropped and logged."""
    _ensure_runtime_env_loaded()
    raw = (
        os.getenv("LEMMA_ADDITIONAL_SYSTEM_MODEL_TYPES")
        or agent_settings.lemma_additional_system_model_types
    )
    named = _csv_setting_or_empty(raw)
    unknown = [kind for kind in named if kind not in _ADDITIONAL_SYSTEM_PROFILE_IDS]
    # This runs on every resolve and every listing; say so once per value, not
    # once per request, or a typo in one setting floods the log.
    unreported = [kind for kind in unknown if kind not in _REPORTED_UNKNOWN_TYPES]
    if unreported:
        _REPORTED_UNKNOWN_TYPES.update(unreported)
        logger.warning(
            "agent.runtime_profile.additional_system_model_type_unknown.degraded",
            unknown=",".join(unreported),
            supported=",".join(sorted(_ADDITIONAL_SYSTEM_PROFILE_IDS)),
        )
    return [kind for kind in named if kind in _ADDITIONAL_SYSTEM_PROFILE_IDS]


def system_profile_ids() -> list[str]:
    """Every id a built-in profile can have on this deployment, configured or
    not -- `system:lemma` first."""
    return [SYSTEM_LEMMA_PROFILE_ID, *_ADDITIONAL_SYSTEM_PROFILE_IDS.values()]


def is_system_profile_id(profile_id: str) -> bool:
    return profile_id in system_profile_ids()


def system_lemma_profile() -> AgentRuntimeProfile | None:
    model_type = default_system_model_type()
    if model_type == "anthropic_compat":
        return _system_lemma_anthropic_profile()
    if model_type == "google_genai":
        from app.modules.agent.services.google_system_profile import (
            system_lemma_google_profile,
        )

        return system_lemma_google_profile()
    return _system_lemma_openai_profile()


def _system_lemma_openai_profile() -> AgentRuntimeProfile | None:
    api_key = _env_or_setting("LEMMA_OPENAI_API_KEY", settings.lemma_openai_api_key)
    if not api_key:
        return None
    # Configured credentials require at least one explicit model.
    model_catalog = _build_system_openai_catalog()
    default_model_name = (
        os.getenv("LEMMA_OPENAI_DEFAULT_MODEL")
        or agent_settings.lemma_openai_default_model
    ).strip()
    return AgentRuntimeProfile(
        id=SYSTEM_LEMMA_PROFILE_ID,
        scope=RuntimeProfileScope.SYSTEM,
        kind=RuntimeProfileKind.MODEL_PROVIDER,
        protocol=RuntimeProfileProtocol.OPENAI_COMPATIBLE,
        name="Lemma",
        description="System Lemma model provider",
        default_model_name=default_model_name or model_catalog[0].name,
        model_catalog=model_catalog,
        config=OpenAICompatibleRuntimeConfig(
            base_url=HttpUrl(
                os.getenv("LEMMA_OPENAI_BASE_URL") or settings.lemma_openai_base_url
            ),
            # pydantic-ai defaults to `self._usage += chunk_usage` per streamed
            # SSE chunk, correct only for a provider that sends usage once or
            # sends true per-chunk deltas. Some models behind this provider
            # instead repeat an already-cumulative total on every chunk, which
            # the default then adds on top of itself, billing a turn as a
            # multiple of what it used. `openai_continuous_usage_stats` switches
            # pydantic-ai to replace rather than add, which lands on the right
            # total under either convention. Set on the profile rather than per
            # model: the catalog is heterogeneous, and replace is safe for every
            # member of it.
            #
            # The same flag also puts a non-standard field in the request body,
            # which a strict endpoint rejects outright.
            # `OpenAICompatibleChatModel` keeps that half off the wire --
            # see its docstring for why the two halves have to be separated.
            # The deployment's reasoning effort is not here: it is a catalog
            # default on the models that reason, see
            # `_declare_reasoning_models`.
            model_settings={"openai_continuous_usage_stats": True},
        ),
        credentials=ApiKeyRuntimeCredentials(api_key=SecretStr(api_key)),
    )


def _system_lemma_anthropic_profile() -> AgentRuntimeProfile | None:
    api_key = _env_or_setting(
        "LEMMA_ANTHROPIC_API_KEY", agent_settings.lemma_anthropic_api_key
    )
    if not api_key:
        return None
    model_names = _csv_setting_or_empty(
        os.getenv("LEMMA_ANTHROPIC_MODEL_NAMES")
        or agent_settings.lemma_anthropic_model_names
    )
    default_model_name = (
        os.getenv("LEMMA_ANTHROPIC_DEFAULT_MODEL")
        or agent_settings.lemma_anthropic_default_model
    ).strip()
    if default_model_name and default_model_name not in model_names:
        model_names.insert(0, default_model_name)
    if not model_names:
        raise _no_models_configured(
            credential_setting="LEMMA_ANTHROPIC_API_KEY",
            names_setting="LEMMA_ANTHROPIC_MODEL_NAMES",
            default_setting="LEMMA_ANTHROPIC_DEFAULT_MODEL",
        )
    return AgentRuntimeProfile(
        id=SYSTEM_LEMMA_PROFILE_ID,
        scope=RuntimeProfileScope.SYSTEM,
        kind=RuntimeProfileKind.MODEL_PROVIDER,
        protocol=RuntimeProfileProtocol.ANTHROPIC_COMPATIBLE,
        name="Lemma",
        description="System Lemma model provider",
        default_model_name=default_model_name or model_names[0],
        model_catalog=[
            RuntimeModelCatalogEntry(
                name=model_name,
                display_name=_display_model_name(model_name),
                provider_model_name=model_name,
                # Claude models are multimodal, so the vision-only `view_image`
                # tool stays available on the Anthropic system profile.
                metadata=catalog_metadata_for(model_name),
                capabilities=[
                    RuntimeModelCapability.TEXT,
                    RuntimeModelCapability.TOOLS,
                    RuntimeModelCapability.VISION,
                ],
            )
            for model_name in model_names
        ],
        config=AnthropicCompatibleRuntimeConfig(
            base_url=HttpUrl(
                os.getenv("LEMMA_ANTHROPIC_BASE_URL")
                or agent_settings.lemma_anthropic_base_url
            ),
        ),
        credentials=ApiKeyRuntimeCredentials(api_key=SecretStr(api_key)),
    )


def system_profile_by_id(profile_id: str) -> AgentRuntimeProfile | None:
    if profile_id == SYSTEM_LEMMA_PROFILE_ID:
        return system_lemma_profile()
    if profile_id == SYSTEM_GOOGLE_PROFILE_ID:
        from app.modules.agent.services.google_system_profile import (
            system_google_profile,
        )

        return system_google_profile()
    return None


def _env_or_setting(env_name: str, setting_value: SecretStr | str | None) -> str | None:
    value = os.getenv(env_name) or reveal_secret(setting_value)
    if value is None:
        return None
    normalized = value.strip()
    return normalized or None


MODEL_NOT_CONFIGURED_CODE = "model_not_configured"

_DESKTOP_NO_MODEL_MESSAGE = (
    "No AI model is set up yet. Set up an AI model in This Mac \u2192 Server "
    "setup, or add a provider in Settings \u2192 Models."
)
_SERVER_NO_MODEL_MESSAGE = (
    "No AI model is set up yet. Add a provider in Settings \u2192 Models."
)
#: For whoever reads the server's logs, never for the person whose message
#: failed: they cannot set an environment variable, and a sentence naming one
#: reads as a fault in the app.
SERVER_NO_MODEL_OPERATOR_HINT = (
    "Set LEMMA_OPENAI_API_KEY (plus LEMMA_OPENAI_BASE_URL if not OpenAI), "
    "LEMMA_ANTHROPIC_API_KEY with LEMMA_DEFAULT_MODEL_TYPE=anthropic_compat, or "
    "LEMMA_GOOGLE_VERTEX_PROJECT (or LEMMA_GOOGLE_API_KEY) with "
    "LEMMA_DEFAULT_MODEL_TYPE=google_genai to give this deployment a model of "
    "its own."
)


def model_not_configured_error() -> DomainError:
    """The error for "there is no model to run on", said to whoever sent it.

    Role-neutral: the reader may be a member with no settings access at all, so
    it names the page where a model is added rather than the environment
    variables an operator would set (those go to the log, see
    `SERVER_NO_MODEL_OPERATOR_HINT`). Desktop also names Server setup, because
    there the reader is the operator. The code is the same on both, because the
    web app keys its "add a model" action off it.
    """
    return DomainError(
        _DESKTOP_NO_MODEL_MESSAGE
        if is_desktop_installation()
        else _SERVER_NO_MODEL_MESSAGE,
        code=MODEL_NOT_CONFIGURED_CODE,
        status_code=503,
    )


def is_model_not_configured(error: DomainError) -> bool:
    """Whether this is "there is no model", as opposed to any other failure --
    the one case where looking at the workspace instead is right."""
    return error.code == MODEL_NOT_CONFIGURED_CODE


def system_profile_configured() -> bool:
    """Whether the deployment itself supplies a model provider.

    A half-configured one (a key and no model names) still counts: the operator
    meant to supply one, and resolving it reports exactly which setting is
    missing. Only "no credentials at all" means "look elsewhere".
    """
    try:
        return system_lemma_profile() is not None
    except DomainError:
        return True


def _no_models_configured(
    *,
    credential_setting: str,
    names_setting: str,
    default_setting: str,
) -> DomainError:
    """The error for "credentials present, catalog empty".

    A bare `RuntimeError` here used to reach the `agent.runtime.profiles.list`
    route as a 500 -- on the one page an operator opens to work out why nothing
    runs. A `DomainError` carries text written to be read: it names the setting
    that is empty, so the most likely half-configuration of a fresh self-host (a
    key and no model list) explains itself instead of 500ing.
    """
    # The settings to fill in are the operator's to read, in the log. The
    # person whose message failed gets a sentence about the provider instead.
    logger.info(
        "agent.runtime_profile.model_names_not_configured.observed",
        operator_hint=(
            f"{credential_setting} is set but no models are configured for the "
            f"Lemma system model provider. Set {names_setting} to a "
            f"comma-separated list of model names, or set {default_setting}."
        ),
    )
    where = (
        "This Mac \u2192 Server setup"
        if is_desktop_installation()
        else "the server's AI settings"
    )
    return DomainError(
        "This server's AI provider has an API key but no model names, so "
        f"nothing can run on it yet. Name at least one model in {where}, or "
        "add a provider in Settings \u2192 Models.",
        code="model_names_not_configured",
        status_code=503,
    )


def _csv_setting_or_empty(value: str) -> list[str]:
    model_names: list[str] = []
    for raw_model_name in value.split(","):
        model_name = raw_model_name.strip()
        if model_name and model_name not in model_names:
            model_names.append(model_name)
    return model_names


def _display_model_name(model_name: str) -> str:
    """A system model's name as people read it: its id, as written.

    Title-casing the id was the only rewrite anywhere, and it was wrong for
    every name with its own capitals -- ``deepseek`` became "Deepseek", ``glm``
    "Glm" -- while the same model read as its id in the "Default (...)" label
    beside it. Getting the capitals right needs knowing each vendor's brand,
    which is a registry this code does not keep; the id is what the operator
    configured, what discovered and harness models already show, and the one
    spelling that is the same everywhere.
    """
    return model_name


def agent_host_model_catalog(
    config_options: list[Any],
    *,
    supports_images: bool = False,
) -> list[RuntimeModelCatalogEntry]:
    """Advertise the models the harness itself offers, verbatim.

    Agent Host rejects a model the harness does not list, so these names are
    passed straight through as the provider model name — Lemma never renames or
    invents one. A harness with no ``model`` option yields an empty catalog and
    the profile pins no model, which lets the harness use its own default.
    """
    capabilities = [RuntimeModelCapability.TEXT, RuntimeModelCapability.TOOLS]
    if supports_images:
        capabilities.append(RuntimeModelCapability.VISION)
    entries: list[RuntimeModelCatalogEntry] = []
    seen: set[str] = set()
    for raw_option in config_options:
        if not isinstance(raw_option, dict):
            continue
        if str(raw_option.get("category") or "").strip() != "model":
            continue
        for item in raw_option.get("options") or []:
            if isinstance(item, dict):
                name = str(item.get("value") or item.get("id") or "").strip()
                display_name = str(item.get("name") or "").strip() or name
            else:
                name = str(item).strip()
                display_name = name
            if not name or name in seen:
                continue
            seen.add(name)
            entries.append(
                RuntimeModelCatalogEntry(
                    name=name,
                    display_name=display_name,
                    provider_model_name=name,
                    capabilities=list(capabilities),
                    metadata=catalog_metadata_for(name),
                )
            )
    return entries
