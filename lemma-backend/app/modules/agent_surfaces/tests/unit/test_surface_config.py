"""Golden test for agent_surfaces config: env-var names + defaults preserved."""

from __future__ import annotations

import pytest
from pydantic import SecretStr

from app.core.config import reveal_secret
from app.modules.agent_surfaces.config import SurfaceSettings
from app.modules.agent_surfaces.domain.telegram_init_data import (
    TELEGRAM_INIT_DATA_PUBLIC_KEY_HEX,
)

pytestmark = pytest.mark.unit

# (field, ENV var, default) transcribed from the former app/core/config.py.
EXPECTED = [
    (
        "surface_email_trusted_authserv_ids",
        "SURFACE_EMAIL_TRUSTED_AUTHSERV_IDS",
        "amazonses.com",
    ),
    ("microsoft_bot_app_id", "MICROSOFT_BOT_APP_ID", None),
    ("microsoft_bot_app_password", "MICROSOFT_BOT_APP_PASSWORD", None),
    ("microsoft_bot_tenant_id", "MICROSOFT_BOT_TENANT_ID", None),
    ("microsoft_bot_openid_config_url", "MICROSOFT_BOT_OPENID_CONFIG_URL", None),
    ("microsoft_bot_oauth_base_url", "MICROSOFT_BOT_OAUTH_BASE_URL", None),
    ("microsoft_bot_service_extra_host", "MICROSOFT_BOT_SERVICE_EXTRA_HOST", None),
    ("microsoft_bot_app_name", "MICROSOFT_BOT_APP_NAME", None),
    ("slack_signing_secret", "SLACK_SIGNING_SECRET", None),
    ("slack_app_id", "SLACK_APP_ID", None),
    ("slack_app_token", "SLACK_APP_TOKEN", None),
    ("slack_home_logo_url", "SLACK_HOME_LOGO_URL", None),
    ("whatsapp_access_token", "WHATSAPP_ACCESS_TOKEN", None),
    ("whatsapp_phone_number_id", "WHATSAPP_PHONE_NUMBER_ID", None),
    ("whatsapp_onboarding_email_flow_id", "WHATSAPP_ONBOARDING_EMAIL_FLOW_ID", None),
    ("whatsapp_onboarding_code_flow_id", "WHATSAPP_ONBOARDING_CODE_FLOW_ID", None),
    ("whatsapp_waba_id", "WHATSAPP_WABA_ID", None),
    ("whatsapp_verify_token", "WHATSAPP_VERIFY_TOKEN", None),
    ("whatsapp_app_secret", "WHATSAPP_APP_SECRET", None),
    ("whatsapp_display_phone_number", "WHATSAPP_DISPLAY_PHONE_NUMBER", None),
    ("whatsapp_reengage_template", "WHATSAPP_REENGAGE_TEMPLATE", None),
    (
        "whatsapp_reengage_template_language",
        "WHATSAPP_REENGAGE_TEMPLATE_LANGUAGE",
        "en_US",
    ),
    ("telegram_bot_token", "TELEGRAM_BOT_TOKEN", None),
    ("telegram_webhook_secret", "TELEGRAM_WEBHOOK_SECRET", None),
    (
        "telegram_init_data_public_key",
        "TELEGRAM_INIT_DATA_PUBLIC_KEY",
        TELEGRAM_INIT_DATA_PUBLIC_KEY_HEX,
    ),
    ("telegram_manager_bot_token", "TELEGRAM_MANAGER_BOT_TOKEN", None),
    ("telegram_manager_bot_username", "TELEGRAM_MANAGER_BOT_USERNAME", None),
    (
        "telegram_manager_webhook_secret",
        "TELEGRAM_MANAGER_WEBHOOK_SECRET",
        None,
    ),
    ("resend_inbound_domain", "RESEND_INBOUND_DOMAIN", None),
    ("resend_from_name", "RESEND_FROM_NAME", "Lemma"),
    # RESEND_AUTO_PROVISION_ENABLED was here. Whether a mailbox can be minted is
    # now the same key-and-domain question the surfaces catalog asks, so the UI
    # and the send path cannot disagree — and the shared-domain reputation it was
    # guarding is bounded by the per-pod daily send cap instead.
    ("surface_webhook_security_enabled", "SURFACE_WEBHOOK_SECURITY_ENABLED", True),
    ("surface_event_dedupe_ttl_seconds", "SURFACE_EVENT_DEDUPE_TTL_SECONDS", 900),
    ("surface_onboarding_ttl_seconds", "SURFACE_ONBOARDING_TTL_SECONDS", 1800),
    (
        "surface_stranger_reply_window_seconds",
        "SURFACE_STRANGER_REPLY_WINDOW_SECONDS",
        3600,
    ),
    (
        "surface_allow_unverified_phone_match",
        "SURFACE_ALLOW_UNVERIFIED_PHONE_MATCH",
        False,
    ),
    (
        "surface_outsider_turns_per_group_per_day",
        "SURFACE_OUTSIDER_TURNS_PER_GROUP_PER_DAY",
        200,
    ),
    (
        "surface_contact_turns_per_person_per_10_minutes",
        "SURFACE_CONTACT_TURNS_PER_PERSON_PER_10_MINUTES",
        10,
    ),
    (
        "surface_contact_turns_per_surface_per_day",
        "SURFACE_CONTACT_TURNS_PER_SURFACE_PER_DAY",
        1000,
    ),
    (
        "surface_web_sessions_per_widget_per_day",
        "SURFACE_WEB_SESSIONS_PER_WIDGET_PER_DAY",
        2000,
    ),
    (
        "surface_web_submissions_per_widget_per_day",
        "SURFACE_WEB_SUBMISSIONS_PER_WIDGET_PER_DAY",
        500,
    ),
    (
        "surface_web_attachment_max_bytes",
        "SURFACE_WEB_ATTACHMENT_MAX_BYTES",
        10 * 1024 * 1024,
    ),
    (
        "surface_web_attachments_max_bytes",
        "SURFACE_WEB_ATTACHMENTS_MAX_BYTES",
        25 * 1024 * 1024,
    ),
    (
        "surface_web_reads_per_widget_per_day",
        "SURFACE_WEB_READS_PER_WIDGET_PER_DAY",
        20000,
    ),
    ("surface_web_stream_seconds", "SURFACE_WEB_STREAM_SECONDS", 300),
    (
        "surface_new_contacts_per_surface_per_day",
        "SURFACE_NEW_CONTACTS_PER_SURFACE_PER_DAY",
        200,
    ),
    (
        "surface_parked_mail_notes_per_surface_per_hour",
        "SURFACE_PARKED_MAIL_NOTES_PER_SURFACE_PER_HOUR",
        20,
    ),
    ("enable_telegram_polling_mode", "ENABLE_TELEGRAM_POLLING_MODE", False),
    (
        "enable_telegram_manager_polling_mode",
        "ENABLE_TELEGRAM_MANAGER_POLLING_MODE",
        False,
    ),
    ("enable_slack_socket_mode", "ENABLE_SLACK_SOCKET_MODE", False),
    ("enable_resend_polling_mode", "ENABLE_RESEND_POLLING_MODE", False),
    ("surface_send_backoff_scale", "SURFACE_SEND_BACKOFF_SCALE", 1.0),
]


