from functools import lru_cache
from typing import TYPE_CHECKING, Annotated
from uuid import UUID

from fastapi import Depends

from app.core.domain.errors import DomainError
from app.core.log.log import get_logger
from app.core.api.dependencies import UoWDep, get_uow_factory
from app.core.authorization.context import Context
from app.core.config import settings
from app.core.crypto import get_secret_cipher
from app.core.infrastructure.cache.resilient_cache import ResilientJsonCache
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.infrastructure.db.uow_factory import UnitOfWorkFactory
from app.modules.connectors.application.connector_operation_use_cases import (
    ConnectorOperationUseCases,
)
from app.modules.connectors.domain.connector import AuthProvider
from app.modules.connectors.infrastructure.adapters.auth_provider_registry import (
    AuthProviderRegistry,
)
from app.modules.connectors.infrastructure.adapters.env_system_oauth_config import (
    EnvSystemOAuthConfigAdapter,
)
from app.modules.connectors.domain.ports import PodFileGatewayPort
from app.modules.connectors.infrastructure.adapters.organization_access import (
    SqlAlchemyOrganizationAccessAdapter,
)
from app.modules.connectors.infrastructure.adapters.bounded_composio_gateway import (
    BoundedComposioGateway,
)
from app.modules.connectors.infrastructure.adapters.oauth_redirect_uri_builder import (
    OAuthRedirectUriBuilder,
)
from app.modules.connectors.infrastructure.repositories.account_repository import (
    AccountRepository,
)
from app.modules.connectors.infrastructure.repositories.connector_repository import (
    ConnectorRepository,
)
from app.modules.connectors.infrastructure.repositories.auth_config_repository import (
    AuthConfigRepository,
)
from app.modules.connectors.infrastructure.repositories.connector_operation_repository import (
    ConnectorOperationRepository,
)
from app.modules.connectors.infrastructure.repositories.connector_trigger_repository import (
    ConnectorTriggerRepository,
)
from app.modules.connectors.infrastructure.repositories.connect_request_repository import (
    ConnectRequestRepository,
)
from app.modules.connectors.services import pod_connector_composition
from app.modules.connectors.services.pod_connector_resolution import (
    PodConnectorResolver,
)
from app.modules.connectors.services.pod_connector_service import (
    PodConnectorService,
)
from app.modules.connectors.services.connector_operation_service import (
    ConnectorOperationService,
)
from app.modules.connectors.services.auth.composio_auth_provider import (
    ComposioAuthProvider,
)
from app.modules.connectors.services.auth.lemma_auth_provider import LemmaAuthProvider
from app.modules.connectors.services.connector_service import ConnectorService
from app.modules.connectors.services.trigger_service import ConnectorTriggerService

if TYPE_CHECKING:
    from app.modules.connectors.services.pod_connections import (
        PodConnectionsReader,
    )
    from app.modules.connectors.services.pod_connector_coverage import (
        PodConnectorCoverageService,
    )
    from app.modules.connectors.api.schemas.connector_operation_schemas import (
        OperationExecutionResponse,
    )
    from app.modules.connectors.services.installation_reach import (
        InstallationReach,
    )
    from app.modules.connectors.services.files.operation_files import (
        FoundFile,
        OperationFiles,
    )

logger = get_logger(__name__)


def _connector_repository(uow: UoWDep) -> ConnectorRepository:
    return ConnectorRepository(uow=uow)


def _account_repository(uow: UoWDep) -> AccountRepository:
    return AccountRepository(
        uow=uow,
        encryption=get_secret_cipher(),
    )


def _auth_config_repository(uow: UoWDep) -> AuthConfigRepository:
    return AuthConfigRepository(
        uow=uow,
        encryption=get_secret_cipher(),
    )


def _connect_request_repository(uow: UoWDep) -> ConnectRequestRepository:
    return ConnectRequestRepository(uow=uow)


def _trigger_repository(uow: UoWDep) -> ConnectorTriggerRepository:
    return ConnectorTriggerRepository(uow=uow)


def _operation_repository(uow: UoWDep) -> ConnectorOperationRepository:
    return ConnectorOperationRepository(uow=uow)


#: How long a Connections page waits on GitHub for one account before it
#: says GitHub did not answer: rows it already has must not hang on a
#: provider, and checking again asks without a limit.
GITHUB_PAGE_BUDGET_SECONDS = 4.0

