from __future__ import annotations

import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Union
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

from app.modules.connectors.api.schemas.connector_operation_schemas import (
    OperationSummary,
)
from app.core.api.schemas import BaseSchema
from app.modules.connectors.api.schemas.strict_patch import StrictPatch
from app.modules.connectors.domain.auth_config import AuthConfigSource
from app.modules.connectors.domain.connector import AuthScheme, ConnectorKind


class OAuth2DefaultsResponseSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    authorization_url: str
    token_url: Optional[str] = None
    userinfo_url: Optional[str] = None
    revoke_url: Optional[str] = None
    default_scopes: List[str] = Field(default_factory=list)
    extra_params: Dict[str, Any] = Field(default_factory=dict)
    access_token_path: str = "access_token"
    refresh_token_path: str = "refresh_token"


class ConnectorKindResponseSchema(BaseModel):
    """One way a connector can be installed.

    Flat rather than a union over the five kinds: a client's job here is to
    decide what to put in an install's `config`, and for that `kind` plus the
    schemas is the whole answer. The per-kind extras below are populated only
    where they apply.
    """

    model_config = ConfigDict(from_attributes=True)

    kind: ConnectorKind
    auth_scheme: AuthScheme = AuthScheme.OAUTH2
    oauth2_defaults: Optional[OAuth2DefaultsResponseSchema] = None
    # Reads the domain model's `auth_config_schema` as well as its own name:
    # `connector.get` builds its response by dumping this model and validating
    # the result again, so a single validation alias would drop the value on
    # the second pass.
    config_schema: Optional[Dict[str, Any]] = Field(
        default=None,
        validation_alias=AliasChoices("auth_config_schema", "config_schema"),
        description="JSON Schema for an install's `config`.",
    )
    credential_schema: Optional[Dict[str, Any]] = None
    supports_org_custom_oauth: bool = False
    system_default_available: bool = False
    discovery: str = "none"
    # `composio` only.
    toolkit_slug: Optional[str] = None
    # `composio` only, and deliberately not merged into `config_schema`. On a
    # Composio kind those two are forms for two different people: `config_schema`
    # holds the *end user's* credential fields, which the connect dialog renders
    # after the install exists, while this holds the *organization's* install
    # fields for a toolkit Composio has no managed credentials for. Writing one
    # into the other empties the connect dialog for every API-key toolkit.
    install_config_schema: Optional[Dict[str, Any]] = Field(
        default=None,
        description=(
            "JSON Schema for the organization-supplied install config, when the "
            "connector cannot be installed with the platform's own credentials."
        ),
    )


# Connector Schemas
class ConnectorResponseSchema(BaseSchema):
    """Schema for connector response."""

    id: str
    # name: str  # Name removed or optional if id is the identifier
    title: Optional[str] = None
    description: Optional[str]
    kinds: List[ConnectorKindResponseSchema] = Field(default_factory=list)
    icon: Optional[str]
    is_active: bool
    created_at: datetime.datetime
    updated_at: datetime.datetime


class ConnectorDetailResponseSchema(ConnectorResponseSchema):
    """Schema for connector details including operation catalog."""

    operations: Dict[str, OperationSummary] = Field(default_factory=dict)
    oauth_redirect_uri: Optional[str] = Field(
        default=None,
        description=(
            "The redirect URI an OAuth app registered for this deployment must "
            "allow -- the callback every sign-in returns to. The same for every "
            "connector; published here because this is what a person reads "
            "while registering their own app, and a hand-built copy of it is "
            "how a wrong path reached users as redirect_uri_mismatch."
        ),
    )


class ConnectorListResponseSchema(BaseModel):
    """Schema for connector list response."""

    items: List[ConnectorResponseSchema]
    limit: int
    next_page_token: Optional[str] = None


# Connect Request Schemas
class ConnectRequestInitiateSchema(BaseModel):
    """Schema for initiating a connect request."""

    connector_id: str | None = Field(None, description="Connector ID to connect")
    auth_config_id: UUID | None = Field(None, description="Auth config ID to connect")
    return_to: Optional[str] = Field(
        default=None,
        description=(
            "Path inside the app to come back to when the flow finishes. Only "
            "a rooted path is accepted; anything else is ignored."
        ),
    )
    connection_fields: dict[str, object] | None = Field(
        default=None,
        description=(
            "Per-connection values the sign-in itself does not carry, such as "
            "Shopify's store `subdomain`. Validated against the connector "
            "kind's `config_schema`; omit for connectors that declare none."
        ),
    )
    pod_id: UUID | None = Field(
        default=None,
        description=(
            "The Lemma (pod) this connect is for. You must be a member. When "
            "the connect completes, the pod's per-member connector for the "
            "installation is reused or declared, and the new account becomes "
            "your default there. Either step failing never fails the connect."
        ),
    )


