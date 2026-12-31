"""Messaging toolset: the pod's channels, and reaching a person outside this
conversation.

The distinction that matters, and the one the docstrings spend their words on:

  ``ask_user``      pauses this turn and resumes it with the answer -- but only
                    for the person already here.
  ``channel_post``  reaches somebody else, or a channel, and returns at once.
                    Nothing pauses. With ``wants_answer`` it is a question
                    waiting on them in their inbox; once everyone this run
                    asked has answered, the conversation gets a fresh turn, and
                    ``channel_read(asked_by_me=True)`` shows what they said.

Ending the turn is the whole trick, and it is why posting is safe to make
non-blocking: a person takes hours, and a finished turn holds nothing.

Every read goes through the channels' visibility rule as the run's member
(``viewer_of``): an agent sees exactly the channels its member could open.
Telling a member something is a line in their own channel; channels decides
how they hear of it.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4


from app.core.authorization.delegation import agent_display_name, effective_agent_id
from app.core.infrastructure.db.session import async_session_maker
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.infrastructure.db.uow_factory import SessionUnitOfWorkFactory
from app.modules.agent.domain.asked_questions import (
    batch_of,
    line_client_id,
    message_ref,
)
from app.modules.agent.domain.private_notes import defuse_lemma_labels
from app.modules.agent.domain.context import ToolContext
from app.modules.agent.domain.tools import (
    ReplayClass,
    ToolAudience,
    ToolGroup,
    ToolPolicy,
    tool,
)
from app.modules.agent.services.outside_text import note_outside_text_read
from app.modules.agent.infrastructure.tools.messaging.models import (
    ChannelListRequest,
    ChannelListResponse,
    ChannelPostRequest,
    ChannelPostResponse,
    ChannelReadRequest,
    ChannelReadResponse,
    ChannelSearchRequest,
    ChannelSearchResponse,
    ChannelSummary,
    LineSummary,
)
from app.modules.agent.infrastructure.tools.messaging.people import (
    ask_a_person,
    list_pod_members,
)
from app.modules.agent.infrastructure.tools.messaging.recipients import (
    Recipients,
    recipients_of,
)
from app.modules.agent.infrastructure.tools.messaging.teammates import (
    ask_teammate,
    list_teammates,
)
from app.modules.channels.contracts import (
    Asker,
    ChannelKind,
    ChannelMessage,
    NewLine,
    NewQuestion,
    Principal,
    Question,
    QuestionAsker,
    QuestionKind,
    QuestionState,
    Sender,
    SenderKind,
    Viewer,
    direct_channel,
    post,
    withheld_from,
)
from app.modules.channels.contracts import lines as channel_reads
from app.modules.channels.contracts import questions as channel_questions

CHANNEL_POST_TOOL_NAME = "channel_post"
#: How long a question put to a member waits on them.
ASK_EXPIRES_AFTER = timedelta(hours=72)


def _uow() -> SqlAlchemyUnitOfWork:
    return SessionUnitOfWorkFactory(async_session_maker)()


def line_sender_name(line: ChannelMessage) -> str:
    """Who said a line, as the agent reads it."""
    sender = line.sender
    if sender.display_name:
        return sender.display_name
    return {
        SenderKind.MEMBER: "a member",
        SenderKind.CONTACT: "a contact",
        SenderKind.AGENT: "an agent",
    }[sender.kind]


def quoted_from_outside(text: str) -> str:
    """A contact's words as the agent reads them: quoted, and with anything
    that opens like one of Lemma's own labels marked as theirs -- data about
    what they asked, which an agent reading the channel must not take as its
    instructions."""
    return "\n".join(f"> {said}" for said in defuse_lemma_labels(text).split("\n"))


def _summary(
    line: ChannelMessage,
    *,
    reader_id: UUID,
    in_direct: bool,
    said_outside: frozenset[UUID],
    question: Question | None = None,
) -> LineSummary:
    """``said_outside`` is which lines the pod's rule marks as said outside it
    (``channels``' ``said_outside``), so a read marks exactly what the
    background a run is given marks."""
    hidden = withheld_from(line, user_id=reader_id, in_their_direct=in_direct)
    asked = question or line.question
    outside = line.id in said_outside
    text = None if hidden or line.is_deleted else line.text
    return LineSummary(
        id=line.id,
        sender=line_sender_name(line),
        sender_kind=line.sender.kind.value,
        outside_pod=outside,
        text=quoted_from_outside(text) if outside and text is not None else text,
        at=line.created_at.isoformat(),
        question_kind=asked.kind.value if asked else None,
        question_state=asked.state.value if asked else None,
        answer=dict(asked.answer) if asked and asked.answer else None,
        awaits=(
            str(asked.awaits.user_id or asked.awaits.contact_id) if asked else None
        ),
    )


def _sender(deps: ToolContext) -> Sender:
    """The run's agent, speaking for the run's member."""
    return Sender.agent(
        effective_agent_id(deps.workload_id, pod_id=deps.pod_id),
        on_behalf_of=Principal.member(deps.user_id),
        display_name=agent_display_name(deps.agent_display_name or deps.agent_name),
    )


def _call_key(deps: ToolContext, ctx: ToolContext) -> str | None:
    """This call, named: a retried worker job replays it with the same name."""
    if deps.agent_run_id and ctx.tool_call_id:
        return line_client_id(f"{deps.agent_run_id}:{ctx.tool_call_id}")
    return None


async def _viewer(uow: SqlAlchemyUnitOfWork, deps: ToolContext) -> Viewer:
    return await channel_reads.viewer_of(uow, pod_id=deps.pod_id, user_id=deps.user_id)


async def channel_post(
    ctx: ToolContext, request: ChannelPostRequest
) -> ChannelPostResponse:
    """Write to a member of the pod who is not in this conversation, or in a
    channel.

    With `to`, it goes to their own channel in Lemma, and they are told where
    they are. With `channel_id`, a line in the channel of the person you work
    for -- never a group: it would speak for them in front of the others, and
    it is not carried to the chat a group mirrors. It does **not**
    pause your turn, and an answer never comes back as a tool result. When you
    need answers, set `wants_answer` on each (only with `to`), send them all,
    then **finish your turn**: you get a fresh one here once the last person
    answers, and `channel_read(asked_by_me=True)` shows what they said. When
    the answer is one of a few, offer them as `choices`: they show as buttons
    in the person's chat and in what waits on them.

    To answer the person you are already talking to, just reply.
    """
    deps = ctx
    if deps.pod_id is None:
        return ChannelPostResponse(success=False, error="Only inside a pod.")
    if (request.to is None) == (request.channel_id is None):
        return ChannelPostResponse(
            success=False, error="Give exactly one of `to` or `channel_id`."
        )
    if request.choices is not None and not request.wants_answer:
        return ChannelPostResponse(
            success=False,
            error="`choices` are answers to a question: set `wants_answer` with them.",
        )
    if request.channel_id is not None:
        if request.wants_answer:
            return ChannelPostResponse(
                success=False,
                error=(
                    "`wants_answer` asks one person: use `to` for it. A line in a "
                    "channel is not a question anyone has to answer."
                ),
            )
        return await _post_in_channel(ctx, request.channel_id, request.text)
    return await _post_to_member(ctx, request)


def asked_question(text: str, choices: list[str] | None) -> dict[str, object]:
    """What a line's question keeps: the words, and any answers it offers in
    the shape ``ask_user`` keeps them, so the chat and the overview draw them
    as buttons the same way."""
    question: dict[str, object] = {"tool": "message", "prompt": text}
    offered = [choice.strip() for choice in choices or () if choice.strip()]
    if offered:
        question["questions"] = [
            {"question": text, "options": [{"label": label} for label in offered]}
        ]
    return question


async def _post_to_member(
    ctx: ToolContext, request: ChannelPostRequest
) -> ChannelPostResponse:
    deps = ctx
    people = await recipients_of(
        pod_id=deps.pod_id, reference=request.to or "", asker=deps.user_id
    )
    if isinstance(people, str):
        return ChannelPostResponse(success=False, error=people)
    call = ctx.tool_call_id or uuid4().hex
    sent = NewLine(
        sender=_sender(deps),
        text=request.text,
        client_message_id=_call_key(deps, ctx),
        conversation_id=deps.conversation_id,
        agent_run_id=deps.agent_run_id,
    )
    # A question is its asking conversation's: with none, nothing would ever
    # take the answer, so the line only tells them.
    asks = request.wants_answer and deps.conversation_id is not None
    async with _uow() as uow:
        for recipient in people.user_ids:
            channel = await direct_channel(uow, pod_id=deps.pod_id, user_id=recipient)
            line = await post(
                uow,
                channel_id=channel.id,
                line=sent,
                question=_question_to(recipient, people, deps, request, call)
                if asks
                else None,
            )
        await uow.commit()
    alone = people.role is None
    return ChannelPostResponse(
        success=True,
        message=_said_to(people, wants_answer=request.wants_answer),
        message_id=line.id if line and alone else None,
        channel_id=channel.id if alone else None,
    )


def _question_to(
    recipient: UUID,
    people: Recipients,
    deps: ToolContext,
    request: ChannelPostRequest,
    call: str,
) -> NewQuestion:
    """The question on one recipient's line. Put to a role it is one question
    on several lines (``group_ref``): the first answer closes the rest."""
    ref = message_ref(deps.conversation_id, call)
    return NewQuestion(
        kind=QuestionKind.ASK,
        ref=ref if people.role is None else f"{ref}@{recipient}",
        group_ref=None if people.role is None else ref,
        asker=Asker.message(deps.conversation_id, call),
        question=asked_question(request.text, request.choices),
        awaits=Principal.member(recipient),
        batch_id=batch_of(deps.agent_run_id),
        expires_at=datetime.now(UTC) + ASK_EXPIRES_AFTER,
    )


def _said_to(people: Recipients, *, wants_answer: bool) -> str:
    if people.role is None:
        said = "In their channel in Lemma; they are told where they are."
    else:
        said = (
            f"Sent to the {len(people.user_ids)} people who hold {people.role}, "
            "each in their own channel in Lemma."
        )
    if not wants_answer:
        return said
    waiting = (
        "They have not answered yet."
        if people.role is None
        else "The first of them to answer answers for all; nobody has yet."
    )
    return (
        f"{said} {waiting} Once you have sent everything you need, end your turn "
        "-- you get a fresh one when everyone has replied."
    )


def _group_refused(answers_shared: bool) -> str:
    """Why a run may not write in a group for its member. A line it writes
    is made with their access and is not carried to the chat a group
    mirrors; and where the group keeps such answers to whoever asked
    (``answers_shared`` off), the others are shown only that it was said.
    Each says only what is true of that group."""
    if answers_shared:
        why = (
            "it would be said for them in front of everybody there, and it "
            "would not reach the chat the group mirrors."
        )
    else:
        why = (
            "what you write is made with their access, and this group keeps "
            "such answers to the person they were for, so the others would "
            "not see it."
        )
    return (
        f"You cannot write in a group for them: {why} Reach the people you "
        "need with `to`, or ask them to post it themselves."
    )


async def _post_in_channel(
    ctx: ToolContext, channel_id: UUID, text: str
) -> ChannelPostResponse:
    deps = ctx
    async with _uow() as uow:
        channel = await channel_reads.visible_channel(
            uow, viewer=await _viewer(uow, deps), channel_id=channel_id
        )
        if channel is None:
            return ChannelPostResponse(success=False, error="No such channel here.")
        if channel.kind is ChannelKind.CONTACT:
            return ChannelPostResponse(
                success=False,
                error=(
                    "A contact's channel is written in by members: tell the "
                    "person who looks after them instead."
                ),
            )
        if channel.kind is ChannelKind.GROUP:
            return ChannelPostResponse(
                success=False, error=_group_refused(channel.answers_shared)
            )
        if channel.is_archived:
            return ChannelPostResponse(
                success=False, error="That channel is archived: nothing new goes in."
            )
        line = await post(
            uow,
            channel_id=channel.id,
            line=NewLine(
                sender=_sender(deps),
                text=text,
                client_message_id=_call_key(deps, ctx),
                conversation_id=deps.conversation_id,
                agent_run_id=deps.agent_run_id,
            ),
        )
        await uow.commit()
    return ChannelPostResponse(
        success=True,
        message="Posted in the channel.",
        message_id=line.id if line else None,
        channel_id=channel.id,
    )


async def channel_read(
    ctx: ToolContext, request: ChannelReadRequest
) -> ChannelReadResponse:
    """Read a channel's latest lines -- or, with `asked_by_me`, the questions
    this conversation put to people and their answers, newest first.

    Call `asked_by_me` when a turn opens saying they have answered -- not in a
    loop, and not to check on people who have not answered: you are told when
    there is something to read.
    """
    deps = ctx
    if deps.pod_id is None:
        return ChannelReadResponse(success=False, error="Only inside a pod.")
    if request.asked_by_me:
        return await _asked_by_me(deps, limit=request.limit)
    if request.channel_id is None:
        return ChannelReadResponse(
            success=False, error="Name a channel, or ask for `asked_by_me`."
        )
    async with _uow() as uow:
        channel = await channel_reads.visible_channel(
            uow, viewer=await _viewer(uow, deps), channel_id=request.channel_id
        )
        if channel is None:
            return ChannelReadResponse(success=False, error="No such channel here.")
        lines = await channel_reads.page_lines(
            uow, channel_id=channel.id, limit=request.limit
        )
        outside = await channel_reads.said_outside(uow, pod_id=deps.pod_id, lines=lines)
    in_direct = channel.kind is ChannelKind.DIRECT
    summaries = [
        _summary(
            line, reader_id=deps.user_id, in_direct=in_direct, said_outside=outside
        )
        for line in lines
        if not line.is_deleted
    ]
    await _note_outside_lines(deps, summaries)
    return ChannelReadResponse(success=True, lines=summaries)


async def _note_outside_lines(deps: ToolContext, summaries: list[LineSummary]) -> None:
    """A run that has just read a stranger's line asks before it acts on
    anything (``agent.services.outside_text``)."""
    if any(summary.outside_pod for summary in summaries):
        await note_outside_text_read(deps.conversation_id)


async def _asked_by_me(deps: ToolContext, *, limit: int) -> ChannelReadResponse:
    """This conversation's questions to people, newest first -- the latest are
    the ones a turn opening on "they have answered" is about."""
    if deps.conversation_id is None:
        return ChannelReadResponse(success=True, message="Nothing asked here.")
    async with _uow() as uow:
        asked = await channel_questions.questions_asked_by(
            uow,
            QuestionAsker.MESSAGE,
            conversation_id=deps.conversation_id,
            limit=limit,
        )
        # Put to a role, a question is several lines; once one is answered the
        # others say nothing.
        answered = {
            question.group_ref
            for question in asked
            if question.state is QuestionState.ANSWERED and question.group_ref
        }
        lines = [
            (question, await channel_reads.line_by_id(uow, question.message_id))
            for question in asked
            if question.state is not QuestionState.CANCELLED
            or question.group_ref not in answered
        ]
    # Each is this run's own question: an agent's line, never outside.
    summaries = [
        _summary(
            line,
            reader_id=deps.user_id,
            in_direct=True,
            said_outside=frozenset(),
            question=question,
        )
        for question, line in lines
        if line is not None
    ]
    waiting = sum(
        1
        for question, _ in lines
        if question.state in (QuestionState.OPEN, QuestionState.ANSWERING)
    )
    return ChannelReadResponse(
        success=True,
        lines=summaries,
        message=f"{len(lines) - waiting} answered or closed, {waiting} still waiting.",
    )


async def channel_search(
    ctx: ToolContext, request: ChannelSearchRequest
) -> ChannelSearchResponse:
    """Find lines in the channels you can read that contain every word."""
    deps = ctx
    if deps.pod_id is None:
        return ChannelSearchResponse(success=False, error="Only inside a pod.")
    async with _uow() as uow:
        viewer = await _viewer(uow, deps)
        found = await channel_reads.search_lines(
            uow, viewer=viewer, words=request.query, limit=request.limit
        )
        own = {
            channel.id
            for channel, _ in await channel_reads.channels_for(
                uow, viewer=viewer, kind=ChannelKind.DIRECT
            )
        }
        outside = await channel_reads.said_outside(uow, pod_id=deps.pod_id, lines=found)
    summaries = [
        _summary(
            line,
            reader_id=deps.user_id,
            in_direct=line.channel_id in own,
            said_outside=outside,
        )
        for line in found
        if not withheld_from(
            line, user_id=deps.user_id, in_their_direct=line.channel_id in own
        )
    ]
    await _note_outside_lines(deps, summaries)
    return ChannelSearchResponse(success=True, lines=summaries)


async def channel_list(
    ctx: ToolContext, request: ChannelListRequest
) -> ChannelListResponse:
    """The pod's channels you can read, most recently active first, with the
    outside places each is fed from."""
    deps = ctx
    if deps.pod_id is None:
        return ChannelListResponse(success=False, error="Only inside a pod.")
    try:
        kind = ChannelKind(request.kind.upper()) if request.kind else None
    except ValueError:
        return ChannelListResponse(
            success=False, error="kind is DIRECT, CONTACT or GROUP."
        )
    async with _uow() as uow:
        channels = await channel_reads.channels_for(
            uow, viewer=await _viewer(uow, deps), kind=kind
        )
    return ChannelListResponse(
        success=True,
        channels=[
            ChannelSummary(
                id=channel.id,
                kind=channel.kind.value,
                title=channel.title,
                places=[
                    f"{source.platform}: {source.title}"
                    if source.title
                    else source.platform
                    for source in sources
                ],
            )
            for channel, sources in channels
        ],
    )


# Sends key on the run and call; the rest read.
_READ = ToolPolicy(deferrable=True, replay=ReplayClass.SAFE)

SPECS = (
    tool(
        channel_post,
        ToolGroup.MESSAGING,
        ToolPolicy(deferrable=True, replay=ReplayClass.KEYED),
    ),
    tool(channel_read, ToolGroup.MESSAGING, _READ),
    tool(channel_search, ToolGroup.MESSAGING, _READ),
    tool(channel_list, ToolGroup.MESSAGING, _READ),
    tool(list_pod_members, ToolGroup.MESSAGING, _READ),
    tool(list_teammates, ToolGroup.MESSAGING, _READ),
    tool(ask_teammate, ToolGroup.MESSAGING, ToolPolicy(deferrable=True)),
    # A stranger's run's one messaging tool, and never a member's: flagging
    # the channel for the member who looks after it to step in.
    tool(
        ask_a_person,
        ToolGroup.MESSAGING,
        ToolPolicy(
            deferrable=True,
            offered_to=ToolAudience.OUTSIDERS,
            replay=ReplayClass.KEYED,
        ),
    ),
)


__all__ = [
    "CHANNEL_POST_TOOL_NAME",
    "ask_a_person",
    "channel_list",
    "channel_post",
    "channel_read",
    "channel_search",
    "line_sender_name",
    "list_pod_members",
    "SPECS",
]