def _clear(monkeypatch):
    for _, env, _default in EXPECTED:
        monkeypatch.delenv(env, raising=False)


def test_surface_settings_defaults():
    # Assert the declared field defaults directly (no instantiation) so a
    # developer's local .env — which may carry real surface secrets — can't
    # shadow the code defaults this golden test pins.
    for field, _env, default in EXPECTED:
        assert SurfaceSettings.model_fields[field].default == default, field


def test_surface_settings_field_set_is_exact():
    assert set(SurfaceSettings.model_fields) == {f for f, _e, _d in EXPECTED}


@pytest.mark.parametrize("field,env,default", EXPECTED)
def test_surface_settings_reads_legacy_env_var(monkeypatch, field, env, default):
    _clear(monkeypatch)
    if isinstance(default, bool):
        raw, expected = ("false", False) if default else ("true", True)
    elif isinstance(default, int):
        raw, expected = "123", 123
    elif isinstance(default, float):
        raw, expected = "0.25", 0.25
    else:
        raw, expected = "sentinel", "sentinel"
    monkeypatch.setenv(env, raw)
    # Tokens and signing secrets are SecretStr so a traceback or repr cannot
    # print them; compare what they hold.
    assert reveal_secret(getattr(SurfaceSettings(), field)) == expected


@pytest.mark.parametrize(
    "field",
    [
        "microsoft_bot_app_password",
        "slack_signing_secret",
        "slack_app_token",
        "whatsapp_access_token",
        "whatsapp_verify_token",
        "whatsapp_app_secret",
        "telegram_bot_token",
        "telegram_webhook_secret",
        "telegram_manager_bot_token",
        "telegram_manager_webhook_secret",
    ],
)
def test_surface_secrets_never_print(monkeypatch, field):
    _clear(monkeypatch)
    env = next(env for name, env, _default in EXPECTED if name == field)
    monkeypatch.setenv(env, "do-not-print-me")

    loaded = SurfaceSettings()

    assert isinstance(getattr(loaded, field), SecretStr)
    assert "do-not-print-me" not in repr(loaded)