class ConnectRequestResponseSchema(BaseSchema):
    """Schema for connect request response.

    `attributes` is deliberately absent. The row carries the live OAuth
    `state`, the provider's own handle on the authorization, and the PKCE
    verifier -- the three things that have to survive the redirect and the
    three the caller has no use for. Returning them put the verifier and the
    `state` into browser memory, client-side logs and any HAR capture, which is
    the exposure PKCE exists to survive. The client needs `authorization_url`
    and `id`.
    """

    id: UUID
    user_id: UUID
    organization_id: UUID
    auth_config_id: UUID
    connector_id: str
    authorization_url: Optional[str]
    status: str
    created_at: datetime.datetime
    updated_at: datetime.datetime


class InstallRequestInitiateSchema(BaseModel):
    """Which account still needs its provider-side installation."""

    account_id: UUID = Field(
        ..., description="The connected account the installation is for."
    )
    return_to: Optional[str] = Field(
        default=None,
        description=(
            "Path inside the app to come back to. Only a rooted path is "
            "accepted; anything else is ignored rather than followed."
        ),
    )


class InstallRequestResponseSchema(BaseModel):
    """Where to send somebody to finish installing.

    Only the URL: like a connect request, the `state` on it is a capability and
    does not belong in a response body, browser memory or a HAR capture.
    """

    authorization_url: str = Field(
        ..., description="Provider URL that completes the installation step."
    )


# Account Schemas
class AccountResponseSchema(BaseSchema):
    """Schema for account response."""

    id: UUID
    user_id: UUID
    organization_id: UUID
    auth_config_id: UUID
    connector_id: str
    is_default: bool = False
    status: str
    provider_account_id: Optional[str] = None
    email: Optional[str]
    display_name: Optional[str] = None
    preferences: Optional[Dict[str, Any]]
    allowed_scopes: Optional[List[str]]
    # Include connector info
    connector: Optional[ConnectorResponseSchema] = None
    # The kind of the install backing this account. Not on
    # AccountEntity itself (it lives on the auth config), so the controller
    # sets it explicitly after model_validate via ConnectorService.get_account_kind.
    kind: Optional[str] = None
    # Whether this account can reach anything yet. `status` alone said CONNECTED
    # for a GitHub account with a valid token and no App installation -- true,
    # and useless, because installation is the unit of access and such a token
    # reaches no repository at all. Derived from the account, so listing costs
    # no network; the installations endpoint refines it.
    install_state: str = Field(
        default="READY",
        description=(
            "READY, INSTALL_REQUIRED, CHOOSE_INSTALL or PENDING_APPROVAL. "
            "Anything but READY means the connection cannot reach resources yet."
        ),
    )
    created_at: datetime.datetime
    updated_at: datetime.datetime


class InstallationChoiceSchema(BaseModel):
    """One installation an account could speak for."""

    installation_id: str
    account_login: Optional[str] = None
    account_type: Optional[str] = None
    repository_selection: Optional[str] = Field(
        default=None,
        description=(
            "'all' or 'selected'. A selected installation does not pick up "
            "newly created repositories, which is the commonest reason a "
            "repository is missing."
        ),
    )
    manage_url: str = Field(
        ...,
        description=(
            "Where the person changes this installation's repository access. A "
            "link rather than an API call: the endpoints that add or remove a "
            "repository accept only classic personal access tokens."
        ),
    )


class AccountInstallationsSchema(BaseModel):
    """What an account can actually reach, asked of the provider."""

    install_state: str
    installation_id: Optional[str] = None
    choices: List[InstallationChoiceSchema] = Field(default_factory=list)
    waiting_on: Optional[str] = Field(
        default=None,
        description=(
            "With PENDING_APPROVAL, whose act it waits on: `github_admin` (an "
            "admin of the GitHub account it is installed on), "
            "`github_permission` (an owner accepting the App's Members: read "
            "on GitHub), or `lemma_admin` (someone who may install apps for "
            "this organization)."
        ),
    )


class GithubInstallationHolderSchema(BaseModel):
    """One Lemma organization holding a GitHub App installation."""

    organization_id: UUID
    organization_name: Optional[str] = None
    bound_at: datetime.datetime
    proven: bool = Field(
        description="Whether somebody proved control of it for this "
        "organization. False only for a binding derived before proof existed."
    )
    backing_checked_at: Optional[datetime.datetime] = Field(
        default=None,
        description="When it was last checked that one of the organization's "
        "installation managers is still an admin of it on GitHub.",
    )
    is_this_organization: bool


