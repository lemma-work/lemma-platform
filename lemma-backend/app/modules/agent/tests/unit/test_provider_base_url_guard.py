"""Where a member may point this deployment's model-provider requests.

A provider's ``base_url`` is chosen by whoever configures it, and the backend
then sends requests there with the provider's key attached. Local mode lets it
be loopback so a model server on the developer's own machine works. That is
only sound while the developer is the only one who can configure anything: a
shared Desktop installation is still local mode, and any member who joined over
the network could otherwise aim the backend at this Mac's Ollama, a dev server,
or Lemma's own API and database ports.
"""

from __future__ import annotations

import pytest

from app.modules.agent.domain.errors import RuntimeProfileValidationError
from app.core.exposure import exposure_settings

from app.modules.agent.infrastructure.providers import discovery

pytestmark = pytest.mark.unit


@pytest.fixture
def local_install(monkeypatch):
    settings = discovery.settings
    monkeypatch.setattr(settings, "environment", "local")
    monkeypatch.setattr(exposure_settings, "installation_shared", False)
    monkeypatch.setattr(settings, "api_url", "http://app.lemma.localhost:52414")
    monkeypatch.setattr(settings, "frontend_url", "http://app.lemma.localhost:52413")
    monkeypatch.setattr(
        settings, "auth_frontend_url", "http://app.lemma.localhost:52413/auth"
    )
    monkeypatch.setattr(settings, "supertokens_core_url", "http://127.0.0.1:53567")
    monkeypatch.setattr(
        settings,
        "database_url",
        "postgresql+asyncpg://postgres:x@127.0.0.1:55432/lemma",
    )
    monkeypatch.setattr(settings, "redis_url", "redis://:x@127.0.0.1:56379")
    return settings


async def test_a_local_model_server_is_allowed_on_an_unshared_install(local_install):
    allowed = await discovery._validate_public_base_url(
        "http://127.0.0.1:11434/v1/models"
    )

    assert allowed is None


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:52414/models",  # the API itself, bearer key attached
        "http://127.0.0.1:52413/models",  # the web app
        "http://127.0.0.1:53567/models",  # SuperTokens core
        "http://127.0.0.1:55432/models",  # Postgres
        "http://127.0.0.1:56379/models",  # Redis
    ],
)
async def test_lemmas_own_ports_are_never_a_provider(local_install, url):
    with pytest.raises(RuntimeProfileValidationError):
        await discovery._validate_public_base_url(url)


async def test_loopback_is_refused_while_the_install_is_shared(
    local_install, monkeypatch
):
    monkeypatch.setattr(exposure_settings, "installation_shared", True)
    with pytest.raises(RuntimeProfileValidationError):
        await discovery._validate_public_base_url("http://127.0.0.1:11434/v1/models")


async def test_private_addresses_stay_refused_in_local_mode(local_install):
    with pytest.raises(RuntimeProfileValidationError):
        await discovery._validate_public_base_url("http://192.168.1.5:11434/v1")


#: Reserved (RFC 6761), so it resolves nowhere, on any network.
_UNRESOLVABLE = "https://provider.scenarios.invalid/v1/models"


async def test_an_unresolvable_host_passes_under_test(monkeypatch):
    """The product scenarios point a provider at a reserved name their egress
    proxy answers for; the connector guard allows the same under `testing`."""
    monkeypatch.setattr(discovery.settings, "environment", "testing")

    assert await discovery._validate_public_base_url(_UNRESOLVABLE) is None


async def test_an_unresolvable_host_is_a_typo_on_a_local_install(local_install):
    with pytest.raises(RuntimeProfileValidationError):
        await discovery._validate_public_base_url(_UNRESOLVABLE)


async def test_an_unresolvable_host_is_refused_in_production(monkeypatch):
    monkeypatch.setattr(discovery.settings, "environment", "production")
    with pytest.raises(RuntimeProfileValidationError):
        await discovery._validate_public_base_url(_UNRESOLVABLE)


async def test_a_private_address_is_refused_even_under_test(monkeypatch):
    monkeypatch.setattr(discovery.settings, "environment", "testing")
    with pytest.raises(RuntimeProfileValidationError):
        await discovery._validate_public_base_url("http://10.0.0.5/v1/models")


async def test_a_provider_on_the_internet_must_use_https(local_install):
    with pytest.raises(RuntimeProfileValidationError, match="https"):
        await discovery._validate_public_base_url("http://93.184.215.14/v1")
    await discovery._validate_public_base_url("https://93.184.215.14/v1")
