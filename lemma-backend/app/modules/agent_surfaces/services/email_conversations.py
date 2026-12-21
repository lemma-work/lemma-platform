"""A member's email belongs to the conversation that sent it.

Every other platform keeps a person to one conversation per agent there, however
many threads they write across. A member's email does not, because an email
thread is about one thing, and there are three ways one starts:

* **A conversation emails them** -- a chat, a task, a scheduled run, writing a
  line in their own channel that is pushed to them by email. That thread is
  that conversation's: every email it sends them carries its seed
  (``cold_email_thread.conversation_thread_seed_id``) and names the one before
  it, so the brief, the question it asks and its answer are one thread.
* **They email the Lemma** -- a new email is a new conversation.
* **A notification** with no conversation of theirs behind it -- a notice, a
  contact's line, a mention -- opens a conversation of its own, once.

A reply continues the conversation its thread belongs to (``thread_conversation``):
its root names it, when we started the thread, or a line of it was taken up
there before. Only the member's own: a forwarded email carries the same root,
and never hands its sender somebody else's conversation.

A contact's email, and every chat platform, is unchanged: one conversation per
person on the inbox (``conversation_binder``).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.agent.contracts import channels as agent_conversations
from app.modules.agent.contracts import email_threads
from app.modules.agent.contracts.channels import AudienceKind, SurfaceConversation
from app.modules.agent_surfaces.domain.entities import SurfacePlatform
from app.modules.agent_surfaces.services.channel_places import ChannelSeats
from app.modules.agent_surfaces.services.cold_email_thread import seeded_by
from app.modules.channels.contracts import ChannelMessage, Source
from app.modules.channels.contracts.lines import line_by_id


def is_member_email(platform: str | SurfacePlatform, contact_id: UUID | None) -> bool:
    """Whether a conversation on this platform is one per thread: a member's
    email, which migration 0081 leaves out of the one-per-person index."""
    value = platform.value if isinstance(platform, SurfacePlatform) else platform
    return (value or "").upper() == SurfacePlatform.RESEND.value and contact_id is None


async def members_own(
    uow: SqlAlchemyUnitOfWork,
    conversation_id: UUID | None,
    *,
    user_id: UUID,
    pod_id: UUID,
) -> SurfaceConversation | None:
    """``conversation_id``, when it is this member's own conversation in this
    pod -- never a contact's they keep, nor another member's: what an email of
    theirs may continue."""
    if conversation_id is None:
        return None
    conversation = await agent_conversations.surface_conversation(uow, conversation_id)
    if (
        conversation is None
        or conversation.user_id != user_id
        or conversation.pod_id != pod_id
        or conversation.audience.kind is not AudienceKind.MEMBER
    ):
        return None
    return conversation


@dataclass(frozen=True, slots=True)
class ThreadFound:
    """What a member's email continues, or what a new conversation for it
    should have in view."""

    #: Their conversation the thread belongs to; None: it starts one.
    conversation: SurfaceConversation | None = None
    #: The line of theirs we emailed them that this answers, when no
    #: conversation of theirs wrote it: the new conversation shows it.
    answers_line: ChannelMessage | None = None


async def thread_conversation(
    uow: SqlAlchemyUnitOfWork,
    *,
    seats: ChannelSeats,
    place: Source,
    thread_root: str | None,
    sender_external_id: str | None,
    user_id: UUID,
    pod_id: UUID,
) -> ThreadFound:
    """The member's conversation an email of theirs continues, if any.

    In order: the conversation whose seed is the thread's root (we started the
    thread); the conversation that wrote the line a seed names (an email sent
    before seeds named conversations), or the one opened for that line; the
    conversation a line of theirs in this thread was taken up in before (a
    thread they started, or one answered before). Each only if it is the
    sender's own (``members_own``).
    """
    seeded = seeded_by(thread_root)
    named_line: ChannelMessage | None = None
    candidates: list[UUID | None] = []
    if seeded is not None and seeded.kind == "conversation":
        candidates.append(seeded.id)
    elif seeded is not None:
        named_line = await line_by_id(uow, seeded.id)
        if named_line is not None and named_line.pod_id == pod_id:
            candidates.append(named_line.conversation_id)
            candidates.append(
                await email_threads.conversation_opened_for_line(
                    uow, pod_id=pod_id, user_id=user_id, line_id=named_line.id
                )
            )
    if thread_root:
        candidates.append(
            await seats.conversation_at(
                place.id,
                sender_external_id=sender_external_id,
                external_thread_id=thread_root,
            )
        )
    for candidate in candidates:
        own = await members_own(uow, candidate, user_id=user_id, pod_id=pod_id)
        if own is not None:
            return ThreadFound(conversation=own)
    # A line we sent them from their own channel, answered for the first time:
    # whoever opens the conversation shows it. Never another channel's line --
    # a forwarded email's root names lines its sender may not read.
    if named_line is not None and named_line.channel_id == place.channel_id:
        return ThreadFound(answers_line=named_line)
    return ThreadFound()


__all__ = ["ThreadFound", "is_member_email", "members_own", "thread_conversation"]
