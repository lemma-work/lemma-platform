"""Who is opening a pod app as a Telegram Mini App.

A pod's Telegram bot can offer one of the pod's apps from its menu button
(``services/telegram_mini_app_service``). Telegram opens it in its own browser,
which holds no Lemma session -- and signing in from inside it mostly dead-ends:
Google refuses embedded browsers, and an emailed link opens in another one. But
Telegram tells the page who opened it, in ``initData``, signed with its own key
(``domain/telegram_init_data``). The account it names is the person's only if
they proved it from a Lemma session (``services/telegram_identity_link``), the
same proof every one of the pod's bots already knows them by.

Only a bot that offers this very app counts: ``initData`` from another bot,
even one in the same pod, opened something else.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from app.core.config import reveal_secret
from app.core.domain.errors import DomainError
from app.core.domain.uow import IUnitOfWork
from app.core.log.log import get_logger
from app.modules.agent_surfaces.config import surface_settings
from app.modules.agent_surfaces.domain.credentials import TelegramCredentials
from app.modules.agent_surfaces.domain.entities import (
    AgentSurfaceEntity,
    SurfacePlatform,
)
from app.modules.agent_surfaces.domain.telegram_init_data import (
    MAX_INIT_DATA_LENGTH,
    bot_id_of_token,
    verify_init_data,
)
from app.modules.agent_surfaces.infrastructure.repositories.surface_repository import (  # noqa: E501
    SurfaceRepository,
)
from app.modules.agent_surfaces.infrastructure.repositories.verified_surface_identity_repository import (  # noqa: E501
    VerifiedSurfaceIdentityRepository,
)
from app.modules.agent_surfaces.services.credential_resolver import (
    SurfaceCredentialResolver,
)
from app.modules.agent_surfaces.services.onboarding_transport import binding_key_of

logger = get_logger(__name__)

#: Surfaces read per page while looking for the bots that offer an app.
_SURFACE_PAGE = 100


class MiniAppViewerOutcome(StrEnum):
    #: Telegram vouches for the launch and the account is a Lemma member's.
    KNOWN = "KNOWN"
    #: Telegram vouches for the launch; nobody proved the account is theirs.
    UNLINKED = "UNLINKED"
    #: Not a launch of this app that Telegram signed.
    INVALID = "INVALID"


@dataclass(frozen=True, slots=True)
class MiniAppViewer:
    outcome: MiniAppViewerOutcome
    user_id: UUID | None = None
    bot_id: str | None = None


_INVALID = MiniAppViewer(MiniAppViewerOutcome.INVALID)


async def _live_bots_offering(
    uow: IUnitOfWork, *, pod_id: UUID, app_name: str
) -> list[AgentSurfaceEntity]:
    """Every Telegram surface of the pod that answers chats and offers ``app_name``.

    Live as the inbound path means it: a bot in error or awaiting set-up opens
    nothing, here as in its chats.
    """
    repository = SurfaceRepository(uow)
    offering: list[AgentSurfaceEntity] = []
    cursor: UUID | None = None
    while True:
        page, cursor = await repository.list_by_pod(
            pod_id,
            platform=SurfacePlatform.TELEGRAM.value,
            cursor=cursor,
            limit=_SURFACE_PAGE,
        )
        offering.extend(
            surface
            for surface in page
            if surface.is_active
            and surface.status.accepts_inbound_events()
            and surface.config.telegram.app_name == app_name
        )
        if cursor is None:
            return offering


async def _bot_ids_offering(
    uow: IUnitOfWork, *, pod_id: UUID, app_name: str
) -> list[str]:
    """The ids of the pod's live Telegram bots whose menu button opens ``app_name``."""
    resolver = SurfaceCredentialResolver(uow=uow)
    bot_ids: list[str] = []
    for surface in await _live_bots_offering(uow, pod_id=pod_id, app_name=app_name):
        try:
            credentials = TelegramCredentials.of(await resolver.for_surface(surface))
        except DomainError:
            # A bot whose credentials are withdrawn or need reauth answers
            # nobody, here as in its chats.
            logger.warning(
                "agent_surfaces.telegram.mini_app_credentials_unavailable.degraded",
                surface_id=str(surface.id),
                exc_info=True,
            )
            continue
        bot_id = bot_id_of_token(reveal_secret(credentials.bot_token))
        if bot_id is not None:
            bot_ids.append(bot_id)
    return bot_ids


async def telegram_mini_app_viewer(
    uow: IUnitOfWork, *, pod_id: UUID, app_name: str, init_data: str
) -> MiniAppViewer:
    """The Lemma member who opened ``app_name`` from one of the pod's bots.

    Says nothing of whether they may open the app: the caller asks that, as
    for anyone else.
    """
    public_key = bytes.fromhex(surface_settings.telegram_init_data_public_key)
    for bot_id in await _bot_ids_offering(uow, pod_id=pod_id, app_name=app_name):
        launch = verify_init_data(init_data, bot_id=bot_id, public_key=public_key)
        if launch is None:
            continue
        identity = await VerifiedSurfaceIdentityRepository(uow).by_binding_key(
            binding_key_of(
                SurfacePlatform.TELEGRAM.value,
                None,
                installation_id=None,
                actor=launch.telegram_user_id,
            ),
            include_revoked=False,
        )
        if identity is None or identity.user_id is None:
            return MiniAppViewer(MiniAppViewerOutcome.UNLINKED, bot_id=bot_id)
        return MiniAppViewer(
            MiniAppViewerOutcome.KNOWN, user_id=identity.user_id, bot_id=bot_id
        )
    return _INVALID


__all__ = [
    "MAX_INIT_DATA_LENGTH",
    "MiniAppViewer",
    "MiniAppViewerOutcome",
    "telegram_mini_app_viewer",
]
