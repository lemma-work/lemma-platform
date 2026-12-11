"""Everything between "we picked a channel" and "the platform has it".

The seam is a real one rather than a filing convenience: this half talks to
surfaces and conversations, while what a push *is* -- the line, its delivery
row and what became of it -- is the channels module's, which never needs to
know how a message physically leaves.

The collaborator is held as :class:`SurfaceNotificationEgressPort`, not as an
untyped kwarg. That is not decoration. Both of the ``AttributeError`` crashes
this module was extracted to fix were calls to ingress methods that had never
been written, and neither mypy nor any test could see them because the
attribute was untyped and every test ran in a pod with no surface, where
delivery returns before reaching this code at all.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.core.authorization.delegation import is_pod_default_agent
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.log.log import get_logger
from app.modules.agent.contracts import channels as agent_conversations
from app.modules.agent.contracts import email_threads
from app.modules.agent_surfaces.domain.adapter_port import IDEMPOTENCY_KEY
from app.modules.agent_surfaces.domain.conversation_surface import (
    ConversationSurface,
)
from app.modules.agent_surfaces.infrastructure.repositories.conversation_surface_repository import (
    ConversationSurfaces,
)
from app.modules.agent_surfaces.domain.ports import (
    ColdEmailThread,
    SurfaceNotificationEgressPort,
)
from app.modules.agent_surfaces.services.cold_email_thread import (
    conversation_thread_seed_id,
    next_in_thread,
)
from app.modules.agent_surfaces.services.email_conversations import members_own
from app.modules.agent_surfaces.services.group_names import sender_name_for
from app.modules.agent_surfaces.domain.external_accounts import account_of
from app.modules.agent_surfaces.services.channel_places import (
    ChannelSeats,
    find_or_open,
)
from app.modules.agent_surfaces.services.notification_delivery import (
    DeliveryChannel,
    Outbound,
    PlatformSent,
)
from app.modules.channels.contracts import (
    MembersHome,
    Place,
    Source,
    SourceKind,
)

logger = get_logger(__name__)


class NotificationEgress:
    """Resolves the conversation a line meant for a member lands in, and sends it."""

    def __init__(
        self,
        *,
        egress: SurfaceNotificationEgressPort,
        uow: SqlAlchemyUnitOfWork,
        seats: ChannelSeats,
    ) -> None:
        self.egress = egress
        self.uow = uow
        self.seats = seats

    async def send(
        self,
        channel: DeliveryChannel,
        *,
        conversation_id: UUID,
        outbound: Outbound,
        message: str,
        agent_name: str | None = None,
    ) -> PlatformSent | None:
        """Hand the message to the platform; what it took, or None.

        The fork is not chat-vs-email, it is *do we have a thread*. Every normal
        egress path replies to a stored inbound event; a cold open has none, so
        it addresses the mailbox directly. That is only possible on platforms
        whose ``can_cold_open`` says so, which is why a chat channel never
        reaches the second branch — it would have had no candidate without a
        place in the first place.

        The agent's name travels in the metadata because email puts it in the
        ``From`` display name, where an inbox list will actually show it, and a
        chat platform takes it as the bot's username and avatar. The person the
        run acts for does not: ``attribute()`` puts them in the body, which is
        the only place a full name can be read whole.
        """
        metadata: dict[str, Any] = {}
        # Set only when known. ``SurfaceDelivery.egress_metadata`` fills
        # ``agent_display_name`` from the surface with ``setdefault``, and an
        # explicit None here is a present key — it would win, and every chat
        # bot would lose the name and icon it replies under.
        if agent_name:
            metadata["agent_display_name"] = agent_name
        if outbound.key:
            # Every try of one push is one message where the platform dedupes.
            metadata[IDEMPOTENCY_KEY] = outbound.key
        if channel.source is not None:
            receipt = await self.egress.deliver_message(
                conversation_id=conversation_id,
                message=message,
                metadata=metadata,
                at=channel.source,
            )
            return (
                PlatformSent(external_message_id=receipt.external_message_id)
                if receipt is not None
                else None
            )
        if not channel.email_address:
            return None
        # The name this mail wears in the ``From`` header. Cold-open mail is the
        # one send that never passes through ``egress_metadata``, which fills
        # the same key on the reply path — and it is not the agent's display
        # name, because the pod's own assistant goes out under the pod's name.
        is_pod_default = is_pod_default_agent(
            channel.surface.agent_id, pod_id=channel.surface.pod_id
        )
        # A caller may name the run's agent or not; the surface chosen is a
        # named agent's either way, and mail from it wears that agent's name
        # rather than the deployment's.
        if not is_pod_default and agent_name is None:
            agent_name = await self.egress.agent_name_for_surface(channel.surface)
        metadata["email_sender_name"] = await sender_name_for(
            self.uow,
            is_pod_default=is_pod_default,
            agent_name=agent_name,
            pod_id=channel.surface.pod_id,
        )
        thread = await self._email_thread(
            channel, conversation_id=conversation_id, outbound=outbound
        )
        if thread is not None:
            # The conversation has written to them by email before, or they to
            # it: this goes in that thread, answering the last of it -- to them
            # alone, never to whoever their last email copied.
            receipt = await self.egress.deliver_message(
                conversation_id=conversation_id,
                message=message,
                metadata=metadata,
                at=thread,
                sender_only=True,
            )
            return (
                PlatformSent(external_message_id=receipt.external_message_id)
                if receipt is not None
                else None
            )
        return await self._send_cold_email(
            channel,
            conversation_id=conversation_id,
            outbound=outbound,
            message=message,
            metadata=metadata,
        )

    async def _email_thread(
        self,
        channel: DeliveryChannel,
        *,
        conversation_id: UUID,
        outbound: Outbound,
    ) -> Source | None:
        """Their email place, aimed at this conversation's thread with them --
        or None when the conversation has never emailed them, nor they it.

        The thread is the conversation's own, never the place's last word: one
        person's place on the inbox carries every conversation's email with
        them. What answers it is the last email they sent in it, else the one
        the conversation last sent them (its ``Message-ID``, as the provider
        kept it).
        """
        # Found, never made: a place made before anything is sent there would
        # take a reply into a conversation nothing reached.
        address = (channel.email_address or "").strip().lower()
        places = await self.seats.person_places(
            platform=channel.platform.value,
            external_user_id=address,
            surface_ids=[channel.surface.id],
            pod_id=outbound.pod_id,
            limit=1,
        )
        if not places:
            return None
        place = places[0]
        heard = await self.seats.heard_in(conversation_id, source_id=place.id)
        if heard:
            return place.model_copy(update={"delivery_ref": dict(heard)})
        sent_id = await self.seats.last_sent_by_conversation(
            conversation_id=conversation_id,
            platform=channel.platform.value,
            recipient_user_id=outbound.recipient_user_id,
            source_id=place.id,
        )
        if sent_id is None:
            return None
        previous = await self.egress.sent_email(
            surface=channel.surface, external_message_id=sent_id
        )
        if previous is None:
            logger.info(
                "agent_surfaces.notification_egress.thread_unnamed.observed",
                conversation_id=str(conversation_id),
                platform=channel.platform.value,
            )
        return place.model_copy(
            update={
                "delivery_ref": next_in_thread(
                    surface=channel.surface,
                    conversation_id=conversation_id,
                    recipient_email=channel.email_address or "",
                    previous=previous,
                    subject=outbound.title,
                )
            }
        )

    async def _send_cold_email(
        self,
        channel: DeliveryChannel,
        *,
        conversation_id: UUID,
        outbound: Outbound,
        message: str,
        metadata: dict[str, Any],
    ) -> PlatformSent | None:
        """First contact by email, then remember the thread it opened.

        The recipient's place on the inbox was made before, keyed by their
        address (``conversation_for``); how to write to it is learnt *after*
        the send, because some providers only reveal the thread id once the
        mail is away.
        """
        assert channel.email_address is not None  # guarded by the caller
        thread = await self.egress.open_cold_email_thread(
            surface=channel.surface,
            recipient_email=channel.email_address,
            subject=outbound.title,
            message=message,
            # The conversation's: a reply to it, or to any email it sends them
            # after, continues it (``email_conversations``).
            thread_seed_id=conversation_thread_seed_id(
                conversation_id=conversation_id, surface=channel.surface
            ),
            metadata=metadata,
        )
        if thread is None:
            # Not a failure to retry elsewhere: this platform replies through an
            # endpoint keyed by a message id it does not have.
            logger.info(
                "agent_surfaces.notification_egress.cold_open_unsupported.observed",
                notification_id=str(outbound.id),
                platform=channel.surface.surface_type.value,
            )
            return None
        await self._remember_thread(
            thread,
            channel=channel,
            conversation_id=conversation_id,
            outbound=outbound,
            message=message,
        )
        return PlatformSent(external_message_id=thread.external_message_id)

    async def _remember_thread(
        self,
        thread: ColdEmailThread,
        *,
        channel: DeliveryChannel,
        conversation_id: UUID,
        outbound: Outbound,
        message: str,
    ) -> None:
        """Give a new email place something to answer with: the thread this
        mail opened. Only a place with nothing yet -- the place carries every
        conversation's email with this person, and which thread a later email
        goes in is its conversation's to say (``_email_thread``), never
        whichever mail went last. Their reply is matched by its thread
        (``email_conversations``), not by this.
        """
        source = await self._email_place(channel, outbound=outbound)
        if not source.delivery_ref:
            await self.seats.addressed_at(source.id, thread.last_event)

    async def _email_place(
        self, channel: DeliveryChannel, *, outbound: Outbound
    ) -> Source:
        """The recipient's place on this inbox, made if new.

        Keyed as their reply will arrive -- by their address, one place per
        correspondent on the inbox, the thread kept on each line -- so it is
        known before any mail is sent, and the conversation the mail is
        written into is the one their reply continues. How to write to it
        waits for the send (``_remember_thread``): some providers name the
        thread only once the mail is away.
        """
        surface = channel.surface
        address = (channel.email_address or "").strip().lower() or None
        return await self.seats.source_for(
            pod_id=outbound.pod_id,
            place=Place(
                surface_id=surface.id,
                platform=surface.surface_type.value,
                account=account_of(surface),
                kind=SourceKind.PERSON,
                external_channel_id=None,
                external_user_id=address,
            ),
            home=MembersHome(user_id=outbound.recipient_user_id),
        )

    async def conversation_for(
        self, channel: DeliveryChannel, *, outbound: Outbound
    ) -> UUID | None:
        """The recipient's conversation this notification lands in.

        Their conversation with the sending agent at the place the message
        goes to -- their chat on the platform, or for an email their place on
        the inbox -- opened if they have none. It is the conversation their
        reply arrives in: a reply, a tap on its buttons or a typed answer
        reaches the agent beside the question it answers, and nothing said at
        their other places.

        Always a conversation the *recipient* owns, never the asker's, so their
        reply runs under their own permissions.
        """
        pod_id = outbound.pod_id
        recipient = outbound.recipient_user_id
        place = channel.source
        if place is None:
            if not channel.email_address:
                # No chat and no address: nowhere their reply could arrive.
                return None
            return await self._email_conversation(channel, outbound=outbound)
        channel_id = place.channel_id

        async def theirs(found: UUID) -> UUID:
            return found

        async def opening() -> UUID | None:
            return await self.open_conversation(
                channel,
                outbound=outbound,
                channel_id=channel_id,
                platform=place.platform,
            )

        return await find_or_open(
            self.seats,
            channel_id=channel_id,
            platform=place.platform,
            pod_id=pod_id,
            agent_id=channel.surface.agent_id,
            user_id=recipient,
            contact_id=None,
            found=theirs,
            opening=opening,
        )

    async def _email_conversation(
        self, channel: DeliveryChannel, *, outbound: Outbound
    ) -> UUID | None:
        """The conversation an email to a member belongs to.

        The one that wrote the line, when it is theirs: their reply continues
        it, with everything it knew. Otherwise -- a notice, a contact's line,
        another member's run -- a conversation of its own for this line, opened
        once: a retried push finds the one it opened (``email_conversations``).
        """
        own = await members_own(
            self.uow,
            outbound.conversation_id,
            user_id=outbound.recipient_user_id,
            pod_id=outbound.pod_id,
        )
        if own is not None:
            return own.id
        opened = await email_threads.conversation_opened_for_line(
            self.uow,
            pod_id=outbound.pod_id,
            user_id=outbound.recipient_user_id,
            line_id=outbound.id,
        )
        if opened is not None:
            return opened
        place = await self._email_place(channel, outbound=outbound)

        async def opening() -> UUID | None:
            return await self.open_conversation(
                channel,
                outbound=outbound,
                channel_id=place.channel_id,
                platform=place.platform,
            )

        opened = await email_threads.opened_or_held(
            self.uow,
            opening,
            channel_id=place.channel_id,
            pod_id=outbound.pod_id,
            agent_id=channel.surface.agent_id,
            user_id=outbound.recipient_user_id,
        )
        return (
            opened.conversation_id if isinstance(opened, email_threads.Held) else opened
        )

    async def persist_outbound(
        self,
        *,
        conversation_id: UUID,
        outbound: Outbound,
        message: str,
    ) -> None:
        """Write the outbound into the recipient's thread before it is sent.

        ``MessageKind.NOTIFICATION`` already exists and is already replayed into
        model history, so this costs a write rather than a migration — and it is
        what makes the recipient's agent able to answer "yes" six hours later
        against a question it can actually see.

        Not into the conversation that wrote it: the line is its own words,
        already in its history.
        """
        if conversation_id == outbound.conversation_id:
            return
        await agent_conversations.append_notification_message(
            self.uow,
            conversation_id=conversation_id,
            message=message,
            notification_id=outbound.id,
        )

    async def open_conversation(
        self,
        channel: DeliveryChannel,
        *,
        outbound: Outbound,
        channel_id: UUID,
        platform: str,
    ) -> UUID | None:
        """Open the recipient's conversation on this platform of the channel
        to carry a notification, and record where it was delivered."""
        surface = channel.surface
        conversation = await agent_conversations.open_surface_conversation(
            self.uow,
            pod_id=outbound.pod_id,
            agent_name=await self.egress.agent_name_for_surface(surface),
            user_id=outbound.recipient_user_id,
            channel_id=channel_id,
            platform=platform,
            title=outbound.title,
            metadata={"channel_message_id": str(outbound.id)},
            require_execute_grant=False,
            for_notification=True,
            started_on=surface.surface_type.value,
        )
        await ConversationSurfaces(self.uow).record_place(
            conversation.id,
            ConversationSurface(
                surface_id=surface.id,
                surface_platform=surface.surface_type.value,
                external_user_id=channel.external_user_id,
                conversation_kind="EMAIL" if surface.surface_type.is_email else "DM",
            ),
        )
        return conversation.id


__all__ = ["NotificationEgress"]
