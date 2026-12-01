"""The plan an operation call runs, carrying no session-bound state."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.modules.connectors.domain.app_installation import AppInstallation
from app.modules.connectors.domain.operation_access import OperationAccess


@dataclass(frozen=True, slots=True)
class ResolvedConnectorExecution:
    """Session-free output of the connector-operation resolve phase, handed to
    the external execute phase so the operation runs with no pooled DB connection
    held. Carries only plain values -- never ORM/session-bound objects."""

    connector_id: str
    operation_execution_name: str
    provider: str | None
    third_party_credentials: dict[str, Any]
    payload: dict[str, Any]
    # The install's kind selects the executor; `provider` above is the legacy
    # view kept only while the old gateways still exist behind the composio and
    # package plugins.
    kind: str | None = None
    # Non-secret per-install connection config (SQL host, MCP/OpenAPI server
    # URL). Secrets stay in third_party_credentials.
    connection_config: dict[str, Any] | None = None
    # Polymorphic descriptor the kind's executor reads. None for package
    # operations, which the vendored client describes itself.
    execution: dict[str, Any] | None = None
    operation_name: str | None = None
    input_schema: dict[str, Any] | None = None
    #: The operation's stored output schema. An MCP call seeds the session with
    #: it so the SDK's result validation does not list every tool per call.
    output_schema: dict[str, Any] | None = None
    # Plain identifiers (never session-bound) so the execute phase can flag the
    # account for re-auth on an unauthorized failure without re-resolving it.
    account_id: UUID | None = None
    #: The account was marked ``REAUTH_REQUIRED`` when resolved and resolution
    #: let it be tried anyway; the provider accepting the credential clears it.
    account_reauth_pending: bool = False
    #: `accounts.external_ref` for the resolved account -- the upstream tenant
    #: it speaks for. Read in the resolve phase because it lives on the row;
    #: used in the execute phase, which holds no connection to read it with.
    account_external_ref: str | None = None
    #: Who the caller asked to present as; "user" unless it said otherwise.
    act_as: str = "user"
    account_user_id: UUID | None = None
    organization_id: UUID | None = None
    #: Who asked for this operation. Distinct from ``account_user_id``, which is
    #: whoever owns the connected account -- a pod member can run an operation
    #: through an account somebody else connected, and analytics wants the person
    #: who acted, not the person who set it up.
    acting_user_id: UUID | None = None
    #: Where a file *result* should land in the pod. Lemma's argument, not the
    #: provider's, so it is split out of ``payload`` before dispatch.
    requested_output_path: str | None = None
    #: The pod connector the call went through, when it went through one.
    pod_connector: str | None = None
    #: An APP connector's candidate installations; ``None`` for every other
    #: plan. The execute phase picks one from the payload's repository owner
    #: and sets ``account_external_ref`` to it before anything is sent.
    app_installations: tuple[AppInstallation, ...] | None = None
    #: The operation's stored ``access`` label (``domain/operation_access``),
    #: read in the resolve phase to decide whether ``connector.read`` suffices.
    operation_access: OperationAccess = "unknown"

    @property
    def acts_as_app_connector(self) -> bool:
        return self.app_installations is not None
