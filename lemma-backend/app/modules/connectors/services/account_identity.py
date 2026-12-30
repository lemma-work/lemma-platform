"""Derive a stable provider identity + human-friendly label for a connected
account, so multiple accounts of the same app can be deduped and told apart.

Every connector yields a ``provider_account_id`` (the underlying account/bot the
credentials belong to) and a ``display_name`` (what a user sees). Most apps
derive both from the stored credentials / OAuth profile with no network call;
Telegram is the exception — a bot token only reveals its identity via ``getMe``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from app.core.log.log import get_logger
from app.core.net.pinned_transport import (
    pinned_transport,
    policy_address_check,
    proxy_mounts,
)

logger = get_logger(__name__)

# Telegram Bot API base; the bot token attaches directly after ``bot`` (so the
# full URL is ``https://api.telegram.org/bot<token>/getMe``). Credentials may
# carry an ``api_base_url`` override (ending at ``.../bot``) for tests.
_TELEGRAM_API_BASE = "https://api.telegram.org/bot"

#: A provider's own JSON as it came back -- shaped by them, not by us, and only
#: knowable one named field at a time. That is what the readers below do.
ProviderPayload = dict[str, object]


@dataclass(frozen=True)
class AccountIdentity:
    provider_account_id: str | None = None
    email: str | None = None
    display_name: str | None = None


def _as_dict(credentials: Any) -> dict:
    if isinstance(credentials, dict):
        return credentials
    dump = getattr(credentials, "model_dump", None)
    if callable(dump):
        try:
            return dump(mode="json")
        except Exception:
            return {}
    return {}


def _nested(data: dict, *path: str) -> str | None:
    cur: Any = data
    for key in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
    if cur is None:
        return None
    text = str(cur).strip()
    return text or None


def _str(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


async def resolve_account_identity(
    *,
    connector_id: str,
    credentials: Any,
    profile: dict | None = None,
) -> AccountIdentity:
    """Best-effort ``(provider_account_id, email, display_name)`` for an account.

    Never raises — an app we can't identify returns empty fields (the account is
    still created, just unlabeled and not deduped)."""
    creds = _as_dict(credentials)
    profile = profile if isinstance(profile, dict) else {}
    raw = (
        creds.get("raw_response") if isinstance(creds.get("raw_response"), dict) else {}
    )
    user_data = (
        creds.get("user_data") if isinstance(creds.get("user_data"), dict) else {}
    )
    app = (connector_id or "").lower()

    try:
        if app == "telegram":
            return await _telegram_identity(creds)
        if app == "whatsapp":
            return _whatsapp_identity(creds)
        if app == "resend":
            return _resend_identity(creds)
        if app in ("gmail", "outlook", "google_drive"):
            return _email_identity(creds, profile, raw, user_data)
        if app == "slack":
            return _slack_identity(creds, profile, raw, user_data)
        # GitHub's identity comes from the curated `users_get_authenticated`
        # profile operation. An account connected before that enrichment existed
        # has no "login" to read and falls through to the generic identity.
        if app == "github" and _nested(profile, "login"):
            return _github_identity(profile)
        return _generic_identity(creds, profile, raw, user_data)
    except Exception:  # pragma: no cover - identity is best-effort
        return AccountIdentity()


async def _telegram_identity(creds: dict) -> AccountIdentity:
    token = _str(creds.get("bot_token"))
    if not token:
        return AccountIdentity()
    base = _str(creds.get("api_base_url")) or _TELEGRAM_API_BASE
    url = f"{base.rstrip('/')}{token}/getMe"
    try:
        async with httpx.AsyncClient(
            timeout=10,
            transport=pinned_transport(policy_address_check()),
            mounts=proxy_mounts(),
        ) as client:
            response = await client.post(url)
            response.raise_for_status()
            result = (response.json() or {}).get("result") or {}
    except Exception:
        logger.debug(
            "connectors.account_identity.telegram_getme_while_resolving_account.diagnostic"
        )
        return AccountIdentity()
    bot_id = result.get("id")
    bot_id_str = str(bot_id) if bot_id is not None else None
    username = _str(result.get("username"))
    first_name = _str(result.get("first_name"))
    display = f"@{username}" if username else (first_name or bot_id_str)
    return AccountIdentity(
        provider_account_id=bot_id_str,
        display_name=display,
    )


def _whatsapp_identity(creds: dict) -> AccountIdentity:
    phone_number_id = _str(creds.get("phone_number_id"))
    waba_id = _str(creds.get("waba_id"))
    display_phone = _str(creds.get("display_phone_number")) or _str(
        creds.get("phone_number")
    )
    return AccountIdentity(
        provider_account_id=phone_number_id or waba_id,
        display_name=display_phone or phone_number_id or waba_id,
    )


def _resend_identity(creds: dict) -> AccountIdentity:
    from_address = _str(creds.get("from_address"))
    domain = _str(creds.get("domain"))
    return AccountIdentity(
        provider_account_id=from_address or domain,
        email=from_address,
        display_name=from_address or domain,
    )


def _email_identity(
    creds: dict, profile: dict, raw: dict, user_data: dict
) -> AccountIdentity:
    email = (
        _nested(profile, "email_address")
        or _nested(profile, "emailAddress")
        or _nested(profile, "email")
        or _nested(user_data, "profile", "email_address")
        or _nested(user_data, "email")
        or _str(creds.get("email"))
    )
    provider_account_id = email or _nested(raw, "sub") or _nested(user_data, "sub")
    # Rare, but scopes can be narrow enough that no profile call surfaces an
    # email (e.g. a Drive-only grant) -- fall back to the id we do have so the
    # account is still distinguishable rather than unlabeled.
    return AccountIdentity(
        provider_account_id=provider_account_id,
        email=email,
        display_name=email or provider_account_id,
    )


def _slack_identity(
    creds: dict, profile: dict, raw: dict, user_data: dict
) -> AccountIdentity:
    team_name = (
        _nested(raw, "team", "name")
        or _nested(raw, "team_name")
        or _nested(profile, "team", "name")
    )
    team_id = _nested(raw, "team", "id") or _nested(raw, "team_id")
    user_id = (
        _nested(raw, "authed_user", "id")
        or _nested(raw, "user_id")
        or _nested(profile, "user_id")
    )
    bot_user_id = _nested(raw, "bot_user_id") or _nested(profile, "bot_id")
    provider_account_id = user_id or bot_user_id or team_id
    return AccountIdentity(
        provider_account_id=provider_account_id,
        display_name=team_name or team_id or provider_account_id,
    )


def _github_identity(profile: dict) -> AccountIdentity:
    """GitHub's `users/get-authenticated` response: `login` is the stable,
    always-present handle (id numerically also works but `login` is what a
    git credential/commit-author setup actually wants); `email` is commonly
    null when the account has "keep my email address private" enabled, which
    is normal and not an error -- callers needing a git-committable email
    fall back to GitHub's own noreply convention (`{login}@users.noreply.
    github.com`), not this function's job to decide.
    """
    login = _nested(profile, "login")
    email = _nested(profile, "email")
    return AccountIdentity(
        provider_account_id=login,
        email=email,
        display_name=login or email,
    )


def _generic_identity(
    creds: dict, profile: dict, raw: dict, user_data: dict
) -> AccountIdentity:
    email = _nested(profile, "email") or _str(creds.get("email"))
    provider_account_id = (
        _nested(raw, "provider_account_id")
        or _nested(raw, "user", "id")
        or _nested(raw, "user_id")
        or _nested(raw, "id")
        or _nested(user_data, "id")
        or _nested(user_data, "sub")
        or email
    )
    # This fallback covers most of the catalog: Composio-managed OAuth apps with
    # no dedicated handler above. There's no universal email/name field across
    # toolkits, so prefer (in order): a user-set Composio alias; a per-toolkit
    # username/account label (subdomain/shop/site name/instance -- e.g. a
    # Zendesk subdomain or Shopify store name); Composio's auto-generated,
    # toolkit-agnostic word_id ("github_red-castle") purpose-built for
    # telling multiple accounts of the same app apart; then the raw ids
    # already resolved above.
    labeled_fallback = (
        _nested(raw, "alias")
        or _nested(raw, "username")
        or _nested(raw, "site_name")
        or _nested(raw, "instance_name")
        or _nested(raw, "shop")
        or _nested(raw, "subdomain")
        or _nested(raw, "domain")
        or _nested(raw, "word_id")
        or provider_account_id
        or _nested(raw, "account_id")
        or _nested(raw, "account_url")
    )
    return AccountIdentity(
        provider_account_id=provider_account_id,
        email=email,
        display_name=email or labeled_fallback,
    )


# --- Reading identity fields straight off a credential/profile pair -----------
#
# `resolve_account_identity` above answers "who is this account", per connector.
# The three below answer the narrower questions the OAuth callback asks while it
# still has the raw provider payloads in hand, and they are deliberately
# connector-agnostic: a path list rather than a handler per app. They lived on
# `ConnectorService` as `_extract_*` methods, which made them look like service
# behaviour when they are pure functions over provider JSON.

_EMAIL_PATHS = (
    "email",
    "emailAddress",
    "email_address",
    "emailaddress",
    "authed_user.email",
    "user.email",
    "user.profile.email",
    "profile.email",
    "user_info.user.profile.email",
    "user_info.user.email",
    # Microsoft Graph (Outlook/Teams): `mail` can be null for some accounts, in
    # which case userPrincipalName carries the address.
    "mail",
    "userPrincipalName",
)

# Where each connector states the id that identifies the connected account, in
# the profile its own "who am I" operation returns.
_PROFILE_ACCOUNT_ID_PATHS: dict[str, tuple[str, ...]] = {
    "gmail": ("email_address", "emailAddress", "email"),
    "slack": (
        "user_id",
        "auth_test.user_id",
        "user_info.user.id",
        "user",
        "bot_id",
    ),
    "google_drive": ("user.permission_id", "user.email_address"),
    "github": ("login",),
}


def _dotted(data: object, path: str) -> str | None:
    """The string at a dotted path, or None if anything on the way is not one."""
    if not isinstance(data, dict):
        return None
    current: Any = data
    for part in path.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current if isinstance(current, str) else None


def _payloads(credentials: object) -> tuple[ProviderPayload, ProviderPayload]:
    """The two free-form provider blobs a credential carries.

    Read off the model rather than through `model_dump`: these are the only
    fields wanted, and a `user_data` the serializer chokes on would otherwise
    turn into an account with no identity at all.
    """
    if isinstance(credentials, dict):
        raw, user = credentials.get("raw_response"), credentials.get("user_data")
    else:
        raw = getattr(credentials, "raw_response", None)
        user = getattr(credentials, "user_data", None)
    return (
        raw if isinstance(raw, dict) else {},
        user if isinstance(user, dict) else {},
    )


def account_email_from(
    connector_id: str, credentials: object, profile: ProviderPayload | None
) -> str | None:
    """The account holder's own address, from wherever the provider put it."""
    raw_response, user_data = _payloads(credentials)
    for source in (profile or {}, user_data, raw_response):
        for path in _EMAIL_PATHS:
            value = _dotted(source, path)
            if value and "@" in value:
                return value
    if connector_id == "gmail":
        value = _dotted(profile or {}, "email_address")
        if value and "@" in value:
            return value
    return None


def provider_account_id_from_profile(
    connector_id: str, profile: ProviderPayload | None
) -> str | None:
    """The connected account's id, as its own profile response states it."""
    for path in _PROFILE_ACCOUNT_ID_PATHS.get(connector_id, ()):
        value = _dotted(profile, path)
        if value:
            return value
    return None


def provider_account_id_from_credentials(
    connector_id: str, credentials: object
) -> str | None:
    """The connected account's id, as the token response states it."""
    raw_response, user_data = _payloads(credentials)
    if (connector_id or "").lower() == "slack":
        # Slack user events use authed_user.id as external user identity.
        return (
            _nested(raw_response, "authed_user", "id")
            or _nested(raw_response, "user", "id")
            or _nested(raw_response, "user_id")
        )

    # Generic fallbacks across providers.
    return (
        _nested(raw_response, "provider_account_id")
        or _nested(raw_response, "user", "id")
        or _nested(raw_response, "user_id")
        or _nested(raw_response, "id")
        or _nested(user_data, "provider_account_id")
        or _nested(user_data, "user", "id")
        or _nested(user_data, "user_id")
        or _nested(user_data, "id")
        or _nested(user_data, "sub")
        or _nested(user_data, "oid")
    )
