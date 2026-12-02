"""Agent surfaces module configuration (native messaging platforms).

Field names are unchanged from the former monolithic ``Settings`` so the
environment variables resolve identically (``SLACK_SIGNING_SECRET``,
``TELEGRAM_BOT_TOKEN``, ``MICROSOFT_BOT_APP_ID``, ``SURFACE_*``, …).

Note: ``microsoft_tenant_id`` and ``microsoft_client_*`` are the *login* OAuth
settings and stay in core/identity — only the Teams *bot* (``microsoft_bot_*``)
belongs here.
"""

from typing import Optional

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from app.core.settings_env import dotenv_path
from app.modules.agent_surfaces.domain.telegram_init_data import (
    TELEGRAM_INIT_DATA_PUBLIC_KEY_HEX,
)


class SurfaceSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=dotenv_path(),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Inbound email identity (see platforms/email_authentication.py)
    surface_email_trusted_authserv_ids: str = Field(
        default="amazonses.com",
        description=(
            "Comma-separated authserv-ids whose Authentication-Results headers are "
            "believed. Anyone can put that header in a message they send; naming "
            "the receiving service is what makes reading it a check rather than a "
            "claim. Defaults to the one Lemma's own inbound actually uses -- "
            "Resend receives through SES, which writes 'amazonses.com' -- so the "
            "check is real out of the box. Change it only if inbound mail reaches "
            "this deployment through a different receiver; emptying it falls back "
            "to believing whichever header came first, which is what a forged one "
            "arrives as when the receiver adds none of its own."
        ),
    )

    # Microsoft Teams bot (separate from login OAuth)
    microsoft_bot_app_id: Optional[str] = Field(
        default=None,
        description=(
            "Microsoft App ID for the Lemma Teams bot (separate from the login OAuth app). "
            "Used to acquire Bot Framework and Graph API tokens via client_credentials grant."
        ),
    )
    microsoft_bot_app_password: Optional[SecretStr] = Field(
        default=None,
        description="Client secret for the Lemma Teams bot App Registration.",
    )
    microsoft_bot_tenant_id: Optional[str] = Field(
        default=None,
        description=(
            "Azure tenant ID where the Lemma bot App Registration lives (Lemma's own tenant). "
            "Used as the token endpoint tenant when acquiring Bot Framework tokens. "
            "If omitted, falls back to 'botframework.com' (multi-tenant default)."
        ),
    )
    microsoft_bot_openid_config_url: Optional[str] = Field(
        default=None,
        description=(
            "Optional override for the Bot Framework OpenID configuration URL. "
            "Useful for local testing of Teams webhook JWT validation."
        ),
    )
    microsoft_bot_oauth_base_url: Optional[str] = Field(
        default=None,
        description=(
            "Optional override for the Azure AD OAuth token endpoint base "
            "(normally 'https://login.microsoftonline.com'). Useful for local "
            "testing of Bot Framework/Graph token acquisition."
        ),
    )
    microsoft_bot_service_extra_host: Optional[str] = Field(
        default=None,
        description=(
            "One more host, besides Microsoft's Bot Framework endpoints, that a "
            "Teams activity's serviceUrl may name and so receive the bot token. "
            "For test doubles and gateways only; it joins the allow-list, it "
            "does not replace it."
        ),
    )
    microsoft_bot_app_name: Optional[str] = Field(
        default=None,
        description=(
            "Human-friendly display name of the Lemma Teams bot, used as the "
            "surface reach handle when the Graph servicePrincipal lookup is "
            "unavailable (e.g. Application.Read.All not consented)."
        ),
    )

    # Slack
    slack_signing_secret: Optional[SecretStr] = Field(
        default=None,
        description="Slack signing secret for verifying native Slack webhook requests",
    )
    slack_app_id: Optional[str] = Field(
        default=None,
        description=(
            "App id of this deployment's own Slack app (the 'A0…' Slack shows on "
            "the app's Basic Information page). Inbound events name the app they "
            "came from, and the shared webhook may also serve orgs running their "
            "own Slack app, so this is how an event is matched to us rather than "
            "to them. An account connected through OAuth stores its own app id, "
            "which wins; this is the fallback for one that did not."
        ),
    )
    slack_home_logo_url: Optional[str] = Field(
        default=None,
        description=(
            "Public https URL of the logo shown on the Slack App Home. Slack "
            "fetches this from its own servers, so a localhost or private URL "
            "silently renders nothing — leave unset rather than pointing at one."
        ),
    )
    slack_app_token: Optional[SecretStr] = Field(
        default=None,
        description="Slack Socket Mode app-level token for local surface receivers",
    )

    # WhatsApp Business API
    whatsapp_access_token: Optional[SecretStr] = Field(
        default=None, description="WhatsApp Business API access token (NATIVE mode)"
    )
    whatsapp_onboarding_email_flow_id: str | None = None
    whatsapp_onboarding_code_flow_id: str | None = None
    whatsapp_phone_number_id: Optional[str] = Field(
        default=None, description="WhatsApp Business phone number ID (NATIVE mode)"
    )
    whatsapp_waba_id: Optional[str] = Field(
        default=None, description="WhatsApp Business Account ID (NATIVE mode)"
    )
    whatsapp_verify_token: Optional[SecretStr] = Field(
        default=None, description="WhatsApp webhook verification token"
    )
    whatsapp_app_secret: Optional[SecretStr] = Field(
        default=None,
        description="Meta app secret for verifying WhatsApp webhook signatures",
    )
    whatsapp_reengage_template: str | None = Field(
        default=None,
        description=(
            "An approved message template on the shared WhatsApp number's "
            "business account, sent to a member whose 24-hour window has closed "
            "on a surface with no template of its own. Unset, such a message is "
            "refused."
        ),
    )
    whatsapp_reengage_template_language: str = Field(
        default="en_US",
        description="The language code of WHATSAPP_REENGAGE_TEMPLATE.",
    )
    whatsapp_display_phone_number: Optional[str] = Field(
        default=None,
        description=(
            "Human-messageable global Lemma WhatsApp number. When omitted, the "
            "number is resolved from Meta using whatsapp_phone_number_id."
        ),
    )

    # Telegram
    telegram_bot_token: Optional[SecretStr] = Field(
        default=None, description="Telegram bot token (NATIVE mode)"
    )
    telegram_webhook_secret: Optional[SecretStr] = Field(
        default=None,
        description="Secret token expected in native Telegram webhook requests",
    )
    telegram_init_data_public_key: str = Field(
        default=TELEGRAM_INIT_DATA_PUBLIC_KEY_HEX,
        description=(
            "Telegram's Ed25519 key, as hex, that a Mini App's initData is "
            "checked against. Production's unless this deployment's bots run "
            "on Telegram's test environment."
        ),
    )
    telegram_manager_bot_token: Optional[SecretStr] = Field(
        default=None,
        description=(
            "Token for the Telegram control-plane bot that provisions dedicated "
            "managed bots for surfaces."
        ),
    )
    telegram_manager_bot_username: Optional[str] = Field(
        default=None,
        description=(
            "Username of the Telegram control-plane bot, without or with the @ "
            "prefix. Optional: the token already says which bot this is, and "
            "the setup link is built from the username Telegram reports for it. "
            "This is the fallback for a deployment Telegram cannot be asked "
            "about, and a stale value here can no longer send anybody to a bot "
            "that does not exist."
        ),
    )
    telegram_manager_webhook_secret: Optional[SecretStr] = Field(
        default=None,
        description="Secret token expected on Telegram manager webhook requests.",
    )

    # Resend (system email surface)
    # No default. A fallback domain looks like configuration and is not: it
    # mints addresses on a domain nobody owns, which deliver nowhere and whose
    # replies match no surface. Absent means "email is not set up", which the
    # code says out loud rather than papering over.
    resend_inbound_domain: Optional[str] = Field(
        default=None,
        description=(
            "Verified catch-all domain for agent inbound addresses "
            "(agent.pod@<domain>). Required to use the Resend surface."
        ),
    )
    resend_from_name: str = Field(
        default="Lemma", description="Display name on outbound Resend emails"
    )
    # There was a RESEND_AUTO_PROVISION_ENABLED here, defaulting off. It was a
    # second thing to get right on top of the API key and the domain, and being
    # per-process it could be — and on dev was — true where the catalog runs and
    # false where sends run, so the UI offered email and delivery reported "no
    # active surface". Whether a mailbox can be minted is now the same
    # key-and-domain question the catalog already asks, and the abuse concern it
    # was standing in for is a send cap (``notification_rate_limiter``), which
    # bounds the thing that actually costs us: mail out of a shared domain.

    # Surface webhook ingress + runtime
    surface_webhook_security_enabled: bool = Field(
        default=True,
        description=(
            "Enable signature, token, and JWT verification for agent-surface "
            "webhook ingress. Disable only for local development when testing with "
            "temporary public URLs: setting it false is honoured when ENVIRONMENT "
            "is local or testing, and ignored everywhere else (the checks stay on "
            "and a warning is logged at startup)."
        ),
    )
    surface_event_dedupe_ttl_seconds: int = Field(
        default=900,
        description="Short TTL for Redis-based agent surface webhook dedupe keys.",
    )
    surface_onboarding_ttl_seconds: int = Field(
        default=1800,
        gt=0,
        description=(
            "Maximum pending chat signup lifetime, capped at thirty minutes. "
            "Messages do not extend this deadline or the verification code expiry."
        ),
    )
    surface_stranger_reply_window_seconds: int = Field(
        default=3600,
        description=(
            "How long before a sender we cannot place is told again how to get "
            "access. Message-level dedupe stops a redelivery and nothing else, "
            "so without this every message from a stranger earned its own reply. "
            "An hour is long enough that someone retrying is not told twice, and "
            "short enough that coming back later still gets an answer."
        ),
    )
    surface_outsider_turns_per_group_per_day: int = Field(
        default=200,
        description=(
            "How many questions from people outside the pod one group may put to "
            "its bot in a day. A ceiling on what a busy or hostile group can "
            "spend, not a quota a working group should meet."
        ),
    )
    surface_contact_turns_per_person_per_10_minutes: int = Field(
        default=10,
        description=(
            "How many messages one person outside the pod may put to its bot "
            "within ten minutes, counted together wherever they write -- in "
            "private, by email, in a group, on a web chat -- before it stops "
            "answering them for the rest of the window. Everyone else, members "
            "included, is unaffected."
        ),
    )
    surface_contact_turns_per_surface_per_day: int = Field(
        default=1000,
        description=(
            "How many messages from contacts one bot answers in a day. A ceiling "
            "on what a flood can spend; the organization's contacts cap is the "
            "ceiling on money."
        ),
    )
    surface_web_sessions_per_widget_per_day: int = Field(
        default=2000,
        description=(
            "How many chats one web widget may start in a day. Its public key "
            "is on a web page for anybody to copy, so this is the ceiling on "
            "what copying it can cost."
        ),
    )
    surface_web_submissions_per_widget_per_day: int = Field(
        default=500,
        description=(
            "How many answers one web form -- a table opened to people "
            "outside -- takes in a day, whichever widget's page they come "
            "through, unless the member who opened it set its own (up to "
            "PUBLIC_WEB_ANSWERS_PER_FORM_PER_DAY_MAX). The name is older than "
            "counting per form."
        ),
    )
    surface_web_attachment_max_bytes: int = Field(
        default=10 * 1024 * 1024,
        gt=0,
        description=(
            "The largest file a person outside may attach to one answer of a "
            "web form. Anybody with the page can send one, so it is smaller "
            "than a member's upload."
        ),
    )
    surface_web_attachments_max_bytes: int = Field(
        default=25 * 1024 * 1024,
        gt=0,
        description=(
            "The most one web form response may carry, every attached file "
            "and answer together."
        ),
    )
    surface_web_reads_per_widget_per_day: int = Field(
        default=20000,
        description=(
            "How many times pages may read Public tables through one web widget "
            "in a day. Reads start no agent work, so this is a crawl ceiling, "
            "not a cost one."
        ),
    )
    surface_web_stream_seconds: int = Field(
        default=300,
        description=(
            "How long one visitor's live stream stays open before the page "
            "reconnects. Each open stream holds a realtime subscription, so "
            "this bounds what an open tab costs."
        ),
    )
    surface_new_contacts_per_surface_per_day: int = Field(
        default=200,
        description=(
            "How many strangers one bot set to answer anyone may turn into "
            "contacts in a day. Past it, new senders go unanswered until the "
            "next day; contacts it already knows are unaffected."
        ),
    )
    surface_parked_mail_notes_per_surface_per_hour: int = Field(
        default=20,
        ge=0,
        description=(
            "How many inbox notes about unverified email one bot leaves in an "
            "hour. Anybody can forge mail from as many addresses as they like; "
            "past this, one note says more arrived, and the rest of the hour's "
            "are logged only."
        ),
    )
    surface_allow_unverified_phone_match: bool = Field(
        default=False,
        description=(
            "Route a WhatsApp/Telegram sender to the Lemma user whose profile "
            "carries their phone number even when that number was never verified. "
            "Off by default: anyone can write another person's number on their own "
            "profile, and when that person messages the bot the message -- and the "
            "agent's reply, sent from the shared number -- goes to whoever wrote "
            "it. Turning it on trades that narrow impersonation risk for not "
            "turning away real users who typed their own number and never verified "
            "it. A verified owner always wins; among unverified claims, a number claimed by more than one profile never matches."
        ),
    )

    # Native receiver toggles (worker process)
    enable_telegram_polling_mode: bool = Field(
        default=False,
        description=(
            "Start the native Telegram getUpdates receiver from the worker process. "
            "This is intended for local/server environments without Telegram webhooks."
        ),
    )
    enable_telegram_manager_polling_mode: bool = Field(
        default=False,
        description=(
            "Poll the Telegram manager bot from the worker process. Intended for "
            "local development without a public HTTPS webhook."
        ),
    )
    enable_slack_socket_mode: bool = Field(
        default=False,
        description=(
            "Start the native Slack Socket Mode receiver from the worker process. "
            "Requires SLACK_APP_TOKEN. Workspace bot credentials are resolved from "
            "the matched surface account."
        ),
    )
    surface_send_backoff_scale: float = Field(
        default=1.0,
        gt=0,
        description=(
            "Multiplies the exponential wait between inline retries of a "
            "platform send (0.5s doubling to 8s). Attempt counts and a "
            "platform's Retry-After are unchanged. Tests that make a fake "
            "platform fail on purpose shrink it. Env: "
            "``SURFACE_SEND_BACKOFF_SCALE``."
        ),
    )
    enable_resend_polling_mode: bool = Field(
        default=False,
        description=(
            "Poll Resend's received-emails API from the worker process instead of "
            "receiving inbound email over a public webhook. Intended for the "
            "desktop app and other local/server environments without a public "
            "HTTPS URL. Requires RESEND_API_KEY and RESEND_INBOUND_DOMAIN."
        ),
    )


