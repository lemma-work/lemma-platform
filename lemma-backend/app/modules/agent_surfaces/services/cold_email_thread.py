"""Addressing a person by email who has never written to us.

Chat platforms cannot start a conversation — a bot with no prior thread has
nowhere to put a message, which is why ``send_to_member`` simply returns False.
Email can, and that asymmetry is the entire reason this module exists.

The hard part is not the send, it is making the *reply* come back to the right
place. The Resend parser derives a reply's thread root as
``references[0] or in_reply_to or message_id``. So we plant a seed id of our
own in the outbound ``References`` header and leave ``In-Reply-To`` empty: a
reply's ``References`` is the original's plus the original's ``Message-ID``,
which puts our seed first and makes it the thread root. This is the ordinary
ticketing-system dangling-reference pattern.

The seed names what the email is about, so the reply can go back to it
(``seeded_by``): a member's email belongs to the conversation that sent it
(``conversation_thread_seed_id``), and every email that conversation sends
them carries the same seed. A line no conversation of theirs wrote -- a notice,
a contact's line -- is named by itself (``cold_thread_seed_id``).

Everything here is pure, so the coordinate arithmetic that decides whether a
reply is ever seen again can be tested without a mail provider or a database.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal
from uuid import UUID, uuid4

from app.modules.agent_surfaces.domain.entities import (
    AgentSurfaceEntity,
    ConversationType,
    ParsedInboundSurfaceEvent,
)
from app.modules.agent_surfaces.domain.models import ColdEmailSendResult, SentEmail
from app.modules.agent_surfaces.domain.ports import ColdEmailThread

# ``external_thread_id`` is a String(255). A message id longer than that is
# truncated on write and then never matches the reply, so the budget is real.
MAX_THREAD_ID_LENGTH = 255

_FALLBACK_DOMAIN = "lemma.invalid"


def _domain_of(address: str | None) -> str:
    """The domain half of the surface's own address.

    ``.invalid`` is reserved by RFC 2606 and can never resolve, so a surface
    with no recorded address yields a seed that is still a syntactically valid
    Message-ID but is obviously not a real mailbox.
    """
    _, _, domain = (address or "").partition("@")
    return domain.strip().lower() or _FALLBACK_DOMAIN


def cold_thread_seed_id(*, notification_id: UUID, surface: AgentSurfaceEntity) -> str:
    """The Message-ID we plant so the reply can be recognised.

    Derived from the notification id rather than randomly, so re-delivering the
    same notification lands on the same thread instead of stacking a second
    conversation on somebody who has not even replied to the first.
    """
    seed = f"<lemma-notification-{notification_id}@{_domain_of(surface.surface_identity_email)}>"
    return seed[:MAX_THREAD_ID_LENGTH]


def conversation_thread_seed_id(
    *, conversation_id: UUID, surface: AgentSurfaceEntity
) -> str:
    """The Message-ID planted on every email a conversation sends a member.

    One per conversation, not per message: its brief, its question and its
    answer are one email thread, and a reply to any of them is a reply to the
    conversation (``seeded_by``). A re-delivered message carries it again, so a
    retry never opens a second thread either.
    """
    seed = f"<lemma-conversation-{conversation_id}@{_domain_of(surface.surface_identity_email)}>"
    return seed[:MAX_THREAD_ID_LENGTH]


#: What a seed of ours names: ``<lemma-{kind}-{uuid}@{domain}>``.
_SEED = re.compile(
    r"^<lemma-(conversation|notification)-"
    r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})@[^<>@\s]+>$"
)


@dataclass(frozen=True, slots=True)
class Seeded:
    """What a thread root of ours names: the conversation that sent the email,
    or the line it carried."""

    kind: Literal["conversation", "notification"]
    id: UUID


def seeded_by(thread_root: str | None) -> Seeded | None:
    """What a reply's thread root names, when the thread is one we started.

    ``None`` for a thread the person started, or a seed of any other kind (a
    follow-up's). Only a name: whoever reads it still checks the conversation
    is the sender's -- a forwarded email carries the same root.
    """
    match = _SEED.match((thread_root or "").strip())
    if match is None:
        return None
    kind = "conversation" if match.group(1) == "conversation" else "notification"
    return Seeded(kind=kind, id=UUID(match.group(2)))


def follow_up_seed_id(surface: AgentSurfaceEntity) -> str:
    """The Message-ID planted for a member's follow-up that opens a thread.

    Random, unlike a notification's: a follow-up is sent once and never
    re-delivered, so there is no second send to land on the same thread.
    """
    seed = f"<lemma-follow-up-{uuid4()}@{_domain_of(surface.surface_identity_email)}>"
    return seed[:MAX_THREAD_ID_LENGTH]


def cold_email_channel_id(surface: AgentSurfaceEntity) -> str | None:
    """Our own mailbox, lowercased — what the parser records as the channel.

    The inbound parser takes this from the ``to`` of the reply, so it must be
    the address we sent *from*, not the recipient.
    """
    address = (surface.surface_identity_email or "").strip().lower()
    return address or None


def build_cold_email_thread(
    *,
    surface: AgentSurfaceEntity,
    recipient_email: str,
    sent: ColdEmailSendResult,
) -> ColdEmailThread:
    """Turn a completed send into the thread coordinates a reply will match."""
    event = ParsedInboundSurfaceEvent(
        platform=surface.surface_type,
        conversation_type=ConversationType.EXTERNAL_DM,
        external_channel_id=cold_email_channel_id(surface),
        external_thread_id=sent.external_thread_id,
        external_message_id=sent.external_message_id,
        sender_external_user_id=recipient_email.strip().lower(),
        sender_email=recipient_email.strip().lower(),
        # They have not said anything yet. An empty body is the honest record,
        # and nothing replays this as conversation history.
        message_text="",
        is_dm=True,
        should_start_conversation=True,
        reply_target=dict(sent.reply_target),
    )
    return ColdEmailThread(
        external_thread_id=sent.external_thread_id,
        external_channel_id=cold_email_channel_id(surface),
        external_message_id=sent.external_message_id,
        last_event=event.model_dump(mode="json"),
    )


def next_in_thread(
    *,
    surface: AgentSurfaceEntity,
    conversation_id: UUID,
    recipient_email: str,
    previous: SentEmail | None,
    subject: str,
) -> dict[str, object]:
    """How to write the next email of a thread a conversation started, before
    the person has answered it: what answers it, as a stored event.

    It names the email before it (``previous``: its ``Message-ID``, in
    ``In-Reply-To`` and after the seed in ``References``) and carries its
    subject -- a mail client threads a message only on a reference to one it
    holds and, for Gmail, the same subject. With no ``previous`` -- the
    provider would not say -- it carries the seed alone, and ``subject``.
    """
    seed = conversation_thread_seed_id(conversation_id=conversation_id, surface=surface)
    address = recipient_email.strip().lower()
    references = [seed] + ([previous.message_id] if previous is not None else [])
    thread = build_cold_email_thread(
        surface=surface,
        recipient_email=address,
        sent=ColdEmailSendResult(
            external_thread_id=seed,
            reply_target={
                "recipient_email": address,
                "subject": (
                    previous.subject if previous and previous.subject else subject
                ),
                "in_reply_to": previous.message_id if previous is not None else None,
                "references": references,
            },
        ),
    )
    return thread.last_event


__all__ = [
    "MAX_THREAD_ID_LENGTH",
    "Seeded",
    "build_cold_email_thread",
    "cold_email_channel_id",
    "cold_thread_seed_id",
    "conversation_thread_seed_id",
    "follow_up_seed_id",
    "next_in_thread",
    "seeded_by",
]