#: A Composio auth config outlives any one connect; a week bounds how long an
#: id made under a since-rotated API key is tried before being made again.
_COMPOSIO_AUTH_CONFIG_TTL_SECONDS = 7 * 24 * 3600


@lru_cache(maxsize=1)
def _composio_auth_config_ids() -> ResilientJsonCache:
    """Composio auth config ids, shared by every replica through Redis."""
    return ResilientJsonCache(
        name="composio_auth_config_ids",
        key_prefix="connectors:composio-auth-config",
        redis_url=settings.redis_url,
        ttl_seconds=_COMPOSIO_AUTH_CONFIG_TTL_SECONDS,
    )


def _auth_provider_registry(uow: UoWDep) -> AuthProviderRegistry:
    connector_repository = _connector_repository(uow)
    return AuthProviderRegistry(
        providers={
            AuthProvider.LEMMA.value: LemmaAuthProvider(),
            AuthProvider.COMPOSIO.value: ComposioAuthProvider(
                connector_repository=connector_repository,
                auth_config_ids=_composio_auth_config_ids(),
            ),
        }
    )


def _auth_config_operation_repository(uow: UoWDep):
    from app.modules.connectors.infrastructure.repositories.auth_config_operation_repository import (
        AuthConfigOperationRepository,
    )

    return AuthConfigOperationRepository(uow.session)


def get_connector_service(uow: UoWDep) -> ConnectorService:
    connector_repository = _connector_repository(uow)
    return ConnectorService(
        auth_config_operation_repository=_auth_config_operation_repository(uow),
        uow=uow,
        connector_repository=connector_repository,
        auth_config_repository=_auth_config_repository(uow),
        account_repository=_account_repository(uow),
        connect_request_repository=_connect_request_repository(uow),
        auth_provider_registry=_auth_provider_registry(uow),
        redirect_uri_builder=OAuthRedirectUriBuilder(),
        organization_access=SqlAlchemyOrganizationAccessAdapter(uow),
        system_oauth_config=EnvSystemOAuthConfigAdapter(),
        operation_gateway=BoundedComposioGateway(
            connector_repository=connector_repository
        ),
        operation_repository=_operation_repository(uow),
    )


def get_connector_trigger_service(uow: UoWDep) -> ConnectorTriggerService:
    return ConnectorTriggerService(
        trigger_repository=_trigger_repository(uow),
        connector_repository=_connector_repository(uow),
        connector_service=get_connector_service(uow),
    )


def get_connector_operation_service(uow: UoWDep) -> ConnectorOperationService:
    return build_connector_operation_service(uow)


def build_connector_operation_service(
    uow: UoWDep,
) -> ConnectorOperationService:
    connector_repository = _connector_repository(uow)
    return ConnectorOperationService(
        auth_config_operation_repository=_auth_config_operation_repository(uow),
        connector_repository=connector_repository,
        operation_repository=_operation_repository(uow),
        operation_gateway=BoundedComposioGateway(
            connector_repository=connector_repository
        ),
        pod_connector_resolver=build_pod_connector_resolver(uow),
        connector_service=get_connector_service(uow),
    )


def build_pod_connector_resolver(uow: UoWDep) -> PodConnectorResolver:
    return pod_connector_composition.build_pod_connector_resolver(uow)


def get_pod_connector_service(uow: UoWDep) -> PodConnectorService:
    return pod_connector_composition.build_pod_connector_service(uow)


def build_installation_reach(
    uow: UoWDep,
) -> "InstallationReach":
    """What the agent's connector tools reach beyond the pod's connectors."""
    return pod_connector_composition.build_installation_reach(uow)


ConnectorServiceDep = Annotated[ConnectorService, Depends(get_connector_service)]
ConnectorTriggerServiceDep = Annotated[
    ConnectorTriggerService, Depends(get_connector_trigger_service)
]
ConnectorOperationServiceDep = Annotated[
    ConnectorOperationService, Depends(get_connector_operation_service)
]


def build_pod_file_gateway(uow: object) -> PodFileGatewayPort:
    """Pod file reads and writes for connector operations, on ``uow``.

    Public because the agent's connector tools need the same one: they read an
    attachment and land a download exactly as the REST route does.
    """
    # Imported here, not at module scope, for the import budget: the adapter
    # reaches `datastore/contracts/pod_files.py`, which pulls datastore's
    # service layer into every process that touches a connector route. This
    # runs per operation execution, not per import.
    from app.modules.connectors.infrastructure.adapters.pod_file_gateway import (
        DatastorePodFileGateway,
    )

    return DatastorePodFileGateway(uow)


