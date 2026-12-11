"""A deployment's Google models offered beside its own `system:lemma`.

`LEMMA_ADDITIONAL_SYSTEM_MODEL_TYPES=google_genai` adds `system:google` next to
a `system:lemma` of another protocol, so an agent can be pinned to either
without moving any agent already pinned to the other.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.core.domain.errors import DomainError
from app.modules.agent.config import agent_settings
from app.modules.agent.domain.errors import RuntimeUnavailableError
from app.modules.agent.domain.runtime_profiles import (
    SYSTEM_GOOGLE_PROFILE_ID,
    SYSTEM_LEMMA_PROFILE_ID,
    GoogleGenAIBackend,
    RuntimeProfileProtocol,
)
from app.modules.agent.domain.value_objects import AgentRuntimeConfig
from app.modules.agent.module import _unpriceable_additional_system_models
from app.modules.agent.services.runtime_profile_service import (
    AgentRuntimeProfileService,
)
from app.modules.usage.contracts.execution import unpriceable_runtime_models

pytestmark = pytest.mark.unit


@pytest.fixture
def openai_lemma(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """`system:lemma` on an OpenAI-compatible provider, and nothing else."""
    for name in (
        "LEMMA_ANTHROPIC_API_KEY",
        "LEMMA_ADDITIONAL_SYSTEM_MODEL_TYPES",
        "LEMMA_GOOGLE_VERTEX_PROJECT",
        "LEMMA_GOOGLE_API_KEY",
        "LEMMA_GOOGLE_SERVICE_ACCOUNT_JSON",
        "LEMMA_GOOGLE_MODEL_NAMES",
        "LEMMA_GOOGLE_DEFAULT_MODEL",
        "LEMMA_GOOGLE_IMAGE_MODEL_NAMES",
    ):
        monkeypatch.delenv(name, raising=False)
    # Keep a developer's `.env` out of what the profiles read.
    monkeypatch.setattr(
        "app.modules.agent.services.runtime_system_profiles.dotenv_values",
        lambda _path: {},
    )
    monkeypatch.setattr(agent_settings, "lemma_additional_system_model_types", "")
    monkeypatch.setattr(agent_settings, "lemma_google_vertex_project", None)
    monkeypatch.setattr(agent_settings, "lemma_google_api_key", None)
    monkeypatch.setattr(agent_settings, "lemma_google_service_account_json", None)
    monkeypatch.setattr(agent_settings, "lemma_google_vertex_location", "global")
    # Each test names the models it offers; nothing inherited from the
    # environment pytest started in may be added in front of them.
    monkeypatch.setattr(agent_settings, "lemma_google_default_model", "")
    monkeypatch.setattr(agent_settings, "lemma_google_model_names", "")
    monkeypatch.delenv("LEMMA_GOOGLE_VERTEX_LOCATION", raising=False)
    monkeypatch.setenv("LEMMA_DEFAULT_MODEL_TYPE", "openai_compat")
    monkeypatch.setenv("LEMMA_OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("LEMMA_OPENAI_BASE_URL", "https://openai.example/v1")
    monkeypatch.setenv("LEMMA_OPENAI_MODEL_NAMES", "glm-5.3,kimi-k3")
    monkeypatch.setenv("LEMMA_OPENAI_DEFAULT_MODEL", "glm-5.3")
    return monkeypatch


def _offer_google(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LEMMA_ADDITIONAL_SYSTEM_MODEL_TYPES", "google_genai")
    monkeypatch.setenv("LEMMA_GOOGLE_VERTEX_PROJECT", "a-project")
    monkeypatch.setenv("LEMMA_GOOGLE_MODEL_NAMES", "gemini-4-hydrogen,gemini-4-neon")


async def _resolve(profile_id: str, model_name: str):
    return await AgentRuntimeProfileService().resolve(
        runtime=AgentRuntimeConfig(profile_id=profile_id, model_name=model_name),
        organization_id=None,
        user_id=uuid4(),
    )


def test_google_is_offered_beside_lemma_when_asked(
    openai_lemma: pytest.MonkeyPatch,
) -> None:
    _offer_google(openai_lemma)

    profiles = AgentRuntimeProfileService().system_profiles()

    assert [profile.id for profile in profiles] == [
        SYSTEM_LEMMA_PROFILE_ID,
        SYSTEM_GOOGLE_PROFILE_ID,
    ]
    lemma, google = profiles
    assert lemma.protocol is RuntimeProfileProtocol.OPENAI_COMPATIBLE
    assert google.protocol is RuntimeProfileProtocol.GOOGLE_GENAI
    assert google.name == "Google"
    assert google.config.backend is GoogleGenAIBackend.VERTEX_AI
    # Vertex as the server's own identity: no key is configured or needed.
    assert google.credentials is None
    assert [entry.name for entry in google.model_catalog] == [
        "gemini-4-hydrogen",
        "gemini-4-neon",
    ]
    # No image model: nothing draws with this profile, and the picker would
    # offer it as a chat model that every run refuses.
    assert not any(entry.draws_only for entry in google.model_catalog)


def test_a_google_key_alone_does_not_add_a_profile(
    openai_lemma: pytest.MonkeyPatch,
) -> None:
    """The Gemini API key also answers decisions; holding one for that must
    not put Google models in every pod's picker."""
    openai_lemma.setenv("LEMMA_GOOGLE_API_KEY", "a-key")
    openai_lemma.setenv("LEMMA_GOOGLE_VERTEX_PROJECT", "a-project")

    profiles = AgentRuntimeProfileService().system_profiles()

    assert [profile.id for profile in profiles] == [SYSTEM_LEMMA_PROFILE_ID]