class GithubInstallationHoldersSchema(BaseModel):
    """Every Lemma organization a GitHub App installation serves."""

    items: List[GithubInstallationHolderSchema] = Field(default_factory=list)


class InstallationBindSchema(BaseModel):
    """Which of several installations this account speaks for."""

    installation_id: str = Field(
        ..., description="One of the ids offered by the installations endpoint."
    )


class AccountListResponseSchema(BaseModel):
    """Schema for account list response."""

    items: List[AccountResponseSchema]
    limit: int
    next_page_token: Optional[str] = None


class AccountCreateSchema(BaseModel):
    """Schema for directly connecting a credential-managed native account."""

    auth_config_id: UUID | None = Field(None, description="Auth config ID to connect")
    auth_config_name: str | None = Field(
        None, description="Auth config name to connect"
    )
    credentials: Dict[str, Any] = Field(default_factory=dict)
    provider_account_id: Optional[str] = None
    email: Optional[str] = None
    preferences: Optional[Dict[str, Any]] = None
    allowed_scopes: Optional[List[str]] = None
    pod_id: UUID | None = Field(
        default=None,
        description=(
            "The Lemma (pod) this account is connected for. You must be a "
            "member. The pod's per-member connector for the installation is "
            "reused or declared, and the account becomes your default there; "
            "either step failing never fails the connect."
        ),
    )


class AccountCredentialsUpdateSchema(BaseModel):
    """A replacement credential for an account that already exists."""

    credentials: Dict[str, Any] = Field(
        ..., description="The new credential, validated against the kind's schema"
    )


class AuthConfigCreateSchema(BaseModel):
    connector_id: str
    kind: Optional[str] = Field(
        default=None,
        description=(
            "Which of the connector's kinds to install. Optional when the "
            "connector offers only one."
        ),
    )
    config_source: str = "SYSTEM_DEFAULT"
    config: Optional[Dict[str, Any]] = None
    name: Optional[str] = None

    @field_validator("config_source")
    @classmethod
    def _a_known_source(cls, value: str) -> str:
        # A string on the wire, as clients have always sent it; anything but a
        # known source is the request's mistake (422), not the service's (500).
        AuthConfigSource(value)
        return value


class AuthConfigResponseSchema(BaseSchema):
    id: UUID
    organization_id: UUID
    connector_id: str
    kind: str
    config_source: str
    status: str
    name: str
    is_default: bool = False
    auth_scheme: Optional[str] = Field(
        default=None,
        description=(
            "How this install authenticates, which is not always what the "
            "connector's catalog entry says. `mcp` is one catalog entry "
            "standing for every server a tenant may point at: the entry says "
            "API_KEY, but an install whose server described its own "
            "authorization when it was created signs in through a browser and "
            "answers OAUTH2 here. Branch on this rather than on the "
            "connector's kind when deciding how to connect an install."
        ),
    )
    config: Optional[Dict[str, Any]] = None
    metadata: Optional[Dict[str, Any]] = None
    created_at: datetime.datetime
    updated_at: datetime.datetime


class AuthConfigUpdateSchema(StrictPatch):
    fixed_fields = frozenset(
        {"connector_id", "kind", "config_source", "organization_id"}
    )
    fixed_remedy = "add a new installation instead"

    name: Optional[str] = Field(
        default=None,
        description=(
            "New name for this install. Accounts follow the rename, since they "
            "reference the install by id."
        ),
    )
    config: Optional[Dict[str, Any]] = Field(
        default=None,
        description=(
            "Replacement configuration. Re-validated against the connector's "
            "schema, and re-checked against the network-target guard."
        ),
    )
    status: Optional[str] = Field(default=None, description="ACTIVE or DISABLED.")
    is_default: Optional[bool] = Field(
        default=None,
        description=(
            "Make this the install that a bare connector_id resolves to. "
            "Demotes whichever install currently holds that role."
        ),
    )


class OperationDiscoveryStatus(str, Enum):
    """Whether a discovery attempt worked, was never made, or was refused."""

    OK = "ok"
    NOT_APPLICABLE = "not_applicable"
    FAILED = "failed"


