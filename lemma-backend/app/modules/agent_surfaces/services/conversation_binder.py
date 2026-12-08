"""The conversation a message continues, found by where it was said and who said it.

A message is said in a place -- a person's private chat, a group, an email
thread -- and every place is a source of a channel (``channel_places``). A
person has one conversation per agent on each platform of a channel, however
many threads, numbers or days they write across there. Their WhatsApp chat
and their email are two places of their one DIRECT channel, and two
conversations: what is asked on one is neither read nor answered on the
other, and neither waits for the other's run. A chat that moves to another
number of the pool, or another of the pod's bots on the platform, is still
theirs on that platform and continues it. So binding is three steps -- place
the message, note what was heard there (how to answer it), and find or open
the person's conversation on its platform -- and only a different platform,
agent or person opens another.

A member's own email is the exception: an email belongs to the conversation
that sent it, so a reply continues that conversation -- whichever agent it is
with -- and a new email opens a new one (``email_conversations``).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from uuid import UUID

from app.core.authorization.current import reset_current_context, set_current_context
from app.core.authorization.delegation import agent_display_name, effective_agent_id
from app.core.authorization.factory import create_authorization_data_service
from app.core.domain.errors import DomainError
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.agent.contracts import channels as agent_conversations
from app.modules.agent.contracts import email_threads
from app.modules.agent_surfaces.domain.channel_names import configured_channel_name
from app.modules.agent_surfaces.domain.conversation_surface import (
    ConversationSurface,
)
from app.modules.agent_surfaces.domain.entities import (
    AgentSurfaceEntity,
    ParsedInboundSurfaceEvent,
    ResolvedSurfaceUser,
)
from app.modules.agent_surfaces.domain.ports import SurfaceInstallationRepositoryPort
from app.modules.agent_surfaces.domain.surface_event_metadata import (
    build_surface_event_metadata,
)
from app.modules.agent_surfaces.infrastructure.repositories.conversation_surface_repository import (
    ConversationSurfaces,
)
from app.modules.agent_surfaces.services.channel_places import (
    ChannelSeats,
    ChannelSeatsInDatabase,
    find_or_open,
    home_of,
    place_of,
)
from app.modules.agent_surfaces.services.channel_lines import reply_ref_of
from app.modules.agent_surfaces.services.contact_keepers import owned_or_moved
from app.modules.agent_surfaces.services.email_conversations import (
    ThreadFound,
    is_member_email,
    members_own,
    thread_conversation,
)
from app.modules.agent_surfaces.services.surface_route_types import (
    ResolvedSurfaceRoute,
)
from app.modules.channels.contracts import Source, SourceKind

_CONVERSATION_TITLE_MAX_LENGTH = 120

#: What a reply's subject starts with, however many times over.
_REPLY_PREFIXES = ("re:", "fwd:", "fw:")


@dataclass(frozen=True, slots=True)
class BoundThread:
    """The conversation a message continues, and the place it was said."""

    conversation_id: UUID
    source_id: UUID
    #: Set only when this message opened the conversation: the moment worth
    #: naming the thread on the platform.
    created_title: str | None = None
    #: Who answers, when it is not who routing chose: a member's email
    #: continuing a conversation they have with another of the pod's agents.
    route: ResolvedSurfaceRoute | None = None


class ConversationBinder:
    """Find or open the conversation a message belongs to."""

    def __init__(
        self,
        *,
        uow: SqlAlchemyUnitOfWork,
        surface_repository: SurfaceInstallationRepositoryPort,
        seats: ChannelSeats | None = None,
        conversation_surfaces: ConversationSurfaces | None = None,
    ) -> None:
        self.uow = uow
        self.surface_repository = surface_repository
        self.seats = seats or ChannelSeatsInDatabase(uow)
        self.conversation_surfaces = conversation_surfaces or ConversationSurfaces(uow)

    async def bind_conversation(
        self,
        *,
        surface: AgentSurfaceEntity,
        parsed: ParsedInboundSurfaceEvent,
        resolved_user: ResolvedSurfaceUser,
        route: ResolvedSurfaceRoute,
        contact_id: UUID | None = None,
    ) -> BoundThread:
        """The person's conversation with the answering agent, where they wrote.

        ``resolved_user`` is the member the conversation is kept by: the
        person themselves, or -- for a contact (``contact_id``) -- the member
        who looks after them. Its ``external_user_id`` is the sender's own id
        on the platform, which keys their private place.

        A resolved member is a precondition: every caller refuses an
        unresolved sender well before here.
        """
        user_id = resolved_user.internal_user_id
        if user_id is None:
            raise ValueError("A conversation cannot be bound to an unresolved sender")
        place = place_of(
            surface=surface,
            parsed=parsed,
            route=route,
            external_user_id=resolved_user.external_user_id,
        )
        source = await self.seats.source_for(
            pod_id=route.pod_id,
            place=place,
            home=home_of(place, user_id=user_id, contact_id=contact_id),
        )
        # How to answer the place: its reply target, never what was said.
        # When it was heard is the message's line's to say, once it is one.
        await self.seats.addressed_at(source.id, reply_ref_of(parsed))
        answering: ResolvedSurfaceRoute | None = None
        if source.kind is SourceKind.PERSON and is_member_email(
            source.platform, contact_id
        ):
            conversation_id, title, answering = await self._email_conversation(
                source=source,
                surface=surface,
                parsed=parsed,
                resolved_user=resolved_user,
                user_id=user_id,
                route=route,
            )
        else:
            conversation_id, title = await self._persons_conversation(
                source=source,
                surface=surface,
                parsed=parsed,
                resolved_user=resolved_user,
                user_id=user_id,
                contact_id=contact_id,
                route=route,
            )
        await self._note_surface(
            conversation_id=conversation_id,
            surface=surface,
            parsed=parsed,
            resolved_user=resolved_user,
            route=answering or route,
        )
        return BoundThread(
            conversation_id=conversation_id,
            source_id=source.id,
            created_title=title,
            route=answering,
        )

    async def _email_conversation(
        self,
        *,
        source: Source,
        surface: AgentSurfaceEntity,
        parsed: ParsedInboundSurfaceEvent,
        resolved_user: ResolvedSurfaceUser,
        user_id: UUID,
        route: ResolvedSurfaceRoute,
    ) -> tuple[UUID, str | None, ResolvedSurfaceRoute | None]:
        """The member's conversation their email belongs to, opened if new,
        and who answers in it when that is not ``route``'s agent.

        A reply continues the conversation its thread belongs to -- with that
        conversation's own agent, if they may run it; a new email, or a reply
        to a conversation they may no longer run, opens a new one.
        """
        found = await thread_conversation(
            self.uow,
            seats=self.seats,
            place=source,
            thread_root=parsed.external_thread_id,
            sender_external_id=resolved_user.external_user_id,
            user_id=user_id,
            pod_id=route.pod_id,
        )
        if found.conversation is not None:
            answering = await self._answering_in(
                found.conversation.agent_id, route=route, user_id=user_id
            )
            if answering is not None:
                return (
                    found.conversation.id,
                    None,
                    None if answering is route else answering,
                )
        return await self._open_email_conversation(
            source=source,
            surface=surface,
            parsed=parsed,
            resolved_user=resolved_user,
            user_id=user_id,
            route=route,
            found=found,
        )

    async def _answering_in(
        self, agent_id: UUID | None, *, route: ResolvedSurfaceRoute, user_id: UUID
    ) -> ResolvedSurfaceRoute | None:
        """``route``, aimed at the agent a continued conversation is with;
        None when that agent is gone or the member may not run it."""
        agent = effective_agent_id(agent_id, pod_id=route.pod_id)
        if agent == effective_agent_id(route.agent_id, pod_id=route.pod_id):
            return route
        identity = await agent_conversations.surface_agent_identity(self.uow, agent)
        if identity is None:
            return None
        name = None if identity.is_pod_default else identity.name
        auth_ctx = await create_authorization_data_service(self.uow).build_user_context(
            user_id=user_id, pod_id=route.pod_id
        )
        token = set_current_context(auth_ctx)
        try:
            await agent_conversations.authorize_surface_conversation(
                self.uow, pod_id=route.pod_id, agent_name=name, user_id=user_id
            )
        except DomainError:
            return None
        finally:
            reset_current_context(token)
        return replace(
            route,
            agent_id=identity.id,
            agent_name=name,
            agent_display_name=agent_display_name(name),
        )

    async def _open_email_conversation(
        self,
        *,
        source: Source,
        surface: AgentSurfaceEntity,
        parsed: ParsedInboundSurfaceEvent,
        resolved_user: ResolvedSurfaceUser,
        user_id: UUID,
        route: ResolvedSurfaceRoute,
        found: ThreadFound,
    ) -> tuple[UUID, str | None, ResolvedSurfaceRoute | None]:
        """A new conversation for a member's email, with ``route``'s agent.

        Serialised on the thread: two emails starting one thread open one
        conversation. Authorizing commits, so it comes before the lock, as in
        ``_persons_conversation``.
        """
        thread = parsed.external_thread_id
        auth_ctx = await create_authorization_data_service(self.uow).build_user_context(
            user_id=user_id, pod_id=route.pod_id
        )
        token = set_current_context(auth_ctx)
        try:
            await agent_conversations.authorize_surface_conversation(
                self.uow,
                pod_id=route.pod_id,
                agent_name=route.agent_name,
                user_id=user_id,
            )
            await self.seats.lock_person(
                channel_id=source.channel_id,
                pod_id=route.pod_id,
                agent_id=route.agent_id,
                person_id=user_id,
                platform=source.platform,
                thread=thread,
            )
            # Another email of theirs in this thread may have opened it while
            # they were being authorized.
            if thread and (
                again := await self._opened_in_thread(
                    source, resolved_user, route=route, user_id=user_id, thread=thread
                )
            ):
                return again, None, None

            async def opening() -> agent_conversations.SurfaceConversation:
                return await agent_conversations.open_surface_conversation(
                    self.uow,
                    pod_id=route.pod_id,
                    agent_name=route.agent_name,
                    user_id=user_id,
                    channel_id=source.channel_id,
                    platform=source.platform,
                    title=_email_title(
                        parsed, fallback=f"{surface.surface_type.value} Conversation"
                    ),
                    metadata=email_threads.thread_metadata(thread),
                    started_on=surface.surface_type.value,
                    # Checked above, so nothing between the lock and the insert
                    # releases the connection.
                    require_execute_grant=False,
                )

            opened = await email_threads.opened_or_held(
                self.uow,
                opening,
                channel_id=source.channel_id,
                pod_id=route.pod_id,
                agent_id=route.agent_id,
                user_id=user_id,
            )
            conversation_id, title = (
                (opened.conversation_id, None)
                if isinstance(opened, email_threads.Held)
                else (opened.id, opened.title)
            )
            if found.answers_line is not None:
                # What they are answering, which no conversation of theirs
                # holds: the line we emailed them.
                await agent_conversations.append_notification_message(
                    self.uow,
                    conversation_id=conversation_id,
                    message=found.answers_line.text,
                    notification_id=found.answers_line.id,
                )
            return conversation_id, title, None
        finally:
            reset_current_context(token)

    async def _opened_in_thread(
        self,
        source: Source,
        resolved_user: ResolvedSurfaceUser,
        *,
        route: ResolvedSurfaceRoute,
        user_id: UUID,
        thread: str,
    ) -> UUID | None:
        """The conversation with ``route``'s agent this thread already has: the
        one opened for it, or the one that took up a line of it. Never another
        agent's -- the one ``_answering_in`` turned away is still there."""
        opened = await email_threads.conversation_opened_for_thread(
            self.uow,
            channel_id=source.channel_id,
            pod_id=route.pod_id,
            agent_id=route.agent_id,
            user_id=user_id,
            thread=thread,
        )
        if opened is not None:
            return opened
        taken = await members_own(
            self.uow,
            await self.seats.conversation_at(
                source.id,
                sender_external_id=resolved_user.external_user_id,
                external_thread_id=thread,
            ),
            user_id=user_id,
            pod_id=route.pod_id,
        )
        if taken is None or effective_agent_id(
            taken.agent_id, pod_id=route.pod_id
        ) != effective_agent_id(route.agent_id, pod_id=route.pod_id):
            return None
        return taken.id

    async def _persons_conversation(
        self,
        *,
        source: Source,
        surface: AgentSurfaceEntity,
        parsed: ParsedInboundSurfaceEvent,
        resolved_user: ResolvedSurfaceUser,
        user_id: UUID,
        contact_id: UUID | None,
        route: ResolvedSurfaceRoute,
    ) -> tuple[UUID, str | None]:
        """The person's conversation with this agent on this platform, opened if new.

        Opening is serialised on the person and the channel, so two first
        messages open one. The lock lasts only the transaction, and
        authorizing the person commits -- it hands the connection back -- so
        they are authorized first, and the lock taken after, around nothing
        but looking again and opening.
        """
        found = await self._kept(
            source=source, user_id=user_id, contact_id=contact_id, route=route
        )
        if found is not None:
            return found, None
        auth_ctx = await create_authorization_data_service(self.uow).build_user_context(
            user_id=user_id, pod_id=route.pod_id
        )
        token = set_current_context(auth_ctx)
        try:
            await agent_conversations.authorize_surface_conversation(
                self.uow,
                pod_id=route.pod_id,
                agent_name=route.agent_name,
                user_id=user_id,
            )

            # Another message from them may have opened it while they were
            # being authorized.
            async def still_kept(found: UUID) -> tuple[UUID, str | None] | None:
                if await self._keeps(found, user_id=user_id, contact_id=contact_id):
                    return found, None
                return None

            async def opening() -> tuple[UUID, str | None]:
                opened = await agent_conversations.open_surface_conversation(
                    self.uow,
                    pod_id=route.pod_id,
                    agent_name=route.agent_name,
                    user_id=user_id,
                    contact_id=contact_id,
                    channel_id=source.channel_id,
                    platform=source.platform,
                    title=_title(
                        parsed, fallback=f"{surface.surface_type.value} Conversation"
                    ),
                    started_on=surface.surface_type.value,
                    # Checked above, so nothing between the lock and the
                    # insert releases the connection.
                    require_execute_grant=False,
                )
                return opened.id, opened.title

            return await find_or_open(
                self.seats,
                channel_id=source.channel_id,
                platform=source.platform,
                pod_id=route.pod_id,
                agent_id=route.agent_id,
                user_id=user_id,
                contact_id=contact_id,
                found=still_kept,
                opening=opening,
            )
        finally:
            reset_current_context(token)

    async def _kept(
        self,
        *,
        source: Source,
        user_id: UUID,
        contact_id: UUID | None,
        route: ResolvedSurfaceRoute,
    ) -> UUID | None:
        """The person's conversation with this agent on this platform, if any.

        A contact's found conversation must still be kept by ``user_id`` -- or
        move to them -- or one keeper's history would be handed to another.
        """
        found = await self.seats.conversation_in_channel(
            channel_id=source.channel_id,
            pod_id=route.pod_id,
            agent_id=route.agent_id,
            user_id=user_id,
            contact_id=contact_id,
            platform=source.platform,
        )
        if found is None:
            return None
        return (
            found
            if await self._keeps(found, user_id=user_id, contact_id=contact_id)
            else None
        )

    async def _keeps(
        self, conversation_id: UUID, *, user_id: UUID, contact_id: UUID | None
    ) -> bool:
        """Whether ``user_id`` keeps this conversation -- or it moves to them."""
        conversation = await agent_conversations.surface_conversation(
            self.uow, conversation_id
        )
        return conversation is not None and await owned_or_moved(
            self.uow, conversation, user_id, contact_id=contact_id
        )

    async def _note_surface(
        self,
        *,
        conversation_id: UUID,
        surface: AgentSurfaceEntity,
        parsed: ParsedInboundSurfaceEvent,
        resolved_user: ResolvedSurfaceUser,
        route: ResolvedSurfaceRoute,
    ) -> None:
        """Where the conversation was last written to from."""
        await self.conversation_surfaces.record_place(
            conversation_id, surface_place(surface, parsed, resolved_user, route)
        )


