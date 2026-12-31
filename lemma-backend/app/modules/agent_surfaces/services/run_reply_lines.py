"""A finished run's answer, as the agent's line at the place it was asked.

The answer is posted first -- the agent's line in the channel the place
belongs to, said for the person the conversation answers -- with a delivery to
that place, which ``channel_deliveries`` sends. One outbound path: the line is
the record, the delivery row is the only idempotency record of the send, and
the platform's id for the message lands on it.

A run is one line however often this runs: the line's client id is the run,
and its delivery is unique per (line, place). A failed run's line is its
failure notice, which the send offers a retry for. A web chat shows its
answers itself, so its delivery is ``SENT`` here and nothing is sent.

An answer the run gave before the person said more (``domain/steered_answers``
in the agent module) is a line of its own, posted first, named by the run and
its place among them -- so they arrive in the order they were given.

No network: written in the FAST item that answers every run
(``agent.channel_reply``, through ``contracts.egress.post_answer_at_place``).
"""

from __future__ import annotations

from uuid import UUID

from pydantic import ValidationError

from app.core.authorization.delegation import (
    DEFAULT_RESPONDER_NAME,
    effective_agent_id,
)
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.log.log import get_logger
from app.modules.agent.contracts import channels as agent_conversations
from app.modules.agent.contracts.run_failures import user_safe_stored_reason
from app.modules.agent.contracts.channel_replies import (
    RunReplyMaterial,
    answer_line_client_id,
    earlier_answer_client_id,
)
from app.modules.agent_surfaces.domain.entities import ParsedInboundSurfaceEvent
from app.modules.agent_surfaces.platforms.rendering import sanitize_user_visible_text
from app.modules.agent_surfaces.services.channel_lines import (
    WEB,
    answered_for,
    shown_on_web,
)
from app.modules.agent_surfaces.services.progress_events import failure_notice
from app.modules.channels.contracts import (
    ChannelMessage,
    ChannelNotFound,
    NewLine,
    Sender,
    post,
)
from app.modules.channels.contracts.placement import answer_placement, placement_at
from app.modules.channels.contracts.places import ReplyAddress

logger = get_logger(__name__)

#: What a person reads when the run wrote only reasoning and no answer.
ALL_REASONING_REPLY = (
    "I thought that through but never wrote the answer. "
    "Ask me again and I'll give it another go."
)


def answer_text(material: RunReplyMaterial, *, platform: str) -> str | None:
    """What the run's line says: its answer, or -- failed -- why and what next."""
    if material.status == "FAILED":
        return failure_notice(user_safe_stored_reason(material.error), platform)
    if not material.answer:
        return None
    # Never reasoning tokens as a message. An answer that was nothing else is
    # said to have been, rather than met with silence.
    return sanitize_user_visible_text(material.answer) or ALL_REASONING_REPLY


async def post_unplaced_reply(
    uow: SqlAlchemyUnitOfWork,
    *,
    run_id: UUID,
    conversation_id: UUID,
    material: RunReplyMaterial,
    gone_source_id: UUID | None,
) -> ChannelMessage | None:
    """The run's answer as a line in its conversation's channel, sent nowhere.

    For a run whose place went while it worked -- the source it was asked at,
    or the one the line it answers was heard at, was removed. The answer must
    not go to wherever else the person last wrote, and must not vanish
    either: it is on the timeline, where a member reads it. The same line as
    a placed answer would be (``run:{run}``), so a retry is one.
    """
    logger.warning(
        "agent_surfaces.reply_for_run.asked_place_gone.degraded",
        run_id=str(run_id),
        conversation_id=str(conversation_id),
        source_id=str(gone_source_id) if gone_source_id else None,
    )
    channel_id = await agent_conversations.channel_of_conversation(uow, conversation_id)
    conversation = await agent_conversations.surface_conversation(uow, conversation_id)
    said = _said_by_the_run(run_id, material, platform=WEB)
    if channel_id is None or conversation is None or not said:
        return None
    agent_id = effective_agent_id(conversation.agent_id, pod_id=conversation.pod_id)
    sender = Sender.agent(
        agent_id,
        on_behalf_of=answered_for(conversation.audience, conversation.user_id),
        display_name=await _agent_name(uow, agent_id),
    )
    line: ChannelMessage | None = None
    try:
        for client_message_id, one, _ in said:
            line = await post(
                uow,
                channel_id=channel_id,
                line=NewLine(
                    sender=sender,
                    text=one,
                    client_message_id=client_message_id,
                    conversation_id=conversation_id,
                    agent_run_id=run_id,
                ),
            )
    except ChannelNotFound:
        # The channel went with the place: there is nowhere left to show it.
        return None
    return line


