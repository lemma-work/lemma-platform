"""A member's email belongs to the conversation that sent it.

Reported: a morning brief arrived by email, the reply "add this to draft" was
answered "On it -- give me a minute" in the same thread, and the next message
arrived in a new one. Every email a conversation sends a member carries that
conversation's seed, so a reply continues it -- with that conversation's own
agent -- and a new email from them starts a new conversation. Never one of
somebody else's: a forwarded email carries the same root. A contact's email,
and every chat platform, keep one conversation per person
(``test_conversation_binder``).
"""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import UUID, uuid4

from app.modules.agent.contracts import channels as agent_conversations
from app.modules.agent.contracts import email_threads
from app.modules.agent_surfaces.domain.entities import (
    ConversationType,
    ParsedInboundSurfaceEvent,
    ResolvedSurfaceUser,
)
from app.modules.agent_surfaces.services.cold_email_thread import (
    conversation_thread_seed_id,
)
from app.modules.agent_surfaces.services.conversation_binder import ConversationBinder
from app.modules.agent_surfaces.services.surface_route_types import (
    ResolvedSurfaceRoute,
)
from app.modules.agent_surfaces.tests.unit.surface_doubles import (
    _conversation,
    _resend_surface,
    build_doubles,
    conversation_operations,  # noqa: F401  (autouse fixture)
    surface_conversation,
)
from app.modules.channels.contracts import SourceKind
from app.modules.test_support.channel_seats_double import InMemoryChannelSeats

ADDRESS = "asha@example.com"


def _route(surface, *, agent_id: UUID | None = None) -> ResolvedSurfaceRoute:
    return ResolvedSurfaceRoute(
        pod_id=surface.pod_id,
        agent_id=agent_id or surface.agent_id,
        agent_name="Surface Agent",
        agent_display_name="Surface Agent",
        conversation_kind="EMAIL",
        route_key="email",
    )


def _email(*, root: str, message_id: str, subject: str = "Re: Morning brief"):
    """An email from the member to the pod, one to one."""
    return ParsedInboundSurfaceEvent(
        platform="RESEND",
        conversation_type=ConversationType.EXTERNAL_DM,
        external_channel_id="agent.pod@ops.test",
        external_thread_id=root,
        external_message_id=message_id,
        sender_external_user_id=ADDRESS,
        sender_email=ADDRESS,
        message_text="add this to draft",
        is_dm=True,
        metadata={"subject": subject},
        reply_target={
            "recipient_email": ADDRESS,
            "subject": subject,
            "in_reply_to": message_id,
            "references": [root, message_id],
        },
    )


def _binder(surface) -> tuple[ConversationBinder, InMemoryChannelSeats]:
    doubles = build_doubles(adapter=AsyncMock(), surfaces=[surface])
    return (
        ConversationBinder(
            uow=doubles.uow,
            surface_repository=doubles.surface_repository,
            seats=doubles.seats,
        ),
        doubles.seats,
    )


def _member(user_id: UUID) -> ResolvedSurfaceUser:
    return ResolvedSurfaceUser(internal_user_id=user_id, external_user_id=ADDRESS)


def _known(*conversations: agent_conversations.SurfaceConversation) -> None:
    """These conversations exist, as the published lookup finds them."""
    by_id = {conversation.id: conversation for conversation in conversations}

    async def lookup(_uow, conversation_id):
        return by_id.get(conversation_id)

    agent_conversations.surface_conversation.side_effect = lookup


async def test_a_reply_to_a_conversations_email_continues_that_conversation():
    surface = _resend_surface()
    user_id = uuid4()
    brief = surface_conversation(
        user_id=user_id, pod_id=surface.pod_id, agent_id=surface.agent_id
    )
    _known(brief)
    binder, _ = _binder(surface)

    bound = await binder.bind_conversation(
        surface=surface,
        parsed=_email(
            root=conversation_thread_seed_id(conversation_id=brief.id, surface=surface),
            message_id="<reply-1@example.com>",
        ),
        resolved_user=_member(user_id),
        route=_route(surface),
    )

    assert bound.conversation_id == brief.id
    assert bound.created_title is None
    assert bound.route is None
    agent_conversations.open_surface_conversation.assert_not_awaited()


