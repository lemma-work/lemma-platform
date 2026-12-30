"""What a model provider's connection may reach, whenever it is made.

`test_provider_base_url_guard` covers the check when a provider is saved. The
name can resolve to something else by the time a run uses it, so the
connection is held to the same rule.
"""

from __future__ import annotations

import ipaddress

import httpcore2
import httpx2
import pytest
from openai import APIConnectionError
from pydantic_ai.direct import model_request
from pydantic_ai.messages import ModelRequest

from app.core.exposure import exposure_settings
from app.core.net.pinned_transport2 import PinnedTransport2
from app.core.net.url_guard import UnsafeUrlError
from app.modules.agent.infrastructure.harness.lemma.run_failure_classification import (
    classify_run_failure,
)
from app.modules.agent.infrastructure.providers import discovery
from app.modules.agent.infrastructure.providers import model_factory as factory
from app.modules.agent.infrastructure.providers.model_stream_budget import (
    ModelStreamBudgetTransport,
)
from app.modules.agent.infrastructure.providers.transport_errors import (
    is_retryable_stream_error,
)

pytestmark = pytest.mark.unit

LOOPBACK = ipaddress.ip_address("127.0.0.1")
PRIVATE = ipaddress.ip_address("10.0.0.5")
METADATA = ipaddress.ip_address("169.254.169.254")


def _check(url: str, *, scope: str = "ORGANIZATION"):
    check = discovery.provider_address_check(url, scope=scope)
    assert check is not None
    return check


@pytest.fixture
def local_install(monkeypatch):
    monkeypatch.setattr(discovery.settings, "environment", "local")
    monkeypatch.setattr(exposure_settings, "installation_shared", False)


@pytest.fixture
def hosted(monkeypatch):
    monkeypatch.setattr(discovery.settings, "environment", "production")


@pytest.mark.parametrize("scope", ["ORGANIZATION", "PERSONAL", None])
@pytest.mark.parametrize("address", [LOOPBACK, PRIVATE, METADATA])
def test_a_hosted_providers_name_may_not_lead_inside(hosted, scope, address):
    check = discovery.provider_address_check("https://models.example/v1", scope=scope)
    assert check is not None
    with pytest.raises(UnsafeUrlError):
        check("models.example", 443, address)


def test_a_public_address_is_fine(hosted):
    _check("https://models.example/v1")(
        "models.example", 443, ipaddress.ip_address("93.184.215.14")
    )


def test_the_operators_own_provider_may_be_on_a_private_network():
    url = "http://models.internal/v1"
    assert discovery.provider_address_check(url, scope="SYSTEM") is None


def test_a_local_model_server_answers_even_while_shared(local_install, monkeypatch):
    check = _check("http://127.0.0.1:11434/v1")
    check("127.0.0.1", 11434, LOOPBACK)
    monkeypatch.setattr(exposure_settings, "installation_shared", True)
    check("127.0.0.1", 11434, LOOPBACK)


def test_a_name_that_leads_to_loopback_is_refused_while_shared(
    local_install, monkeypatch
):
    monkeypatch.setattr(exposure_settings, "installation_shared", True)
    with pytest.raises(UnsafeUrlError):
        _check("http://models.example:11434/v1")("models.example", 11434, LOOPBACK)


def test_a_private_address_is_refused_on_a_local_install_too(local_install):
    with pytest.raises(UnsafeUrlError):
        _check("http://models.example/v1")("models.example", 80, PRIVATE)


@pytest.mark.parametrize("scope", ["ORGANIZATION", "SYSTEM"])
def test_only_the_operators_pool_is_unguarded(scope):
    client = factory.get_provider_http_client(
        protocol="openai",
        base_url="https://guard.example.test/v1",
        profile_id="same-profile",
        scope=scope,
    )
    transport = client._transport
    assert isinstance(transport, ModelStreamBudgetTransport)
    guarded = isinstance(transport.wrapped, PinnedTransport2)
    assert guarded is (scope != "SYSTEM")


@pytest.mark.parametrize("wrapped", [False, True])
def test_a_refusal_is_recognised_however_it_is_wrapped(wrapped):
    refused = UnsafeUrlError("inside", reason="private_address")
    failure: Exception = refused
    if wrapped:
        failure = APIConnectionError(
            request=httpx2.Request("GET", "https://models.example/v1")
        )
        failure.__cause__ = refused
    assert is_retryable_stream_error(failure) is False
    assert "private network" in classify_run_failure(failure).message


async def test_a_refused_address_is_not_retried_and_says_why(hosted):
    """Through a real client: the refusal has to survive the SDK's wrapping."""
    from openai import AsyncOpenAI

    client = AsyncOpenAI(
        api_key="test",
        base_url="http://127.0.0.1:9/v1",
        max_retries=0,
        http_client=factory._build_provider_client(_check("http://127.0.0.1:9/v1")),
    )
    # Which of the two arrives is the SDK's business; both must read the same.
    with pytest.raises((UnsafeUrlError, APIConnectionError)) as failed:
        await client.models.list()

    assert is_retryable_stream_error(failed.value) is False
    message = classify_run_failure(failed.value).message
    assert "private network" in message
    assert "127.0.0.1" not in message


@pytest.mark.parametrize("protocol", ["OPENAI_COMPATIBLE", "ANTHROPIC_COMPATIBLE"])
@pytest.mark.parametrize("scheme", ["http", "https"])
async def test_a_profile_saved_with_http_opens_no_connection_and_says_why(
    hosted, monkeypatch, protocol, scheme
):
    """Saved before https was required, and used as a run uses it. The address
    is fine, so only the scheme can stop it. The https case shows a connection
    would have been seen."""
    opened: list[tuple[str, int]] = []

    async def connect_tcp(_self, host, port, **_kwargs):
        opened.append((host, port))
        raise httpcore2.ConnectError("no network in this test")

    monkeypatch.setattr(httpcore2.AnyIOBackend, "connect_tcp", connect_tcp)
    model = factory.connection_check_model(
        runtime_profile={
            "protocol": protocol,
            "scope": "ORGANIZATION",
            "profile_id": f"saved-{protocol}-{scheme}",
            "provider_model_name": "some-model",
            "config": {"base_url": f"{scheme}://93.184.215.14/v1"},
        },
        runtime_credentials={"api_key": "test"},
    )
    assert model is not None

    try:
        with pytest.raises(Exception) as failed:
            await model_request(model, [ModelRequest.user_text_prompt("hello")])
    finally:
        await factory.close_agent_provider_clients()

    if scheme == "https":
        assert opened == [("93.184.215.14", 443)]
        return
    assert opened == []
    assert is_retryable_stream_error(failed.value) is False
    assert "address uses http" in classify_run_failure(failed.value).message