async def post_run_reply(
    uow: SqlAlchemyUnitOfWork,
    *,
    run_id: UUID,
    conversation_id: UUID,
    address: ReplyAddress,
    material: RunReplyMaterial,
    answering: ChannelMessage | None = None,
) -> ChannelMessage | None:
    """Post the run's answer at ``address`` and plan its delivery there.

    ``answering``: the heard line it answers, which places it -- in that
    line's thread, pointing at it (``channels.contracts.placement``) -- and
    which its delivery answers in place. Without one, it is placed by what
    the place last heard of the conversation."""
    source = address.source
    # The place's platform, not a missing surface: a place whose bot was
    # removed has no surface either, and its answer is not shown anywhere --
    # its delivery says so (``channel_deliveries``).
    web = source.platform == WEB
    if web and material.status == "FAILED":
        # The web chat says a run failed on its own page.
        return None
    said = _said_by_the_run(run_id, material, platform=source.platform)
    conversation = await agent_conversations.surface_conversation(uow, conversation_id)
    if conversation is None or not said:
        return None
    event = _answered_event(address)
    sender = await agent_sender(uow, conversation)
    placement = (
        await answer_placement(uow, answering, source=source)
        if answering is not None and answering.source_id == source.id
        else await placement_at(uow, address)
    )
    line: ChannelMessage | None = None
    for client_message_id, one, is_notice in said:
        line = await post(
            uow,
            channel_id=source.channel_id,
            line=NewLine(
                sender=sender,
                text=one,
                target_source_id=source.id,
                client_message_id=client_message_id,
                conversation_id=conversation_id,
                agent_run_id=run_id,
                # The thread it goes to, so the place knows the agent is in it
                # -- and a Slack or Teams thread is a thread here too.
                external_thread_id=event.external_thread_id if event else None,
                thread_root_id=placement.thread_root_id,
                # What its delivery answers in place (``place_aim``).
                reply_to_id=placement.reply_to_id,
            ),
            deliver_to=[source.id],
            is_notice=is_notice,
        )
        if line is not None and web:
            await shown_on_web(uow, line, source)
    return line


def _said_by_the_run(
    run_id: UUID, material: RunReplyMaterial, *, platform: str
) -> list[tuple[str, str, bool]]:
    """``(line id, text, whether it only says the run failed)``, in order."""
    earlier = [
        said for said in map(sanitize_user_visible_text, material.earlier) if said
    ]
    lines = [
        (earlier_answer_client_id(run_id, number), one, False)
        for number, one in enumerate(earlier, start=1)
    ]
    text = answer_text(material, platform=platform)
    if text is not None:
        lines.append((answer_line_client_id(run_id), text, material.status == "FAILED"))
    return lines


def _answered_event(address: ReplyAddress) -> ParsedInboundSurfaceEvent | None:
    if not address.ref:
        return None
    try:
        return ParsedInboundSurfaceEvent.model_validate(address.ref)
    except ValidationError:
        return None


async def agent_sender(
    uow: SqlAlchemyUnitOfWork, conversation: agent_conversations.SurfaceConversation
) -> Sender:
    """Who a line said in ``conversation`` is from: its agent, for the person
    the conversation answers, under the name it goes out with."""
    agent_id = effective_agent_id(conversation.agent_id, pod_id=conversation.pod_id)
    return Sender.agent(
        agent_id,
        on_behalf_of=answered_for(conversation.audience, conversation.user_id),
        display_name=await _agent_name(uow, agent_id),
    )


async def _agent_name(uow: SqlAlchemyUnitOfWork, agent_id: UUID) -> str:
    """The name the answer goes out under: the pod's own agent has the
    product's responder name, not its internal one."""
    agent = await agent_conversations.surface_agent_identity(uow, agent_id)
    if agent is None or agent.is_pod_default:
        return DEFAULT_RESPONDER_NAME
    return agent.name


__all__ = [
    "ALL_REASONING_REPLY",
    "agent_sender",
    "answer_text",
    "post_run_reply",
    "post_unplaced_reply",
]
