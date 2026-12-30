"""Talking to a model provider: catalog discovery and its SSRF guard.

Split out of ``runtime_profile_service`` because both creating and editing a
provider profile need it, and neither needs the rest of that module.
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import ParseResult, urlparse

import httpx

from app.core.config import settings
from app.core.exposure import exposure_settings, local_relaxations_allowed
from app.core.log.log import get_logger
from app.core.concurrency.offload import run_blocking
from app.core.net.pinned_transport import (
    AddressCheck,
    IPAddress,
    pinned_transport,
    proxy_mounts,
)
from app.core.net.url_guard import UnsafeUrlError, disallowed_address
from app.modules.agent.infrastructure.providers.transport_errors import (
    NOT_HTTPS,
    local_model_server_name,
)
from app.modules.agent.services.context_budget import (
    catalog_metadata_for,
)
from app.modules.agent.domain.errors import RuntimeProfileValidationError
from app.modules.agent.domain.runtime_profiles import (
    RuntimeModelCapability,
    RuntimeModelCatalogEntry,
    RuntimeProfileScope,
)

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class DiscoveredModel:
    """A model returned by a provider's ``/models`` endpoint.

    ``supports_vision`` is best-effort: it is ``True`` only when the provider
    advertises image input for the model (OpenRouter-style
    ``architecture.input_modalities``). Most OpenAI-compatible ``/models``
    payloads carry no modality data, so this stays ``False`` and vision must be
    declared via configuration instead.
    """

    name: str
    supports_vision: bool = False
    #: The model's context window, when the provider advertises one. Left None
    #: rather than guessed: a wrong window is worse than an admitted unknown,
    #: because compaction is sized from it and a too-large one means the run
    #: does not compact until after the provider has rejected the request.
    context_window: int | None = None


class ProviderKeyRejectedError(ValueError):
    """The provider answered the model listing with 401/403.

    Raised rather than folded into "nothing discovered": a rejected key is the
    commonest mistake when adding a provider, and treating it as an empty list
    saved a profile that read "Available" and then failed every run.
    """


class ProviderUnreachableError(ValueError):
    """Nothing answered at the provider's address: refused, or timed out.

    ``local_server_name`` is set when the address was this computer, where the
    likely fix is "start the model server" rather than "check the URL".
    """

    def __init__(self, local_server_name: str | None) -> None:
        super().__init__(local_server_name or "unreachable")
        self.local_server_name = local_server_name


class ProviderListingError(ValueError):
    """The provider answered, but not with a model list it would share."""


def key_rejected_message(provider_name: str) -> str:
    return f"{provider_name} rejected this API key."


def catalog_unreadable_message(provider_name: str) -> str:
    return (
        f"Couldn't read the model list from {provider_name}. Check the key, "
        "or type a model name below."
    )


def _provider_model_catalog(
    *,
    discovered_models: list[DiscoveredModel],
    fallback_model_names: list[str],
    explicit_vision_model_names: set[str] | None = None,
    default_vision: bool = False,
    provider_name: str = "the provider",
) -> list[RuntimeModelCatalogEntry]:
    """Build a model catalog, marking each model VISION-capable when the
    provider advertised image input (``DiscoveredModel.supports_vision``), the
    caller declared it (``explicit_vision_model_names``), or the protocol is
    universally multimodal (``default_vision`` — e.g. Anthropic/Claude).

    Caller-supplied ``fallback_model_names`` (used when discovery yields nothing)
    carry no modality data, so they get vision only via the explicit override or
    ``default_vision``.
    """
    explicit = explicit_vision_model_names or set()
    vision_by_name: dict[str, bool] = {}
    window_by_name: dict[str, int | None] = {}
    order: list[str] = []
    for discovered in discovered_models:
        name = discovered.name.strip()
        if name and name not in vision_by_name:
            order.append(name)
            vision_by_name[name] = discovered.supports_vision
            window_by_name[name] = discovered.context_window
    for model_name in fallback_model_names:
        name = model_name.strip()
        if name and name not in vision_by_name:
            order.append(name)
            vision_by_name[name] = False
    if not order:
        raise RuntimeProfileValidationError(catalog_unreadable_message(provider_name))
    catalog: list[RuntimeModelCatalogEntry] = []
    for name in order:
        supports_vision = default_vision or vision_by_name[name] or name in explicit
        capabilities = [RuntimeModelCapability.TEXT, RuntimeModelCapability.TOOLS]
        if supports_vision:
            capabilities.append(RuntimeModelCapability.VISION)
        # Recorded where the budget resolver looks for it
        # (`services/context_budget`). Absent when the provider said nothing, so
        # the deployment default applies rather than an invented number.
        catalog.append(
            RuntimeModelCatalogEntry(
                name=name,
                display_name=name,
                provider_model_name=name,
                capabilities=capabilities,
                metadata=catalog_metadata_for(
                    name, discovered_window=window_by_name.get(name)
                ),
            )
        )
    return catalog


def _select_provider_default_model(
    *,
    requested_model_name: str | None,
    catalog: list[RuntimeModelCatalogEntry],
) -> str:
    if requested_model_name is None:
        return catalog[0].name
    normalized = requested_model_name.strip()
    catalog_names = {model.name for model in catalog}
    if normalized not in catalog_names:
        raise RuntimeProfileValidationError(
            "default_model_name must be one of the provider model names"
        )
    return normalized


async def _discover_openai_compatible_models(
    *,
    base_url: str,
    api_key: str | None,
    headers: dict[str, str],
) -> list[DiscoveredModel]:
    return await _discover_models(
        _openai_listing_request(base_url=base_url, api_key=api_key, headers=headers)
    )


async def list_openai_compatible_models(
    *,
    base_url: str,
    api_key: str | None,
    headers: dict[str, str],
) -> list[DiscoveredModel]:
    """`_discover_openai_compatible_models`, saying why when it gets nothing."""
    return await _list_models(
        _openai_listing_request(base_url=base_url, api_key=api_key, headers=headers)
    )


@dataclass(frozen=True, slots=True)
class _ListingRequest:
    """Where a provider lists its models, and what to send."""

    url: str
    headers: dict[str, str]


def _openai_listing_request(
    *, base_url: str, api_key: str | None, headers: dict[str, str]
) -> _ListingRequest:
    request_headers = dict(headers)
    if api_key:
        request_headers.setdefault("Authorization", f"Bearer {api_key}")
    return _ListingRequest(url=_join_url(base_url, "models"), headers=request_headers)


async def _discover_anthropic_compatible_models(
    *,
    base_url: str,
    api_key: str,
    headers: dict[str, str],
) -> list[DiscoveredModel]:
    return await _discover_models(
        _anthropic_listing_request(base_url=base_url, api_key=api_key, headers=headers)
    )


async def list_anthropic_compatible_models(
    *,
    base_url: str,
    api_key: str,
    headers: dict[str, str],
) -> list[DiscoveredModel]:
    """`_discover_anthropic_compatible_models`, saying why when it gets nothing."""
    return await _list_models(
        _anthropic_listing_request(base_url=base_url, api_key=api_key, headers=headers)
    )


def _anthropic_listing_request(
    *, base_url: str, api_key: str, headers: dict[str, str]
) -> _ListingRequest:
    return _ListingRequest(
        url=_anthropic_models_url(base_url),
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            **headers,
        },
    )


def _anthropic_models_url(base_url: str) -> str:
    """Where an Anthropic-compatible route lists its models.

    The base URL is the one the Anthropic SDK takes -- ``https://api.anthropic.com``,
    to which it appends ``/v1/messages`` -- so the listing is ``/v1/models``,
    not ``/models``. A route given with the version already on it is left
    alone rather than doubled.
    """
    trimmed = base_url.rstrip("/")
    if trimmed.endswith("/v1"):
        return f"{trimmed}/models"
    return f"{trimmed}/v1/models"


_PUBLIC_URL_ERROR = "base_url must be a public http(s) URL"
_HTTPS_ONLY_ERROR = (
    "base_url must use https: the API key and every prompt are sent to it."
)
_SHARED_LOOPBACK_ERROR = (
    "Models on this computer can't be added while Lemma is shared: other "
    "people's requests would reach your computer. Turn sharing off to add it."
)


def lemma_service_ports() -> frozenset[int]:
    """The loopback ports this installation's own services listen on.

    A model provider at one of these is not a model provider: it is the API
    (whose own routes then receive the provider's bearer key), the web app,
    Postgres, Redis or SuperTokens, reached from inside the backend. Read from
    the URLs the backend is configured with, so a Desktop install's random
    ports are covered without being named anywhere.
    """
    configured = (
        settings.api_url,
        settings.frontend_url,
        settings.auth_frontend_url,
        settings.supertokens_core_url,
        settings.database_url,
        settings.redis_url,
    )
    return frozenset(port for raw in configured if (port := _port_of(raw)))


def _port_of(raw: str | None) -> int | None:
    try:
        return urlparse(str(raw)).port if raw else None
    except ValueError:
        return None


def _loopback_allowed_for(parsed: ParseResult) -> bool:
    """Local and unshared, and not a port this installation serves on."""
    if not local_relaxations_allowed():
        return False
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError as exc:
        raise RuntimeProfileValidationError(_PUBLIC_URL_ERROR) from exc
    return port not in lemma_service_ports()


def _refuse_loopback_while_shared(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> None:
    """Say why a model server on this computer is refused, when the reason is
    sharing.

    The one refusal a person can act on: it is their own model server, and
    loopback is closed only while the installation is shared. The generic
    "must be a public URL" read as "your URL is malformed".
    """
    if (
        ip.is_loopback
        and settings.is_local_mode()
        and exposure_settings.installation_shared
    ):
        raise RuntimeProfileValidationError(_SHARED_LOOPBACK_ERROR)


def _unresolvable_host_allowed() -> bool:
    """Whether a name that resolves nowhere may pass, which is only under test.

    The product scenarios point a provider at a reserved name that their egress
    proxy answers for, as they do for connectors, whose guard
    (``app.core.net.url_guard``) makes the same allowance. What the guard
    refuses is unchanged: an address literal, and a name that resolves into
    private space, are still checked. Not in ``local``, where a name that
    resolves nowhere is a typo, and saying so beats saving a provider that no
    run can reach.
    """
    return settings.environment == "testing"


async def _addresses_of(host: str) -> list[str] | None:
    """The addresses to check for ``host``; ``None`` when there are none to check.

    ``None`` only for a name that resolves nowhere where that is allowed -- see
    `_unresolvable_host_allowed`. An address literal is its own answer.
    """
    try:
        ipaddress.ip_address(host)
        return [host]
    except ValueError:
        pass
    try:
        infos = await run_blocking(
            socket.getaddrinfo, host, None, limiter="external_http"
        )
    except OSError as exc:
        if _unresolvable_host_allowed():
            return None
        raise RuntimeProfileValidationError(_PUBLIC_URL_ERROR) from exc
    return [str(info[4][0]) for info in infos]


async def _validate_public_base_url(url: str) -> None:
    """Reject SSRF targets before issuing a server-side request to ``url``.

    A model provider's ``base_url`` is caller-supplied, so block non-http(s)
    schemes and any host that resolves to a loopback/private/link-local/reserved
    address (e.g. ``http://169.254.169.254/`` cloud metadata, ``http://10.x``).
    Loopback is permitted in local/testing mode so development against a model
    server on localhost still works, and only there may it be plain http -- but not while the installation is shared,
    when "a member" is anybody who joined over the network, and never on a port
    Lemma itself serves on.

    This says no when a provider is saved. ``provider_address_check`` holds
    every later connection to the same rule, since the name may resolve
    elsewhere by then.
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise RuntimeProfileValidationError(_PUBLIC_URL_ERROR)
    host = parsed.hostname
    allow_loopback = _loopback_allowed_for(parsed)
    candidates = await _addresses_of(host)
    if candidates is None:
        return
    if not candidates:
        raise RuntimeProfileValidationError(_PUBLIC_URL_ERROR)
    for addr in candidates:
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError as exc:
            raise RuntimeProfileValidationError(_PUBLIC_URL_ERROR) from exc
        if ip.is_loopback and allow_loopback:
            continue
        _refuse_loopback_while_shared(ip)
        if disallowed_address(ip):
            raise RuntimeProfileValidationError(_PUBLIC_URL_ERROR)
        if parsed.scheme != "https":
            raise RuntimeProfileValidationError(_HTTPS_ONLY_ERROR)


def _names_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def provider_address_check(base_url: str, *, scope: object) -> AddressCheck | None:
    """What a connection to this provider may reach; ``None`` for anything.

    A system provider's address comes from the operator, who may well run it on
    a private network. Everyone else's was typed by a user, so it is held to
    the rule it was saved under, at each connection.

    Plain http is refused here too, for a provider saved before the rule.

    A model server on this computer keeps answering while the installation is
    shared: it was added before, by name, and sharing only stops another being
    added. A name that merely *resolves* to loopback gets no such allowance.
    """
    if scope == RuntimeProfileScope.SYSTEM:
        return None
    parsed = urlparse(base_url)

    def check(host: str, port: int, address: IPAddress) -> None:
        if address.is_loopback and settings.is_local_mode():
            named = _names_loopback(host) and port not in lemma_service_ports()
            if named or _loopback_allowed_for(parsed):
                return
        reason = disallowed_address(address)
        if reason:
            raise UnsafeUrlError(_PUBLIC_URL_ERROR, reason=reason)
        if parsed.scheme != "https":
            # Saved before https was required. Nothing has been sent yet.
            raise UnsafeUrlError(_HTTPS_ONLY_ERROR, reason=NOT_HTTPS)

    return check


def _listing_transport(url: str) -> httpx.AsyncBaseTransport | None:
    # Listing is asked only for a provider somebody typed in.
    check = provider_address_check(url, scope=None)
    return pinned_transport(check) if check is not None else None


async def _discover_models(request: _ListingRequest) -> list[DiscoveredModel]:
    """The provider's models, or none when it could not be asked.

    Creating a profile tolerates an empty answer -- the caller may type model
    names instead -- so only a rejected key and an unsafe URL propagate.
    """
    try:
        return await _list_models(request)
    except ProviderUnreachableError, ProviderListingError:
        # Not an error at this layer: the create form falls back to the names
        # the person typed, and says so when there are none.
        return []


async def _list_models(request: _ListingRequest) -> list[DiscoveredModel]:
    """The provider's models, raising a typed reason when there are none to read.

    Raises `ProviderKeyRejectedError` for 401/403, `ProviderUnreachableError`
    when nothing answered, `ProviderListingError` for any other answer that is
    not a model list, and ``ValueError`` for a URL the SSRF guard refuses.
    """
    await _validate_public_base_url(request.url)
    try:
        async with httpx.AsyncClient(
            timeout=10,
            transport=_listing_transport(request.url),
            mounts=proxy_mounts(),
        ) as client:
            response = await client.get(request.url, headers=request.headers)
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (401, 403):
            raise ProviderKeyRejectedError(str(exc.response.status_code)) from exc
        raise ProviderListingError(str(exc.response.status_code)) from exc
    except UnsafeUrlError as exc:
        raise RuntimeProfileValidationError(_PUBLIC_URL_ERROR) from exc
    except (httpx.ConnectError, httpx.TimeoutException) as exc:
        raise ProviderUnreachableError(local_model_server_name(exc)) from exc
    except httpx.HTTPError as exc:
        raise ProviderListingError(type(exc).__name__) from exc
    try:
        payload = response.json()
    except ValueError as exc:
        raise ProviderListingError("not JSON") from exc
    # Anthropic's listing has the same `data: [{id}]` shape as OpenAI's.
    return _parse_openai_compatible_models(payload)


def _parse_openai_compatible_models(payload: object) -> list[DiscoveredModel]:
    if not isinstance(payload, dict):
        return []
    data = payload.get("data")
    if not isinstance(data, list):
        return []
    models: list[DiscoveredModel] = []
    seen: set[str] = set()
    for item in data:
        model_name: object
        supports_vision = False
        context_window: int | None = None
        if isinstance(item, dict):
            model_name = item.get("id") or item.get("name")
            supports_vision = _payload_advertises_image_input(item)
            context_window = _payload_context_window(item)
        else:
            model_name = item
        if isinstance(model_name, str):
            normalized = model_name.strip()
            if normalized and normalized not in seen:
                seen.add(normalized)
                models.append(
                    DiscoveredModel(
                        name=normalized,
                        supports_vision=supports_vision,
                        context_window=context_window,
                    )
                )
    return models


#: What the field is called across OpenAI-compatible providers. Fireworks and
#: OpenRouter say `context_length`, vLLM says `max_model_len`, others spell it
#: out; OpenRouter also repeats it nested under `top_provider`.
_CONTEXT_WINDOW_KEYS = (
    "context_length",
    "context_window",
    "max_context_length",
    "max_model_len",
)


def _payload_context_window(item: dict) -> int | None:
    """The model's context window from a ``/models`` entry, if it says.

    Best-effort in the same spirit as `_payload_advertises_image_input`: the
    standard OpenAI schema carries no window at all, and returning None there is
    correct. The deployment default then applies, which is safe; a guess would
    not be.
    """
    for key in _CONTEXT_WINDOW_KEYS:
        window = _coerce_positive_int(item.get(key))
        if window is not None:
            return window
    top_provider = item.get("top_provider")
    if isinstance(top_provider, dict):
        return _coerce_positive_int(top_provider.get("context_length"))
    return None


def _coerce_positive_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        window = int(value)
    except TypeError, ValueError:
        return None
    return window if window > 0 else None


def _payload_advertises_image_input(item: dict) -> bool:
    """Best-effort image-input detection from an OpenAI-compatible ``/models``
    entry. Honors OpenRouter-style ``architecture.input_modalities`` /
    ``architecture.modality``; absent that metadata (the standard OpenAI schema),
    returns ``False`` so vision falls back to explicit configuration.
    """
    architecture = item.get("architecture")
    if not isinstance(architecture, dict):
        return False
    modalities = architecture.get("input_modalities")
    if isinstance(modalities, list) and any(
        isinstance(modality, str) and modality.strip().lower() == "image"
        for modality in modalities
    ):
        return True
    modality = architecture.get("modality")
    return isinstance(modality, str) and "image" in modality.lower()


def _join_url(base_url: str, path: str) -> str:
    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"