async def test_a_reply_continues_with_the_agent_whose_conversation_it_is():
    """A scheduled run's brief is its agent's conversation: the reply, routed
    to the inbox's agent, is still answered by the one that wrote the brief."""
    surface = _resend_surface()
    user_id, briefer = uuid4(), uuid4()
    brief = surface_conversation(
        user_id=user_id, pod_id=surface.pod_id, agent_id=briefer
    )
    binder, _ = _binder(surface)
    _known(brief)
    agent_conversations.surface_agent_identity.return_value = (
        agent_conversations.SurfaceAgentIdentity(
            id=briefer, name="briefer", is_pod_default=False, icon_url=None
        )
    )

    bound = await binder.bind_conversation(
        surface=surface,
        parsed=_email(
            root=conversation_thread_seed_id(conversation_id=brief.id, surface=surface),
            message_id="<reply-1@example.com>",
        ),
        resolved_user=_member(user_id),
        route=_route(surface),
    )

    assert bound.conversation_id == brief.id
    assert bound.route is not None
    assert (bound.route.agent_id, bound.route.agent_name) == (briefer, "briefer")


async def test_a_forwarded_email_never_continues_somebody_elses_conversation():
    surface = _resend_surface()
    owner, sender = uuid4(), uuid4()
    brief = surface_conversation(
        user_id=owner, pod_id=surface.pod_id, agent_id=surface.agent_id
    )
    _known(brief)
    opened = _conversation(surface, sender)
    agent_conversations.open_surface_conversation.return_value = opened
    binder, _ = _binder(surface)

    bound = await binder.bind_conversation(
        surface=surface,
        parsed=_email(
            root=conversation_thread_seed_id(conversation_id=brief.id, surface=surface),
            message_id="<fwd-1@example.com>",
        ),
        resolved_user=_member(sender),
        route=_route(surface),
    )

    assert bound.conversation_id == opened.id


async def test_a_new_email_is_a_new_conversation_beside_the_old_ones():
    """They already have an email conversation with the agent: a new email,
    about something else, does not join it."""
    surface = _resend_surface()
    user_id = uuid4()
    binder, seats = _binder(surface)
    earlier = uuid4()
    channel_id = await seats.direct_channel(pod_id=surface.pod_id, user_id=user_id)
    seats.seat(
        earlier,
        channel_id=channel_id,
        platform="RESEND",
        pod_id=surface.pod_id,
        agent_id=surface.agent_id,
        person=user_id,
    )
    opened = _conversation(surface, user_id)
    agent_conversations.open_surface_conversation.return_value = opened

    bound = await binder.bind_conversation(
        surface=surface,
        parsed=_email(
            root="<new-1@example.com>",
            message_id="<new-1@example.com>",
            subject="Invoice for March",
        ),
        resolved_user=_member(user_id),
        route=_route(surface),
    )

    assert bound.conversation_id == opened.id
    kwargs = agent_conversations.open_surface_conversation.await_args.kwargs
    # Named for what the thread is about.
    assert kwargs["title"] == "Invoice for March"
    [place] = seats.sources.values()
    assert place.kind is SourceKind.PERSON
    assert kwargs["channel_id"] == place.channel_id


async def test_a_reply_in_a_thread_they_started_stays_in_its_conversation():
    surface = _resend_surface()
    user_id = uuid4()
    binder, seats = _binder(surface)
    theirs = surface_conversation(
        user_id=user_id, pod_id=surface.pod_id, agent_id=surface.agent_id
    )
    _known(theirs)
    root = "<first-1@example.com>"
    first = await binder.bind_conversation(
        surface=surface,
        parsed=_email(root=root, message_id=root, subject="Invoice"),
        resolved_user=_member(user_id),
        route=_route(surface),
    )
    [place] = seats.sources.values()
    # The first email's line, taken up by the conversation it opened.
    seats.answer(
        theirs.id,
        place,
        {"sender_external_user_id": ADDRESS, "external_thread_id": root},
    )
    agent_conversations.open_surface_conversation.reset_mock()

    again = await binder.bind_conversation(
        surface=surface,
        parsed=_email(root=root, message_id="<second-2@example.com>"),
        resolved_user=_member(user_id),
        route=_route(surface),
    )

    assert first.conversation_id is not None
    assert again.conversation_id == theirs.id
    agent_conversations.open_surface_conversation.assert_not_awaited()


