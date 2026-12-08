from urllib.parse import urlparse

from supertokens_python import init, InputAppInfo, SupertokensConfig
from supertokens_python.ingredients.emaildelivery.types import EmailDeliveryConfig
from supertokens_python.recipe import (
    dashboard,
    emailpassword,
    emailverification,
    passwordless,
    session,
)
from supertokens_python.recipe.thirdparty.provider import (
    ProviderInput,
    ProviderConfig,
    ProviderClientConfig,
)
from supertokens_python.recipe import thirdparty
from app.core.config import EMBEDDED_SUPERTOKENS_CORE_URL, reveal_secret, settings
from app.modules.identity.infrastructure.supertokens_auth.override_email_password import (
    override_emailpassword_functions,
)
from app.modules.identity.infrastructure.supertokens_auth.override_email_password_apis import (
    override_emailpassword_apis,
)
from app.modules.identity.infrastructure.supertokens_auth.apple import apple_provider
from app.modules.identity.infrastructure.supertokens_auth.override_thirdparty import (
    override_thirdparty_functions,
)
from app.modules.identity.infrastructure.supertokens_auth.override_session import (
    override_session_functions,
)
from app.modules.identity.infrastructure.supertokens_auth.email_delivery import (
    LemmaPasswordResetEmailService,
    LemmaVerificationEmailService,
)
from app.modules.identity.infrastructure.supertokens_auth.override_email_verification import (
    override_email_verification_apis,
    override_email_verification_functions,
)
from app.modules.identity.infrastructure.supertokens_auth.jwks_guard import (
    install_jwks_guard,
    route_jwks_to_network,
)
from app.modules.identity.infrastructure.supertokens_auth.querier_client import (
    install_shared_querier_client,
    route_querier_to_network,
)
from app.core.log.log import get_logger
from app.modules.identity.config import identity_settings
from app.modules.identity.infrastructure.supertokens_auth.passwordless_challenges import (
    private_passwordless_apis,
)

logger = get_logger(__name__)


def email_verification_mode():
    return "REQUIRED" if settings.auth_email_verification_required else None


def _supertokens_api_domain() -> str:
    parsed_api_url = urlparse(settings.api_url)
    api_path = parsed_api_url.path.rstrip("/")
    gateway_path = identity_settings.supertokens_api_gateway_path

    if (
        parsed_api_url.scheme
        and parsed_api_url.netloc
        and api_path
        and (gateway_path == api_path or gateway_path.startswith(f"{api_path}/"))
    ):
        return f"{parsed_api_url.scheme}://{parsed_api_url.netloc}"

    return settings.api_url


def build_supertokens_app_info() -> InputAppInfo:
    return InputAppInfo(
        app_name=settings.app_name,
        api_domain=_supertokens_api_domain(),
        website_domain=settings.auth_frontend_url,
        api_gateway_path=identity_settings.supertokens_api_gateway_path,
        api_base_path=identity_settings.supertokens_api_base_path,
        website_base_path=identity_settings.auth_website_base_path,
    )


def build_thirdparty_providers() -> list[ProviderInput]:
    providers: list[ProviderInput] = []

    if identity_settings.is_google_oauth_configured():
        assert identity_settings.google_client_id is not None
        providers.append(
            ProviderInput(
                config=ProviderConfig(
                    third_party_id="google",
                    clients=[
                        ProviderClientConfig(
                            client_id=identity_settings.google_client_id,
                            client_secret=reveal_secret(
                                identity_settings.google_client_secret
                            ),
                        ),
                    ],
                ),
            )
        )

    if identity_settings.is_microsoft_oauth_configured():
        assert identity_settings.microsoft_client_id is not None
        tenant_id = identity_settings.microsoft_tenant_id or "common"
        microsoft_base_url = (
            f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0"
        )
        providers.append(
            ProviderInput(
                config=ProviderConfig(
                    third_party_id="active-directory",
                    name="Microsoft",
                    clients=[
                        ProviderClientConfig(
                            client_id=identity_settings.microsoft_client_id,
                            client_secret=reveal_secret(
                                identity_settings.microsoft_client_secret
                            ),
                            scope=["openid", "email", "profile"],
                        ),
                    ],
                    authorization_endpoint=f"{microsoft_base_url}/authorize",
                    token_endpoint=f"{microsoft_base_url}/token",
                    user_info_endpoint="https://graph.microsoft.com/oidc/userinfo",
                )
            )
        )

    apple = apple_provider(identity_settings)
    if apple is not None:
        providers.append(apple)

    return providers