class OperationDiscoverySchema(BaseModel):
    """What re-reading an install's operation list actually did.

    `operation_count` alone cannot say: a connector with no operations to
    advertise, a kind whose operations are static, and a server that refused
    the listing all report zero. They need different things from the reader --
    nothing, nothing, and a retry once the server is reachable -- so the status
    is the field to branch on and the count is detail.
    """

    status: OperationDiscoveryStatus
    operation_count: int = Field(
        default=0,
        description="Operations stored for the install. Zero unless status is ok.",
    )
    reason: Optional[str] = Field(
        default=None,
        description=(
            "Machine-readable cause when status is not ok: the connector error "
            "code for a refused discovery, or why none was attempted."
        ),
    )


class AuthConfigUpdateResponseSchema(BaseModel):
    auth_config: AuthConfigResponseSchema
    operations_discovered: int = Field(
        default=0,
        description=(
            "Operations re-discovered because the change altered where they "
            "come from. Zero for a connector whose operations are static, and "
            "also zero when discovery was refused -- read "
            "`operations_discovery.status` to tell those apart."
        ),
    )
    operations_discovery: OperationDiscoverySchema = Field(
        description="Whether the re-discovery this change triggered succeeded."
    )
    accounts_marked_for_reauth: int = Field(
        default=0,
        description=(
            "Connected accounts flagged for reconnect because the change "
            "invalidated their stored credentials. They are never deleted: the "
            "account keeps its id and grants, and reconnecting updates it in "
            "place, so anything referencing it keeps working."
        ),
    )


class AuthConfigOperationsRefreshResponseSchema(OperationDiscoverySchema):
    """The result of the refresh endpoint, which is the recovery path.

    It reports the outcome rather than only a count because it exists for the
    case where discovery already failed once: answering `{"operation_count": 0}`
    to a server that refused the listing again told the operator their retry
    had worked.
    """

    auth_config_name: str


class AuthConfigListResponseSchema(BaseModel):
    items: List[AuthConfigResponseSchema]
    limit: int
    next_page_token: Optional[str] = None


# Trigger Schemas
class AppTriggerResponseSchema(BaseSchema):
    """Schema for trigger response."""

    id: str  # String ID (slug)
    connector_id: Optional[str]
    kind: ConnectorKind
    # name: str # Name is likely id or part of it
    description: Optional[str]
    config_schema: Optional[Dict[str, Any]]
    payload_schema: Optional[Dict[str, Any]]
    payload_example: Optional[Dict[str, Any]]
    created_at: datetime.datetime
    updated_at: datetime.datetime


class AppTriggerSummaryResponseSchema(BaseSchema):
    """Lean trigger shape for list responses.

    Omits the heavy `config_schema` / `payload_schema` / `payload_example` JSON
    blobs — fetch those from `connector.trigger.get`.
    """

    id: str
    connector_id: Optional[str]
    kind: ConnectorKind
    description: Optional[str]
    created_at: datetime.datetime
    updated_at: datetime.datetime


class AppTriggerListResponseSchema(BaseModel):
    """Schema for trigger list response."""

    items: List[AppTriggerSummaryResponseSchema]
    limit: int
    next_page_token: Optional[str] = None


# Message Response Schema
class MessageResponseSchema(BaseModel):
    """Schema for message response."""

    message: str
    success: bool = True


class CredentialTypes(Enum):
    """Credential types."""

    OAUTH2 = "oauth2"
    API_KEY = "api_key"


class OauthCredentialsResponseSchema(BaseModel):
    """Schema for OAuth credentials response."""

    # Optional: Composio-managed connections are addressed by connection_id and
    # may not surface a raw access token.
    access_token: Optional[str] = None
    expires_at: Optional[datetime.datetime] = None
    connection_id: Optional[str] = None


class ApiKeyCredentialsResponseSchema(BaseModel):
    """Schema for API key credentials response."""

    api_key: str
    api_secret: Optional[str] = None


class AccountCredentialsResponseSchema(BaseModel):
    """Schema for account credentials response."""

    type: CredentialTypes = CredentialTypes.OAUTH2
    data: Union[OauthCredentialsResponseSchema, ApiKeyCredentialsResponseSchema]
    user_data: Optional[dict] = None


# Connector Status schemas
class InstalledAppSummary(BaseModel):
    name: str
    connector_id: str
    title: Optional[str] = None
    status: str
    kind: str


class ConnectedAccountSummary(BaseModel):
    id: str
    connector_id: str
    title: Optional[str] = None
    email: Optional[str] = None
    status: str


class ConnectorStatusResponse(BaseModel):
    installed: List[InstalledAppSummary]
    accounts: List[ConnectedAccountSummary]


# Connector Skill schema
class ConnectorSkillResponse(BaseModel):
    connector_id: str
    title: Optional[str] = None
    markdown: str
    kind: Optional[str] = None
