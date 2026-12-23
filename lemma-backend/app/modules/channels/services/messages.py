"""A member writing in a channel: posting, replying in a thread, editing, deleting.

Where a member's line goes is decided as it is posted:

* a note to members goes nowhere outside;
* a reply in a thread goes where the thread is -- the root's place, and its
  thread there -- and naming another place is refused;
* otherwise the place the member picks, or the one the channel last heard
  from; a member's own channel is the pod in Lemma, and goes nowhere.

Who a line names is read from its parts. A member named must be able to see
the channel, a contact named must be in it; naming anybody else is refused
rather than quietly giving them a badge for a channel they cannot open.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from uuid import UUID

from app.core.authorization.delegation import effective_agent_id
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.infrastructure.work import facts
from app.modules.channels.contracts.facts import ChannelDeliveryRetracted
from app.modules.channels.domain.entities import (
    Channel,
    ChannelKind,
    ChannelMessage,
    Principal,
    Sender,
    SenderKind,
    Source,
)
from app.modules.channels.domain.deliveries import DeliveryReasonCode
from app.modules.channels.domain.idempotency import member_line_name
from app.modules.channels.domain.parts import MAX_PARTS, MentionPart, Part
from app.modules.channels.domain.projection import shareable_by
from app.modules.channels.infrastructure.lines import LineRepository, NewLine
from app.modules.channels.infrastructure.members import MemberRepository
from app.modules.channels.infrastructure.names import Names
from app.modules.channels.infrastructure.mentions import drop_mentions, sync_mentions
from app.modules.channels.infrastructure.repository import ChannelRepository
from app.modules.channels.infrastructure.source_repository import SourceRepository
from app.modules.channels.infrastructure.settled_deliveries import SettledDeliveries
from app.modules.channels.services import drafts
from app.modules.channels.services.posting import Post, Timeline
from app.modules.channels.services.pushes import push_named
from app.modules.channels.services.viewers import member_sees


#: A refusal's code when it names none: by its status.
_CODES = {
    403: "INSUFFICIENT_PERMISSION",
    404: "LINE_NOT_FOUND",
    409: "CHANNEL_CONFLICT",
    422: "VALIDATION_ERROR",
}


class LineRefused(Exception):
    """What a member asked for cannot be done; the reason is theirs to read,
    and its ``code`` a client's to match on."""

    def __init__(
        self, message: str, *, status_code: int = 409, code: str | None = None
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code or _CODES.get(status_code, "CHANNEL_CONFLICT")


@dataclass(frozen=True, slots=True)
class MemberPost:
    text: str
    members_only: bool = False
    source_id: UUID | None = None
    thread_root_id: UUID | None = None
    reply_to_id: UUID | None = None
    parts: Sequence[Part] = field(default_factory=tuple)
    client_message_id: str | None = None
    #: What the client named the line by, for a refusal to say so.
    named_by: str = "client_message_id"


class MemberLines:
    def __init__(self, uow: SqlAlchemyUnitOfWork) -> None:
        self.uow = uow
        self.lines = LineRepository(uow.session)
        self.members = MemberRepository(uow.session)
        self.sources = SourceRepository(uow.session)

    async def post(
        self,
        channel: Channel,
        *,
        user_id: UUID,
        post: MemberPost,
        display_name: str | None = None,
        as_agent: UUID | None = None,
    ) -> ChannelMessage:
        """``as_agent``: said by that agent for ``user_id`` -- a granted agent or
        function posting (``channel.post``) -- rather than by the member."""
        if channel.is_archived:
            raise LineRefused(
                "This channel is archived; bring it back to write here",
                code="CHANNEL_ARCHIVED",
            )
        if len(post.parts) > MAX_PARTS:
            raise LineRefused(f"At most {MAX_PARTS} parts", status_code=422)
        root = await self._thread_root(channel, post.thread_root_id)
        # The member's own name for the line, in their own namespace: a client
        # can never pick a name the pod's own writers use (``run:``, ``wf:``,
        # ``channel-line:`` ...) nor another member's.
        client_id = member_line_name(post.client_message_id, user_id=user_id)
        if client_id is not None:
            earlier = await self.lines.named(channel.id, client_id)
            if earlier is not None:
                return _replayed(
                    earlier, post, root=root, user_id=user_id, as_agent=as_agent
                )
        reply_to = await self._in_channel(channel, post.reply_to_id)
        people, agents = await self._named(channel, post.parts)
        place_id = await self._where_it_goes(channel, post, root)
        message = await Timeline(self.uow).post(
            channel,
            Post(
                line=NewLine(
                    sender=(
                        Sender.agent(as_agent, on_behalf_of=Principal.member(user_id))
                        if as_agent is not None
                        else Sender.member(user_id, display_name=display_name)
                    ),
                    text=post.text,
                    # Written here: carried to the place, never heard there.
                    target_source_id=place_id,
                    members_only=post.members_only,
                    parts=tuple(post.parts),
                    client_message_id=client_id,
                    thread_root_id=root.id if root else None,
                    reply_to_id=reply_to,
                ),
                mentions=people,
                mentioned_agents=agents,
                deliver_to=[place_id] if place_id else [],
                pod_agent_id=effective_agent_id(None, pod_id=channel.pod_id),
            ),
        )
        if message is None:
            raise LineRefused("Say something first", status_code=422)
        if not _said_by(message, user_id=user_id, as_agent=as_agent):
            # Somebody else's line under the same name: never theirs to replay.
            raise LineRefused(f"That {post.named_by} names somebody else's line")
        return message

    async def _thread_root(
        self, channel: Channel, root_id: UUID | None
    ) -> ChannelMessage | None:
        if root_id is None:
            return None
        root = await self.lines.get(root_id)
        if root is None or root.channel_id != channel.id:
            raise LineRefused("That thread is not in this channel", status_code=404)
        if root.thread_root_id is not None:
            # A reply to a reply joins the thread the first one is in.
            parent = await self.lines.get(root.thread_root_id)
            return parent or root
        return root

    async def _in_channel(
        self, channel: Channel, message_id: UUID | None
    ) -> UUID | None:
        if message_id is None:
            return None
        found = await self.lines.get(message_id)
        if found is None or found.channel_id != channel.id:
            raise LineRefused("That line is not in this channel", status_code=404)
        return found.id

    async def _named(
        self, channel: Channel, parts: Sequence[Part]
    ) -> tuple[list[Principal], list[UUID]]:
        named = await Naming(self.uow).of(channel, parts)
        if named.unknown:
            raise LineRefused(
                ", ".join(dict.fromkeys(named.unknown))
                + " is not one of this pod's agents.",
                status_code=422,
            )
        if named.refused:
            raise LineRefused(
                ", ".join(dict.fromkeys(named.refused))
                + " cannot see this channel. Add them first, or do not name them.",
                status_code=422,
            )
        return named.people, named.agents

    async def _where_it_goes(
        self, channel: Channel, post: MemberPost, root: ChannelMessage | None
    ) -> UUID | None:
        if post.members_only:
            if post.source_id is not None:
                raise LineRefused("A note to members goes nowhere outside")
            return None
        if root is not None and root.place_id is not None:
            if post.source_id not in (None, root.place_id):
                raise LineRefused("A reply goes where its thread is", status_code=422)
            return root.place_id
        if post.source_id is not None:
            # Asked of the place itself: a channel's places are read a page
            # at a time, and a contact's web chats alone can fill one.
            if not await self.sources.in_channel(channel.id, {post.source_id}):
                raise LineRefused(
                    "That place does not feed this channel", status_code=404
                )
            return post.source_id
        return carried_to(channel, await self.sources.of_channel(channel.id))

    async def edit(
        self,
        channel: Channel,
        message_id: UUID,
        *,
        user_id: UUID,
        text: str | None,
        parts: Sequence[Part] | None = None,
    ) -> ChannelMessage:
        """``None`` keeps the text, or the parts."""
        line = await self._own(channel, message_id, user_id=user_id)
        if line.is_deleted:
            raise LineRefused("That line was deleted")
        if text is None and parts is None:
            # Nothing named, nothing changed: not an edit.
            return line
        body = (line.text if text is None else text).strip()
        if not body:
            raise LineRefused("Say something, or delete it", status_code=422)
        if parts is None:
            # The words change; who it names does not.
            edited = await self.lines.edit(line.id, text=body)
        else:
            # An edit names people by the same rule a post does.
            people, _ = await self._named(channel, parts)
            edited = await rewrite_line(
                self.uow, message_id=line.id, text=body, parts=parts, people=people
            )
        if edited is None:
            raise LineRefused("That line was deleted")
        return edited

    async def delete(
        self,
        channel: Channel,
        message_id: UUID,
        *,
        user_id: UUID,
        moderates: bool = False,
    ) -> ChannelMessage:
        """Delete one's own line -- or, for whoever ``moderates`` the channel
        (may change it), anybody's: a member's, a contact's, an agent's. An
        agent's answer is also deleted by the member it was made for. A copy
        sent outside Lemma is deleted there too, where its platform allows it,
        and one still waiting for an OK never goes."""
        line = await self._in_this(channel, message_id)
        sender = line.sender
        wrote_it = sender.kind is SenderKind.MEMBER and sender.user_id == user_id
        theirs = sender.kind is SenderKind.AGENT and drafts.made_for(sender) == user_id
        if not wrote_it and not theirs and not moderates:
            raise LineRefused(
                "Only who wrote a line, or asked for it, or may change the "
                "channel, can delete it",
                status_code=403,
            )
        deleted = await erase_line(self.uow, message_id=line.id, by_user_id=user_id)
        if deleted is None:
            raise LineRefused("That line was deleted already")
        await drafts.keep_back(
            self.uow,
            line.id,
            by=user_id if theirs else None,
            code=DeliveryReasonCode.LINE_GONE,
            reason="The line was deleted before it went.",
        )
        for delivery in await SettledDeliveries(self.uow.session).at_places(line.id):
            await facts.emit(
                self.uow,
                ChannelDeliveryRetracted(
                    pod_id=delivery.pod_id,
                    delivery_id=delivery.id,
                    target=delivery.target_key,
                ),
            )
        return deleted

    async def share(
        self,
        channel: Channel,
        message_id: UUID,
        *,
        user_id: UUID,
        through_agent: bool = False,
    ) -> ChannelMessage:
        """Share an agent's answer made with ``user_id``'s own access with
        everybody in the channel. Only theirs to share; sharing one already
        shared changes nothing. One that waited for their OK to be posted
        outside goes now -- which is never an agent's to say."""
        line = await self.lines.get(message_id)
        if line is None or line.channel_id != channel.id:
            raise LineRefused("That line is not in this channel", status_code=404)
        if line.shared_at is not None:
            return line
        in_a_direct = channel.kind is ChannelKind.DIRECT
        if not shareable_by(line, user_id=user_id, in_a_direct=in_a_direct):
            behalf = line.sender.on_behalf_of
            if behalf is None or behalf.user_id != user_id:
                raise LineRefused(
                    "Only the member an answer was made for may share it",
                    status_code=403,
                )
            raise LineRefused("Everybody here can read that line already")
        if through_agent and await drafts.is_held(self.uow, line.id):
            raise LineRefused(
                "Only the person it was made for can say this may be posted",
                status_code=403,
            )
        shared = await self.lines.share(line.id)
        if shared is None:
            # Shared, or deleted, meanwhile: as it is now.
            now = await self.lines.get(line.id)
            if now is None or now.is_deleted:
                raise LineRefused("That line was deleted")
            return now
        await drafts.release(self.uow, line.id, by=user_id)
        return shared

    async def _in_this(self, channel: Channel, message_id: UUID) -> ChannelMessage:
        line = await self.lines.get(message_id)
        if line is None or line.channel_id != channel.id:
            raise LineRefused("That line is not in this channel", status_code=404)
        return line

    async def _own(
        self, channel: Channel, message_id: UUID, *, user_id: UUID
    ) -> ChannelMessage:
        line = await self._in_this(channel, message_id)
        if line.sender.kind is not SenderKind.MEMBER or line.sender.user_id != user_id:
            raise LineRefused("Only who wrote a line may change it", status_code=403)
        return line


async def rewrite_line(
    uow: SqlAlchemyUnitOfWork,
    *,
    message_id: UUID,
    text: str,
    parts: Sequence[Part],
    people: Sequence[Principal],
) -> ChannelMessage | None:
    """What a line says now, and who it names: ``people``, as resolved from
    ``parts`` by ``Naming``. Somebody newly named is counted and told, as a
    post tells them; somebody no longer named stops counting. ``None`` when
    the line is gone or deleted."""
    edited = await LineRepository(uow.session).edit(message_id, text=text, parts=parts)
    if edited is None:
        return None
    change = await sync_mentions(uow.session, message=edited, people=people)
    if change.added_users:
        channel = await ChannelRepository(uow.session).get(edited.channel_id)
        if channel is not None:
            await push_named(uow, channel, edited, change.added_users)
    return edited


async def erase_line(
    uow: SqlAlchemyUnitOfWork, *, message_id: UUID, by_user_id: UUID | None = None
) -> ChannelMessage | None:
    """Forget what a line said, and whom it named; it keeps its place, and
    the member who deleted it. ``None`` when it was deleted already."""
    deleted = await LineRepository(uow.session).delete(
        message_id, by_user_id=by_user_id
    )
    if deleted is not None:
        await drop_mentions(uow.session, [deleted.id])
    return deleted


def _said_by(line: ChannelMessage, *, user_id: UUID, as_agent: UUID | None) -> bool:
    """Whether ``line`` is this writer's: the member's own, or -- for a post by
    software -- that agent's for that member."""
    sender = line.sender
    if as_agent is None:
        return sender.kind is SenderKind.MEMBER and sender.user_id == user_id
    return (
        sender.kind is SenderKind.AGENT
        and sender.agent_id == as_agent
        and sender.on_behalf_of is not None
        and sender.on_behalf_of.user_id == user_id
    )


def _replayed(
    earlier: ChannelMessage,
    post: MemberPost,
    *,
    root: ChannelMessage | None,
    user_id: UUID,
    as_agent: UUID | None = None,
) -> ChannelMessage:
    """The line a retry of this post already wrote -- or a refusal, when the
    same name now asks for a different line."""
    if not _said_by(earlier, user_id=user_id, as_agent=as_agent):
        raise LineRefused(f"That {post.named_by} names somebody else's line")
    same = (
        earlier.members_only == post.members_only
        and earlier.thread_root_id == (root.id if root else None)
        and post.source_id in (None, earlier.place_id)
        # What it says, unless its writer changed that since.
        and (
            earlier.edited_at is not None
            or earlier.is_deleted
            or earlier.text == post.text
        )
    )
    if not same:
        raise LineRefused(
            f"That {post.named_by} was used for another line; name this one anew",
            status_code=422,
        )
    return earlier


def carried_to(channel: Channel, sources: Sequence[Source]) -> UUID | None:
    """Where a line written in Lemma goes when nobody picks: the place the
    channel last heard a person at (``sources`` most recently heard first).
    A member's own channel is the pod in Lemma, and goes nowhere."""
    if channel.kind is ChannelKind.DIRECT:
        return None
    heard = [
        source
        for source in sources
        if not source.is_pending and source.last_inbound_at is not None
    ]
    return heard[0].id if heard else None


@dataclass(frozen=True, slots=True)
class Named:
    """Who a line's parts name: the people who may be told of it, the pod's
    agents, the names of anybody it may not name, and of any agent that is
    not the pod's."""

    people: list[Principal]
    agents: list[UUID]
    refused: list[str]
    unknown: list[str] = field(default_factory=list)


class Naming:
    """The rule for naming somebody in a channel: a member must be able to see
    it, a contact must be in it, an agent must be the pod's. A member's line
    naming anybody else is refused; a line heard on a platform keeps its
    words, and only the people who may see the channel are told."""

    def __init__(self, uow: SqlAlchemyUnitOfWork) -> None:
        self.uow = uow
        self.members = MemberRepository(uow.session)

    async def of(self, channel: Channel, parts: Sequence[Part]) -> Named:
        people: list[Principal] = []
        agents: list[UUID] = []
        refused: list[str] = []
        for part in parts:
            if not isinstance(part, MentionPart):
                continue
            if part.kind == "AGENT":
                agents.append(part.id)
            elif part.kind == "MEMBER":
                if await self._member_sees(channel, part.id):
                    people.append(Principal.member(part.id))
                else:
                    refused.append(part.name or "Somebody")
            else:
                person = Principal.contact(part.id)
                if await self.members.of_principal(channel.id, person) is not None:
                    people.append(person)
                else:
                    refused.append(part.name or "A contact")
        named_agents = list(dict.fromkeys(agents))
        known = await Names(self.uow).agents(
            pod_id=channel.pod_id, agent_ids=named_agents
        )
        unknown = [
            part.name or "That agent"
            for part in parts
            if isinstance(part, MentionPart)
            and part.kind == "AGENT"
            and part.id not in known
        ]
        return Named(
            people=list(dict.fromkeys(people)),
            agents=[agent_id for agent_id in named_agents if agent_id in known],
            refused=refused,
            unknown=unknown,
        )

    async def _member_sees(self, channel: Channel, user_id: UUID) -> bool:
        return await member_sees(self.uow, channel, user_id)