surface_settings = SurfaceSettings()


def resolve_resend_inbound_secret() -> str | None:
    """The signing secret for the Resend webhook carrying inbound email.

    One setting, ``RESEND_WEBHOOK_SECRET``, owned by core because the API key
    and sender identity already live there and splitting a provider's config
    across two Settings classes is what produced two secrets, two API keys and
    two answers to "which domain do we send from".
    """
    from app.core.config import reveal_secret, settings

    return (reveal_secret(settings.resend_webhook_secret) or "").strip() or None


def resolve_resend_api_key() -> str | None:
    """The Resend API key, read from its single home in core settings."""
    from app.core.config import reveal_secret, settings

    return (reveal_secret(settings.resend_api_key) or "").strip() or None


def surface_webhook_verification_enabled() -> bool:
    """Whether an inbound surface webhook has its authenticity checked.

    ``SURFACE_WEBHOOK_SECURITY_ENABLED=false`` turns off *every* signature,
    token and JWT check on *every* platform at once, and it is documented for
    local development against a temporary public URL. It is also a plain
    boolean in the same ``.env`` as everything else, so one copied line carries
    it into a deployment -- where an unsigned POST to the shared Telegram
    endpoint is accepted, and a forged ``from.username`` resolves straight to
    that person's Lemma identity for the agent to then run as.

    So it is honoured only where it was meant to be used. Everywhere else the
    checks stay on and the flag is a no-op; ``log_surface_webhook_security()``
    says so once at startup rather than leaving the deployment to guess.
    """
    from app.core.exposure import local_relaxations_allowed

    if surface_settings.surface_webhook_security_enabled:
        return True
    return not local_relaxations_allowed()


def log_surface_webhook_security() -> None:
    """Say at startup when webhook verification is off, or asked to be.

    Nothing said so before -- not the logs, not ``/surfaces/{name}/setup``, not
    the surfaces list -- so a deployment running unverified looked exactly like
    one that was not.
    """
    from app.core.config import settings
    from app.core.log.log import get_logger

    if surface_settings.surface_webhook_security_enabled:
        return
    logger = get_logger(__name__)
    if settings.is_local_mode():
        logger.warning(
            "agent_surfaces.config.surface_webhook_verification_disabled.degraded",
            environment=settings.environment,
        )
        return
    logger.warning(
        "agent_surfaces.config.surface_webhook_verification_flag_ignored.degraded",
        environment=settings.environment,
    )