def test_google_is_not_offered_twice_when_lemma_already_is_google(
    openai_lemma: pytest.MonkeyPatch,
) -> None:
    _offer_google(openai_lemma)
    openai_lemma.setenv("LEMMA_DEFAULT_MODEL_TYPE", "google_genai")

    profiles = AgentRuntimeProfileService().system_profiles()

    assert [profile.id for profile in profiles] == [SYSTEM_LEMMA_PROFILE_ID]
    assert profiles[0].protocol is RuntimeProfileProtocol.GOOGLE_GENAI


def test_an_unknown_additional_type_is_ignored_and_said_once(
    openai_lemma: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # A value no earlier test used, so it has not been reported yet.
    typo = f"not_a_type_{uuid4().hex[:8]}"
    openai_lemma.setenv("LEMMA_ADDITIONAL_SYSTEM_MODEL_TYPES", typo)

    with caplog.at_level("WARNING"):
        profiles = AgentRuntimeProfileService().system_profiles()
        # Every resolve and listing reads the setting; the typo is said once.
        AgentRuntimeProfileService().system_profiles()

    assert [profile.id for profile in profiles] == [SYSTEM_LEMMA_PROFILE_ID]
    reported = [
        record.getMessage()
        for record in caplog.records
        if "additional_system_model_type_unknown" in record.getMessage()
    ]
    assert len(reported) == 1
    assert typo in reported[0]


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        # Valid JSON that is not a service account key file.
        ("LEMMA_GOOGLE_SERVICE_ACCOUNT_JSON", '{"secret_marker": "s3cr3t"}'),
        # Blank, so it reaches the config as nothing.
        ("LEMMA_GOOGLE_VERTEX_LOCATION", "   "),
    ],
)
@pytest.mark.asyncio
async def test_a_google_setting_the_models_refuse_leaves_lemma_listed(
    openai_lemma: pytest.MonkeyPatch, setting: str, value: str
) -> None:
    _offer_google(openai_lemma)
    openai_lemma.setenv(setting, value)

    profiles = AgentRuntimeProfileService().system_profiles()

    assert [profile.id for profile in profiles] == [SYSTEM_LEMMA_PROFILE_ID]
    with pytest.raises(DomainError) as caught:
        await _resolve(SYSTEM_GOOGLE_PROFILE_ID, "gemini-4-hydrogen")
    assert caught.value.code == "google_settings_invalid"
    assert caught.value.__cause__ is None
    assert "s3cr3t" not in str(caught.value)


@pytest.mark.asyncio
async def test_each_model_runs_on_the_profile_it_is_pinned_to(
    openai_lemma: pytest.MonkeyPatch,
) -> None:
    _offer_google(openai_lemma)

    gemini = await _resolve(SYSTEM_GOOGLE_PROFILE_ID, "gemini-4-hydrogen")
    fireworks = await _resolve(SYSTEM_LEMMA_PROFILE_ID, "glm-5.3")

    assert gemini.profile.protocol is RuntimeProfileProtocol.GOOGLE_GENAI
    assert gemini.provider_model_name == "gemini-4-hydrogen"
    assert fireworks.profile.protocol is RuntimeProfileProtocol.OPENAI_COMPATIBLE
    assert fireworks.provider_model_name == "glm-5.3"
    # A model is never looked up on the other profile.
    with pytest.raises(RuntimeUnavailableError) as caught:
        await _resolve(SYSTEM_GOOGLE_PROFILE_ID, "glm-5.3")
    assert caught.value.code == "model_unavailable"


@pytest.mark.asyncio
async def test_a_pin_on_withdrawn_google_models_says_so(
    openai_lemma: pytest.MonkeyPatch,
) -> None:
    """Google offered, an agent pinned to it, then the opt-in removed."""
    with pytest.raises(RuntimeUnavailableError) as caught:
        await _resolve(SYSTEM_GOOGLE_PROFILE_ID, "gemini-4-hydrogen")

    assert caught.value.code == "runtime_profile_unavailable"
    assert "no longer offers" in str(caught.value)


def test_googles_chat_models_are_priced_on_vertex(
    openai_lemma: pytest.MonkeyPatch,
) -> None:
    """Spend limits need every chat model priced; Vertex list prices come from
    the bundled rate card, so nothing has to be registered for them."""
    _offer_google(openai_lemma)
    google = AgentRuntimeProfileService().system_profiles()[1]
    config = google.config.model_dump(mode="json")

    def runtimes(names: list[str]) -> list[dict[str, object]]:
        return [
            {
                "model_name": name,
                "provider_model_name": name,
                "protocol": google.protocol.value,
                "config": config,
            }
            for name in names
        ]

    chat_models = [
        "gemini-4-hydrogen",
        "gemini-4-carbon",
        "gemini-4-neon",
        "gemini-3.8-flash",
    ]
    assert unpriceable_runtime_models(runtimes(chat_models)) == []
    # And the check can fail: a model with no published price is reported.
    assert unpriceable_runtime_models(runtimes(["gemini-not-a-model"])) == [
        "gemini-not-a-model"
    ]


def test_the_boot_check_prices_every_profile_beside_lemma(
    openai_lemma: pytest.MonkeyPatch,
) -> None:
    _offer_google(openai_lemma)
    assert _unpriceable_additional_system_models() == []

    openai_lemma.setenv(
        "LEMMA_GOOGLE_MODEL_NAMES", "gemini-4-hydrogen,gemini-not-a-model"
    )
    assert _unpriceable_additional_system_models() == ["gemini-not-a-model"]