def surface_place(
    surface: AgentSurfaceEntity,
    parsed: ParsedInboundSurfaceEvent,
    resolved_user: ResolvedSurfaceUser,
    route: ResolvedSurfaceRoute,
) -> ConversationSurface:
    surface_event_metadata = build_surface_event_metadata(
        surface.surface_type.value, parsed.metadata
    )
    return ConversationSurface(
        surface_id=surface.id,
        surface_platform=surface.surface_type.value,
        external_channel_id=parsed.external_channel_id,
        channel_name=configured_channel_name(surface, parsed),
        external_thread_id=parsed.external_thread_id,
        external_user_id=resolved_user.external_user_id,
        external_message_id=parsed.external_message_id,
        route_key=route.route_key,
        conversation_kind=route.conversation_kind,
        routed_agent_id=route.agent_id,
        # From the route, which names the agent that is answering, not the
        # surface, which only says whose installation it is.
        agent_display_name=agent_display_name(route.agent_name),
        surface_event_metadata=(
            surface_event_metadata.model_dump(mode="json")
            if surface_event_metadata
            else None
        ),
    )


def _email_title(parsed: ParsedInboundSurfaceEvent, *, fallback: str) -> str:
    """An email conversation's title: the thread's subject, without the
    "Re:"s a reply adds; else what the email says."""
    subject = " ".join(str((parsed.metadata or {}).get("subject") or "").split())
    while subject.lower().startswith(_REPLY_PREFIXES):
        subject = subject.split(":", 1)[1].strip()
    if not subject:
        return _title(parsed, fallback=fallback)
    if len(subject) <= _CONVERSATION_TITLE_MAX_LENGTH:
        return subject
    return f"{subject[: _CONVERSATION_TITLE_MAX_LENGTH - 3].rstrip()}..."


def _title(parsed: ParsedInboundSurfaceEvent, *, fallback: str) -> str:
    title = " ".join((parsed.message_text or "").split())
    if not title:
        return fallback
    if len(title) <= _CONVERSATION_TITLE_MAX_LENGTH:
        return title
    return f"{title[: _CONVERSATION_TITLE_MAX_LENGTH - 3].rstrip()}..."
