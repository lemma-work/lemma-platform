"""An email a surface sent, as its provider keeps it.

A conversation's next email to a member names the one before it -- a mail
client threads a message only on a reference to a ``Message-ID`` it holds --
and the send itself returns only the provider's own id for it. This asks the
provider for the rest. Part of :class:`SurfaceEgress`
(``SurfaceNotificationEgressPort.sent_email``), split out to keep that class
to what an agent run says.
"""

from __future__ import annotations

from app.core.infrastructure.db.transaction_locks import connection_released
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.agent_surfaces.domain.entities import AgentSurfaceEntity
from app.modules.agent_surfaces.domain.models import SentEmail
from app.modules.agent_surfaces.services.egress_delivery import SurfaceDelivery


class SentEmails:
    """Looks up an email a surface sent. Mixed into :class:`SurfaceEgress`."""

    uow: SqlAlchemyUnitOfWork
    delivery: SurfaceDelivery

    async def sent_email(
        self, *, surface: AgentSurfaceEntity, external_message_id: str
    ) -> SentEmail | None:
        """An email this surface sent, by the id its send returned: the
        ``Message-ID`` the next email in its thread names. None where the
        platform sends no mail or its provider will not say."""
        adapter = self.delivery.adapter_registry.get(surface.surface_type)
        if adapter is None or not external_message_id:
            return None
        credentials = await self.delivery.egress_credentials(surface)
        # The provider's round trip asks nothing of the database.
        async with connection_released(self.uow.session):
            return await adapter.sent_email(
                credentials=credentials, external_message_id=external_message_id
            )


__all__ = ["SentEmails"]