def build_operation_files(
    uow: object, *, pod_id: UUID | None, ctx: Context
) -> "OperationFiles":
    """File inputs and results for one caller's operation calls, in one pod."""
    from app.modules.connectors.services.files.operation_files import OperationFiles

    return OperationFiles(build_pod_file_gateway(uow), pod_id=pod_id, ctx=ctx)


async def find_file_result(
    response: "OperationExecutionResponse",
) -> "FoundFile | None":
    """The file an operation result carries, fetched. Needs no session."""
    from app.modules.connectors.services.files.operation_files import (
        find_file_result as find,
    )

    return await find(response)


def build_connector_operation_use_cases(
    uow_factory: UnitOfWorkFactory,
) -> ConnectorOperationUseCases:
    # Factory mode: the use-case opens its own short UoWs per phase (via
    # build_connector_operation_service as the per-phase builder) so no pooled
    # connection is held across the external operation call.
    return ConnectorOperationUseCases(
        uow_factory, build_connector_operation_service, build_pod_file_gateway
    )


def get_connector_operation_use_cases(
    uow_factory: UnitOfWorkFactory = Depends(get_uow_factory),
) -> ConnectorOperationUseCases:
    return build_connector_operation_use_cases(uow_factory)


ConnectorOperationUseCasesDep = Annotated[
    ConnectorOperationUseCases, Depends(get_connector_operation_use_cases)
]
PodConnectorServiceDep = Annotated[
    PodConnectorService, Depends(get_pod_connector_service)
]


def get_pod_connector_coverage_service(
    uow: UoWDep,
) -> "PodConnectorCoverageService":
    # Imported here: the adapters reach `channels` and `pod` contracts, which
    # every process importing a connector route would otherwise pay for.
    from app.modules.connectors.infrastructure.adapters.member_coverage import (
        RedisAskLedger,
        connector_title_through_catalog,
        member_context_through_authorizer,
        people_through_contracts,
        tell_through_channels,
    )
    from app.modules.connectors.infrastructure.repositories.pod_connector_repository import (
        PodConnectorRepository,
    )
    from app.modules.connectors.services.pod_connector_coverage import (
        PodConnectorCoverageService,
    )

    return PodConnectorCoverageService(
        uow=uow,
        pod_connectors=PodConnectorRepository(uow),
        people=people_through_contracts,
        member_context=member_context_through_authorizer,
        ledger=RedisAskLedger(uow.session),
        tell=tell_through_channels,
        connector_title=connector_title_through_catalog(
            uow, _auth_config_repository(uow)
        ),
    )


PodConnectorCoverageServiceDep = Annotated[
    "PodConnectorCoverageService", Depends(get_pod_connector_coverage_service)
]


def build_pod_connections_reader(uow: SqlAlchemyUnitOfWork) -> "PodConnectionsReader":
    """The connections read (``GET /pods/{pod_id}/connections``) on ``uow``."""
    from app.modules.connectors.infrastructure.adapters.member_coverage import (
        people_through_contracts,
    )
    from app.modules.connectors.services.pod_connections import PodConnectionsReader
    from app.modules.pod.contracts.people import MAX_POD_PEOPLE

    coverage = get_pod_connector_coverage_service(uow)

    async def names(pod_id: UUID, user_ids: set[UUID]) -> dict[UUID, str | None]:
        people = await people_through_contracts(uow, pod_id, limit=MAX_POD_PEOPLE)
        return {one.user_id: one.name for one in people if one.user_id in user_ids}

    async def github(account, *, owner: bool):
        from app.modules.connectors.services.auth.github_reconciler import (
            GithubInstallationReconciler,
        )

        try:
            return await GithubInstallationReconciler(
                get_connector_service(uow), budget=GITHUB_PAGE_BUDGET_SECONDS
            ).outcome(account, owner=owner)
        except (TimeoutError, DomainError) as exc:
            # The page lists every connector; one GitHub account it could not
            # ask about -- slow, or its token dead and not refreshable -- is a
            # row saying so, not an error in place of all of them.
            logger.warning(
                "connectors.pod_connections.github_unanswered.degraded",
                account_id=str(account.id),
                error=type(exc).__name__,
            )
            return None

    return PodConnectionsReader(
        parts=pod_connector_composition.build_pod_connector_service(uow),
        catalog=_connector_repository(uow),
        coverage=coverage.coverage,
        names=names,
        github=github,
    )