async def test_a_new_thread_is_opened_under_a_lock_on_the_thread():
    """Two emails starting one thread open one conversation: no unique index
    holds a member's email, so the lock on the thread is what does."""
    surface = _resend_surface()
    user_id = uuid4()
    agent_conversations.open_surface_conversation.return_value = _conversation(
        surface, user_id
    )
    binder, seats = _binder(surface)
    locked: list[dict] = []
    lock = seats.lock_person

    async def locking(**kwargs):
        locked.append(kwargs)
        await lock(**kwargs)

    seats.lock_person = locking  # type: ignore[method-assign]

    await binder.bind_conversation(
        surface=surface,
        parsed=_email(root="<new-1@example.com>", message_id="<new-1@example.com>"),
        resolved_user=_member(user_id),
        route=_route(surface),
    )

    [taken] = locked
    assert taken["thread"] == "<new-1@example.com>"
    assert taken["person_id"] == user_id
    # Recorded on the conversation as it opens, before the email is a line.
    kwargs = agent_conversations.open_surface_conversation.await_args.kwargs
    assert kwargs["metadata"] == {"email_thread": "<new-1@example.com>"}


async def test_an_email_racing_the_first_of_its_thread_continues_what_it_opened():
    """The first email of a thread opened its conversation and committed, but
    is not a line yet: the second, waiting on the thread's lock, finds the
    conversation by the thread it recorded rather than opening another."""
    surface = _resend_surface()
    user_id = uuid4()
    binder, _ = _binder(surface)
    racing = uuid4()
    email_threads.conversation_opened_for_thread.return_value = racing

    bound = await binder.bind_conversation(
        surface=surface,
        parsed=_email(root="<new-1@example.com>", message_id="<new-2@example.com>"),
        resolved_user=_member(user_id),
        route=_route(surface),
    )

    assert bound.conversation_id == racing
    agent_conversations.open_surface_conversation.assert_not_awaited()
    asked = email_threads.conversation_opened_for_thread.await_args.kwargs
    assert (asked["agent_id"], asked["thread"]) == (
        surface.agent_id,
        "<new-1@example.com>",
    )


async def test_a_reply_to_an_agent_they_may_not_run_opens_a_new_conversation():
    """The thread's conversation is another agent's, which they may no longer
    run: the inbox's agent answers, in a conversation of its own -- never
    handed the other agent's under the lock."""
    surface = _resend_surface()
    user_id = uuid4()
    binder, seats = _binder(surface)
    root = "<first-1@example.com>"
    gone = surface_conversation(
        user_id=user_id, pod_id=surface.pod_id, agent_id=uuid4()
    )
    _known(gone)
    await binder.bind_conversation(
        surface=surface,
        parsed=_email(root=root, message_id=root),
        resolved_user=_member(user_id),
        route=_route(surface),
    )
    [place] = seats.sources.values()
    seats.answer(
        gone.id, place, {"sender_external_user_id": ADDRESS, "external_thread_id": root}
    )
    opened = _conversation(surface, user_id)
    agent_conversations.open_surface_conversation.return_value = opened
    # That agent is gone.
    agent_conversations.surface_agent_identity.return_value = None

    bound = await binder.bind_conversation(
        surface=surface,
        parsed=_email(root=root, message_id="<second-2@example.com>"),
        resolved_user=_member(user_id),
        route=_route(surface),
    )

    assert bound.conversation_id == opened.id
    assert bound.route is None


async def test_a_contacts_email_keeps_one_conversation_per_contact():
    """Unchanged for people outside the pod: their email to the inbox is the
    one conversation they have there, found by who they are, whatever the
    thread -- so the lock is on them, not on a thread."""
    surface = _resend_surface()
    keeper, contact_id = uuid4(), uuid4()
    binder, seats = _binder(surface)
    agent_conversations.open_surface_conversation.return_value = _conversation(
        surface, keeper
    )
    locked: list[dict] = []
    lock = seats.lock_person

    async def locking(**kwargs):
        locked.append(kwargs)
        await lock(**kwargs)

    seats.lock_person = locking  # type: ignore[method-assign]

    await binder.bind_conversation(
        surface=surface,
        parsed=_email(root="<a-1@example.com>", message_id="<a-1@example.com>"),
        resolved_user=_member(keeper),
        route=_route(surface),
        contact_id=contact_id,
    )

    [taken] = locked
    assert taken["person_id"] == contact_id
    assert taken.get("thread") is None
