"""Which channel source a message arrived on, and whose channel it belongs to.

A surface hears a message somewhere; this names the place the way channels
key it, and says which channel a place heard for the first time belongs to:

* **A private chat** is keyed by the person on it, not by the address it came
  to -- a WhatsApp chat that arrives on another pool number, or a Slack direct
  message started afresh, is still the same place. It belongs to the member's
  DIRECT channel, or the contact's CONTACT channel.
* **A group or a shared channel** is keyed by the chat, and is a GROUP channel
  of its own.
* **An email** between the pod and one person is keyed by that person on the
  inbox -- one place per correspondent, the thread kept on each line. With
  other people copied in, the thread is a group of its own. A member's place
  on the inbox carries several conversations, one per email thread
  (``email_conversations``): which thread a message goes in is its
  conversation's to say, never the place's last word.

Every place is in an **account** -- a Slack workspace, a Teams tenant, a bot,
an inbox, a WhatsApp number (``account_of``) -- so a reinstalled bot
keeps its places. A group is private in Lemma when the platform keeps it to
its members (``is_private``).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Collection, Mapping
from typing import Protocol
from uuid import UUID

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.agent.contracts import channels as agent_channels
from app.modules.agent.contracts import email_threads

from app.modules.agent_surfaces.domain.entities import (
    AgentSurfaceEntity,
    ParsedInboundSurfaceEvent,
    SurfacePlatform,
)
from app.modules.agent_surfaces.domain.channel_names import configured_channel_name
from app.modules.agent_surfaces.domain.external_accounts import account_of
from app.modules.agent_surfaces.domain.place_privacy import is_private_place
from app.modules.agent_surfaces.services.surface_route_types import (
    ResolvedSurfaceRoute,
)
from app.modules.channels.contracts import (
    ContactsHome,
    GroupHome,
    Home,
    MembersHome,
    Place,
    Source,
    SourceKind,
    direct_channel,
    source_for,
)
from app.modules.channels.contracts import places
from app.modules.channels.contracts.deliveries import last_sent_by_conversation
from app.modules.channels.contracts.places import ReplyAddress


class ChannelSeats(Protocol):
    """Where things sit in channels: places, what was heard at them, and the
    person's conversation there.

    What a surface asks of other modules about places, behind one seam so the
    binder, routing and delivery can be exercised without a database.
    """

    async def source_for(self, *, pod_id: UUID, place: Place, home: Home) -> Source: ...

    async def addressed_at(
        self, source_id: UUID, delivery_ref: Mapping[str, object]
    ) -> None: ...

    async def lock_person(
        self,
        *,
        channel_id: UUID,
        pod_id: UUID,
        agent_id: UUID | None,
        person_id: UUID,
        platform: str | None,
        thread: str | None = None,
    ) -> None: ...

    async def conversation_in_channel(
        self,
        *,
        channel_id: UUID,
        pod_id: UUID,
        agent_id: UUID | None,
        user_id: UUID,
        contact_id: UUID | None,
        platform: str | None,
    ) -> UUID | None: ...

    async def direct_channel(self, *, pod_id: UUID, user_id: UUID) -> UUID: ...

    async def reply_address(
        self, conversation_id: UUID, *, at_source_id: UUID | None = None
    ) -> ReplyAddress | None: ...

    async def person_places(
        self,
        *,
        platform: str,
        external_user_id: str,
        surface_ids: Collection[UUID] | None = None,
        pod_id: UUID | None = None,
        limit: int = 10,
    ) -> list[Source]: ...

    async def people_places(
        self,
        *,
        platform: str,
        external_user_ids: Collection[str],
        surface_id: UUID,
        pod_id: UUID,
    ) -> dict[str, Source]: ...

    async def places_hearing(
        self,
        *,
        platform: str,
        external_channel_id: str,
        surface_ids: Collection[UUID] | None,
    ) -> list[Source]: ...

    async def answers_every_line_at(
        self, *, external_channel_id: str, surface_id: UUID, agent_id: UUID
    ) -> bool: ...

    async def conversation_at(
        self,
        source_id: UUID,
        *,
        sender_external_id: str | None = None,
        external_thread_id: str | None = None,
    ) -> UUID | None: ...

    async def last_sent_by_conversation(
        self,
        *,
        conversation_id: UUID,
        platform: str,
        recipient_user_id: UUID,
        source_id: UUID | None = None,
    ) -> str | None: ...

    async def heard_in(
        self, conversation_id: UUID, *, source_id: UUID
    ) -> Mapping[str, object] | None: ...


async def find_or_open[R](
    seats: ChannelSeats,
    *,
    channel_id: UUID,
    platform: str | None,
    pod_id: UUID,
    agent_id: UUID | None,
    user_id: UUID,
    contact_id: UUID | None,
    found: Callable[[UUID], Awaitable[R | None]],
    opening: Callable[[], Awaitable[R]],
) -> R:
    """A person's one conversation with an agent on a platform of a channel,
    opened if new. ``platform`` is the one they wrote on; None is Lemma.

    Serialised on the person and the platform, so two first messages open one:
    the lock is taken, the conversation looked for under it, and opened under
    it. ``found`` says what a conversation already there comes to -- ``None``
    where the caller may not keep it -- and ``opening`` opens one. The lock
    lasts the transaction, so whatever commits on the way -- authorizing the
    person -- is the caller's to do before.
    """
    await seats.lock_person(
        channel_id=channel_id,
        pod_id=pod_id,
        agent_id=agent_id,
        person_id=contact_id or user_id,
        platform=platform,
    )
    existing = await seats.conversation_in_channel(
        channel_id=channel_id,
        pod_id=pod_id,
        agent_id=agent_id,
        user_id=user_id,
        contact_id=contact_id,
        platform=platform,
    )
    if existing is not None and (kept := await found(existing)) is not None:
        return kept
    return await opening()


class ChannelSeatsInDatabase:
    """The seats, as ``channels`` and ``agent`` keep them."""

    def __init__(self, uow: SqlAlchemyUnitOfWork) -> None:
        self.uow = uow

    async def source_for(self, *, pod_id: UUID, place: Place, home: Home) -> Source:
        return await source_for(self.uow, pod_id=pod_id, place=place, home=home)

    async def addressed_at(
        self, source_id: UUID, delivery_ref: Mapping[str, object]
    ) -> None:
        await places.addressed_at(self.uow, source_id, delivery_ref)

    async def lock_person(
        self,
        *,
        channel_id: UUID,
        pod_id: UUID,
        agent_id: UUID | None,
        person_id: UUID,
        platform: str | None,
        thread: str | None = None,
    ) -> None:
        if thread:
            await email_threads.lock_person_in_thread(
                self.uow,
                channel_id=channel_id,
                pod_id=pod_id,
                agent_id=agent_id,
                person_id=person_id,
                platform=platform,
                thread=thread,
            )
            return
        await agent_channels.lock_person_in_channel(
            self.uow,
            channel_id=channel_id,
            pod_id=pod_id,
            agent_id=agent_id,
            person_id=person_id,
            platform=platform,
        )

    async def conversation_in_channel(
        self,
        *,
        channel_id: UUID,
        pod_id: UUID,
        agent_id: UUID | None,
        user_id: UUID,
        contact_id: UUID | None,
        platform: str | None,
    ) -> UUID | None:
        return await agent_channels.conversation_in_channel(
            self.uow,
            channel_id=channel_id,
            pod_id=pod_id,
            agent_id=agent_id,
            user_id=user_id,
            contact_id=contact_id,
            platform=platform,
        )

    async def direct_channel(self, *, pod_id: UUID, user_id: UUID) -> UUID:
        return (await direct_channel(self.uow, pod_id=pod_id, user_id=user_id)).id

    async def reply_address(
        self, conversation_id: UUID, *, at_source_id: UUID | None = None
    ) -> ReplyAddress | None:
        return await places.reply_address(
            self.uow, conversation_id, at_source_id=at_source_id
        )

    async def person_places(
        self,
        *,
        platform: str,
        external_user_id: str,
        surface_ids: Collection[UUID] | None = None,
        pod_id: UUID | None = None,
        limit: int = 10,
    ) -> list[Source]:
        return await places.person_places(
            self.uow,
            platform=platform,
            external_user_id=external_user_id,
            surface_ids=surface_ids,
            pod_id=pod_id,
            limit=limit,
        )

    async def people_places(
        self,
        *,
        platform: str,
        external_user_ids: Collection[str],
        surface_id: UUID,
        pod_id: UUID,
    ) -> dict[str, Source]:
        return await places.people_places(
            self.uow,
            platform=platform,
            external_user_ids=external_user_ids,
            surface_id=surface_id,
            pod_id=pod_id,
        )

    async def places_hearing(
        self,
        *,
        platform: str,
        external_channel_id: str,
        surface_ids: Collection[UUID] | None,
    ) -> list[Source]:
        return await places.places_hearing(
            self.uow,
            platform=platform,
            external_channel_id=external_channel_id,
            surface_ids=surface_ids,
        )

    async def answers_every_line_at(
        self, *, external_channel_id: str, surface_id: UUID, agent_id: UUID
    ) -> bool:
        return await places.answers_every_line_at(
            self.uow,
            external_channel_id=external_channel_id,
            surface_id=surface_id,
            agent_id=agent_id,
        )

    async def conversation_at(
        self,
        source_id: UUID,
        *,
        sender_external_id: str | None = None,
        external_thread_id: str | None = None,
    ) -> UUID | None:
        return await places.conversation_at(
            self.uow,
            source_id,
            sender_external_id=sender_external_id,
            external_thread_id=external_thread_id,
        )

    async def last_sent_by_conversation(
        self,
        *,
        conversation_id: UUID,
        platform: str,
        recipient_user_id: UUID,
        source_id: UUID | None = None,
    ) -> str | None:
        return await last_sent_by_conversation(
            self.uow,
            conversation_id=conversation_id,
            platform=platform,
            recipient_user_id=recipient_user_id,
            source_id=source_id,
        )

    async def heard_in(
        self, conversation_id: UUID, *, source_id: UUID
    ) -> Mapping[str, object] | None:
        return await places.heard_in(self.uow, conversation_id, source_id=source_id)


_GROUP = "CHANNEL"
_EMAIL = "EMAIL"


def is_shared(route: ResolvedSurfaceRoute, parsed: ParsedInboundSurfaceEvent) -> bool:
    """Whether several people read what is said in this place."""
    if route.conversation_kind == _GROUP:
        return True
    return route.conversation_kind == _EMAIL and bool(_copied(parsed))


def is_private(surface: AgentSurfaceEntity, parsed: ParsedInboundSurfaceEvent) -> bool:
    """Whether the platform keeps this place to its members. Only a Slack
    public channel and a Teams standard channel are open to their workspace,
    and only on the platform's word (``domain/place_privacy``): a place whose
    kind nothing said is private."""
    if surface.surface_type not in (SurfacePlatform.SLACK, SurfacePlatform.TEAMS):
        return True
    return is_private_place(surface.surface_type, parsed.metadata)


def place_of(
    *,
    surface: AgentSurfaceEntity,
    parsed: ParsedInboundSurfaceEvent,
    route: ResolvedSurfaceRoute,
    external_user_id: str | None,
) -> Place:
    """The place this message was said in, as a channel source names it."""
    platform = surface.surface_type.value
    account = account_of(surface)
    if is_shared(route, parsed):
        where = (
            parsed.external_thread_id
            if route.conversation_kind == _EMAIL
            else parsed.external_channel_id
        )
        return Place(
            surface_id=surface.id,
            platform=platform,
            account=account,
            kind=SourceKind.CHAT,
            external_channel_id=where,
            external_user_id=None,
            title=_title(surface, parsed),
            is_private=is_private(surface, parsed),
        )
    return Place(
        surface_id=surface.id,
        platform=platform,
        account=account,
        kind=SourceKind.PERSON,
        external_channel_id=None,
        external_user_id=external_user_id,
    )


def home_of(place: Place, *, user_id: UUID, contact_id: UUID | None) -> Home:
    """The channel a place heard for the first time belongs to. For a
    contact, ``user_id`` is the member who looks after them, who follows it."""
    if place.kind is SourceKind.CHAT:
        return GroupHome(title=place.title)
    if contact_id is not None:
        return ContactsHome(contact_id=contact_id, keeper_user_id=user_id)
    return MembersHome(user_id=user_id)


def _copied(parsed: ParsedInboundSurfaceEvent) -> list[str]:
    copied = parsed.reply_target.get("cc") if parsed.reply_target else None
    return [address for address in copied or [] if isinstance(address, str)]


def _title(
    surface: AgentSurfaceEntity, parsed: ParsedInboundSurfaceEvent
) -> str | None:
    named = parsed.metadata.get("chat_title") or parsed.metadata.get("subject")
    if isinstance(named, str) and named.strip():
        return named.strip()[:255]
    return configured_channel_name(surface, parsed)
