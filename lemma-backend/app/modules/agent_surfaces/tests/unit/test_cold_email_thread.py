"""The coordinate arithmetic that decides whether a reply is ever seen again.

Pure functions, so the part of cold-open email that fails *silently* — a thread
id that does not match what the inbound parser derives — can be tested without a
mail provider or a database.
"""

from __future__ import annotations

from uuid import uuid4

from app.modules.agent_surfaces.domain.entities import (
    AgentSurfaceEntity,
    ParsedInboundSurfaceEvent,
    SurfaceConfig,
    SurfacePlatform,
)
from app.modules.agent_surfaces.domain.models import ColdEmailSendResult, SentEmail
from app.modules.agent_surfaces.services.cold_email_thread import (
    MAX_THREAD_ID_LENGTH,
    Seeded,
    build_cold_email_thread,
    cold_thread_seed_id,
    conversation_thread_seed_id,
    follow_up_seed_id,
    next_in_thread,
    seeded_by,
)


def _surface(address: str | None = "pod-1@ops.lemma.work") -> AgentSurfaceEntity:
    return AgentSurfaceEntity(
        id=uuid4(),
        pod_id=uuid4(),
        agent_id=uuid4(),
        name="resend",
        surface_type=SurfacePlatform.RESEND,
        config=SurfaceConfig(),
        surface_identity_email=address,
    )


def test_the_seed_is_a_message_id_that_fits_the_column():
    """``external_thread_id`` is String(255).

    A seed longer than that is truncated on write and then never matches the
    reply — the failure looks like "they just never answered".
    """
    seed = cold_thread_seed_id(notification_id=uuid4(), surface=_surface())

    assert seed.startswith("<lemma-notification-")
    assert seed.endswith("@ops.lemma.work>")
    assert len(seed) <= MAX_THREAD_ID_LENGTH


def test_the_same_notification_always_seeds_the_same_thread():
    """Why the seed is derived, not random: re-delivery must not fork a thread."""
    notification_id = uuid4()
    surface = _surface()

    assert cold_thread_seed_id(
        notification_id=notification_id, surface=surface
    ) == cold_thread_seed_id(notification_id=notification_id, surface=surface)


def test_a_surface_with_no_address_still_yields_a_valid_message_id():
    """RFC 2606 reserves ``.invalid``, so it can never resolve to a real host."""
    seed = cold_thread_seed_id(notification_id=uuid4(), surface=_surface(None))

    assert seed.startswith("<") and seed.endswith(">")
    assert "@lemma.invalid>" in seed


def test_the_stored_event_parses_back_as_an_inbound_event():
    """It is written to ``link.last_event``, and egress refuses an unparseable one.

    ``_resolve_egress_target`` bails when a link's last event will not validate,
    so a malformed blob here means the agent's own next message in this
    conversation goes nowhere — with no error anywhere.
    """
    surface = _surface()
    thread = build_cold_email_thread(
        surface=surface,
        recipient_email="Bob@Example.com",
        sent=ColdEmailSendResult(
            external_thread_id="<seed@ops.lemma.work>",
            external_message_id="email-9",
            reply_target={"recipient_email": "Bob@Example.com", "subject": "Standup"},
        ),
    )

    event = ParsedInboundSurfaceEvent.model_validate(thread.last_event)
    assert event.external_thread_id == "<seed@ops.lemma.work>"
    # Both sides lowercased: the parser records the sender that way, and the
    # match is exact.
    assert event.sender_external_user_id == "bob@example.com"
    assert thread.external_channel_id == "pod-1@ops.lemma.work"


# ----------------------------------------- a member's email is its conversation's


def test_a_conversations_seed_names_it_back():
    """A reply's root is our seed: reading it back is how the reply finds the
    conversation that sent the email."""
    conversation_id = uuid4()
    seed = conversation_thread_seed_id(
        conversation_id=conversation_id, surface=_surface()
    )

    assert seed.startswith("<lemma-conversation-")
    assert len(seed) <= MAX_THREAD_ID_LENGTH
    assert seeded_by(seed) == Seeded(kind="conversation", id=conversation_id)


def test_a_notifications_seed_names_its_line():
    """Emails sent before seeds named conversations still find their way back,
    through the line they carried."""
    line_id = uuid4()
    seed = cold_thread_seed_id(notification_id=line_id, surface=_surface())

    assert seeded_by(seed) == Seeded(kind="notification", id=line_id)


def test_a_thread_somebody_else_started_names_nothing():
    for root in (
        None,
        "",
        "<CAF=abc123@mail.gmail.com>",
        follow_up_seed_id(_surface()),
        "<lemma-conversation-not-a-uuid@ops.lemma.work>",
    ):
        assert seeded_by(root) is None


def test_the_next_email_names_the_one_before_it():
    """Gmail threads a message only on a reference to one it holds, with the
    same subject: so the next email answers the last one's Message-ID."""
    surface, conversation_id = _surface(), uuid4()
    seed = conversation_thread_seed_id(conversation_id=conversation_id, surface=surface)

    event = ParsedInboundSurfaceEvent.model_validate(
        next_in_thread(
            surface=surface,
            conversation_id=conversation_id,
            recipient_email="Asha@Example.com",
            previous=SentEmail(message_id="<m-1@resend.dev>", subject="Morning brief"),
            subject="ignored once the last email names its own",
        )
    )

    target = event.reply_target
    assert target["recipient_email"] == "asha@example.com"
    assert target["in_reply_to"] == "<m-1@resend.dev>"
    assert target["references"] == [seed, "<m-1@resend.dev>"]
    assert target["subject"] == "Morning brief"
    # Its root is still the conversation's, as the reply's will be.
    assert event.external_thread_id == seed


def test_without_the_last_message_id_the_seed_and_subject_still_go():
    """A key restricted to sending cannot look the last email up: the next one
    still carries the conversation's seed and the subject."""
    surface, conversation_id = _surface(), uuid4()

    target = ParsedInboundSurfaceEvent.model_validate(
        next_in_thread(
            surface=surface,
            conversation_id=conversation_id,
            recipient_email="asha@example.com",
            previous=None,
            subject="Morning brief",
        )
    ).reply_target

    assert target["in_reply_to"] is None
    assert target["references"] == [
        conversation_thread_seed_id(conversation_id=conversation_id, surface=surface)
    ]
    assert target["subject"] == "Morning brief"