#: The configured ``supertokens_core_url`` while the embedded placeholder stands
#: in for it, so a return to SuperTokens Core in the same process uses it again.
#: A one-slot list rather than a ``global`` rebinding.
_network_core_url: list[str] = [settings.supertokens_core_url]  # memory: bounded one slot


def initialize_supertokens():
    # Before init, so no verification can run against the unguarded function.
    install_jwks_guard()
    # Likewise before init: the querier is what every verification goes through.
    install_shared_querier_client()
    embedded = identity_settings.uses_embedded_auth_core()
    if embedded:
        # Lemma Desktop: this process answers the core API itself. Everything
        # below is unchanged, except the dashboard, which needs a real core.
        # The URL is set on the shared settings so whatever else reads it --
        # the readiness probe -- knows the core is in-process.
        from app.modules.identity.infrastructure.authcore.install import (
            install_embedded_core,
        )

        install_embedded_core()
        if settings.supertokens_core_url != EMBEDDED_SUPERTOKENS_CORE_URL:
            _network_core_url[0] = settings.supertokens_core_url
        settings.supertokens_core_url = EMBEDDED_SUPERTOKENS_CORE_URL
    else:
        # A no-op unless this process embedded the core before (a test session
        # that ran both ways): then it must stop routing there, and talk to the
        # core URL it was configured with, not the embedded placeholder.
        route_querier_to_network()
        route_jwks_to_network()
        if settings.supertokens_core_url == EMBEDDED_SUPERTOKENS_CORE_URL:
            settings.supertokens_core_url = _network_core_url[0]
    init(
        app_info=build_supertokens_app_info(),
        supertokens_config=SupertokensConfig(
            connection_uri=settings.supertokens_core_url,
        ),
        framework="fastapi",
        recipe_list=[
            session.init(
                cookie_domain=identity_settings.session_cookie_domain,
                # The domain we are migrating *away* from, for one release.
                #
                # Changing `cookie_domain` does not replace the cookies already
                # in a browser -- it mints a second set beside them. The browser
                # then sends both, and SuperTokens answers the refresh with
                # `The request contains multiple session cookies`, a 500. The
                # SDK reads a 500 as retryable and asks again, per query, for
                # ever: an install that had crossed the host-only ->
                # `.lemma.localhost` change logged 30 of those and 17 500s.
                #
                # Set, this clears the old pair instead of colliding with it.
                older_cookie_domain=identity_settings.session_cookie_older_domain,
                cookie_secure=identity_settings.session_cookie_secure,
                cookie_same_site=identity_settings.session_cookie_same_site,
                override=session.SessionOverrideConfig(
                    functions=override_session_functions
                ),
            ),
            emailpassword.init(
                override=emailpassword.InputOverrideConfig(
                    functions=override_emailpassword_functions,
                    apis=override_emailpassword_apis,
                ),
                email_delivery=EmailDeliveryConfig(
                    service=LemmaPasswordResetEmailService()
                ),
            ),
            passwordless.init(
                contact_config=passwordless.ContactEmailOnlyConfig(),
                flow_type="USER_INPUT_CODE",
                override=passwordless.PasswordlessOverrideConfig(
                    apis=private_passwordless_apis,
                ),
            ),
            *(
                [
                    emailverification.init(
                        mode="REQUIRED",
                        email_delivery=EmailDeliveryConfig(
                            service=LemmaVerificationEmailService()
                        ),
                        override=emailverification.EmailVerificationOverrideConfig(
                            functions=override_email_verification_functions,
                            apis=override_email_verification_apis,
                        ),
                    )
                ]
                if settings.auth_email_verification_required
                else []
            ),
            *([] if embedded else [dashboard.init()]),
            thirdparty.init(
                override=thirdparty.InputOverrideConfig(
                    functions=override_thirdparty_functions
                ),
                sign_in_and_up_feature=thirdparty.SignInAndUpFeature(
                    providers=build_thirdparty_providers()
                ),
            ),
        ],
        mode="asgi",
    )
