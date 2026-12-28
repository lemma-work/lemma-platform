"""A paused run's question reaches its place once: as the surface's prompt.

A run asked by email that pauses on ``ask_user`` has its prompt -- the
agent's lead-in and the question -- sent into the email thread by the
surface as the run stops. Once the run has ended, the question is also a
line at that email place with a delivery there (``pause_places`` in the
agent module). That delivery is the prompt already sent: recorded with the
prompt's id, which a reply to it names, and nothing sent again. A pause whose
prompt the surface never showed there is sent by its line, so it is there
once either way; and a record that cannot be read leaves it to be tried
again, never guessed either way.

``ChannelDeliveries._to_place`` takes this outcome before any send; the rows
are watched against Postgres in ``agent/tests/e2e``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import fakeredis
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core.config import settings
from app.core.infrastructure.cache.redis_json_cache import RedisJsonCache
from app.modules.agent.infrastructure.tools.user_interaction.models import (
    AskUserOption,
    AskUserQuestion,
    AskUserRequest,
)
from app.modules.agent_surfaces.caches import SHOWN_PROMPTS, surface_caches
from app.modules.agent_surfaces.domain.entities import (
    AgentSurfaceEntity,
    ConversationType,
    ParsedInboundSurfaceEvent,
    SurfaceConfig,
    SurfacePlatform,
)
from app.modules.agent_surfaces.domain.envelope import (
    DeliveryReceipt,
    PartDelivery,
    SurfaceEnvelope,
)
from app.modules.agent_surfaces.services.delivery_outcome import Result
from app.modules.agent_surfaces.services.display_resource_renderer import (
    build_ask_user_render_plan,
)
from app.modules.agent_surfaces.services.egress_delivery import SurfaceDelivery
from app.modules.agent_surfaces.services.run_answer_sends import is_run_answer
from app.modules.agent_surfaces.services.shown_prompts import (
    NOT_KNOWN_YET,
    SHOWN_WHEN_PAUSED,
    is_paused_question,
    remember_prompt_asked_in_words,
    remember_prompt_shown,
    shown_when_paused,
)
from app.modules.agent_surfaces.services.surface_route_types import (
    SurfaceEgressTarget,
)
from app.modules.channels.contracts import (
    Asker,
    ChannelMessage,
    DeliveryReasonCode as Code,
    Principal,
    Question,
    QuestionAsker,
    QuestionKind,
    QuestionState,
    Sender,
    Source,
    SourceKind,
)
from app.modules.test_support.channel_seats_double import InMemoryChannelSeats

pytestmark = pytest.mark.asyncio

MEMBER = uuid4()
PROMPT_ID = "<prompt-1@mail.lemma.work>"


@pytest.fixture(autouse=True)
def prompts_in_redis():
    cache = RedisJsonCache(
        redis_url=settings.redis_url, key_prefix="test:shown-prompt", ttl_seconds=60
    )
    cache._redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    with surface_caches.substituted(SHOWN_PROMPTS, cache):
        yield cache


def _place(platform: str = "RESEND") -> Source:
    return Source(
        id=uuid4(),
        channel_id=uuid4(),
        pod_id=uuid4(),
        account_id=uuid4(),
        surface_id=uuid4(),
        platform=platform,
        kind=SourceKind.PERSON,
        external_user_id="member@example.com",
    )


def _paused_line(
    email: Source, conversation_id: UUID, *, call: str = "call-1"
) -> ChannelMessage:
    """The agent's line asking what its run paused on, at the email place."""
    asker = Asker.tool(conversation_id, call)
    line_id = uuid4()
    return ChannelMessage(
        id=line_id,
        channel_id=email.channel_id,
        pod_id=email.pod_id,
        seq=4,
        sender=Sender.agent(uuid4(), on_behalf_of=Principal.member(MEMBER)),
        text="On it. Which draft should I add this to?",
        created_at=datetime.now(UTC),
        target_source_id=email.id,
        reply_to_id=uuid4(),
        conversation_id=conversation_id,
        agent_run_id=uuid4(),
        question=Question(
            message_id=line_id,
            channel_id=email.channel_id,
            pod_id=email.pod_id,
            ref=f"tool:{conversation_id}:{call}",
            kind=QuestionKind.ASK,
            state=QuestionState.OPEN,
            question={"tool": "ask_user"},
            awaits=Principal.member(MEMBER),
            asker=QuestionAsker.TOOL,
            asked_by=asker,
        ),
    )


class _Mail:
    """An email adapter: one email per envelope, its prompt as words."""

    def __init__(self) -> None:
        self.sent: list[SurfaceEnvelope] = []

    async def deliver(self, *, credentials, event, envelope, metadata):
        self.sent.append(envelope)
        return DeliveryReceipt(
            parts={"text": PartDelivery.NATIVE, "choices": PartDelivery.DEGRADED},
            external_message_id=PROMPT_ID,
        )


def _target(email: Source, conversation_id: UUID, mail: _Mail) -> SurfaceEgressTarget:
    return SurfaceEgressTarget(
        source=email,
        conversation_id=conversation_id,
        agent_id=None,
        surface=AgentSurfaceEntity(
            id=email.surface_id or uuid4(),
            pod_id=email.pod_id,
            agent_id=email.pod_id,
            name="mail",
            surface_type=SurfacePlatform.RESEND,
            config=SurfaceConfig(),
            surface_identity_email="pod@ops.lemma.work",
        ),
        pod_id=email.pod_id,
        adapter=mail,  # type: ignore[arg-type]
        event=ParsedInboundSurfaceEvent(
            platform="RESEND",
            conversation_type=ConversationType.EXTERNAL_DM,
            external_channel_id="member@example.com",
            external_thread_id="<asked-1@example.com>",
            external_message_id="<asked-1@example.com>",
            sender_external_user_id="member@example.com",
            message_text="",
            is_dm=True,
        ),
        credentials=SimpleNamespace(),  # type: ignore[arg-type]
        conversation_user_id=MEMBER,
    )


async def _the_surface_asks(email: Source, conversation_id: UUID, mail: _Mail) -> None:
    """What ``send_questions_for_conversation`` hands the platform as the run
    stops: the lead-in and the question, as one email."""
    delivery = SurfaceDelivery(
        uow=SimpleNamespace(session=object()),
        surface_repository=SimpleNamespace(),  # type: ignore[arg-type]
        adapter_registry=SimpleNamespace(),  # type: ignore[arg-type]
        credential_resolver=SimpleNamespace(),  # type: ignore[arg-type]
        seats=InMemoryChannelSeats(),
    )
    plan = build_ask_user_render_plan(
        request=AskUserRequest(
            questions=[
                AskUserQuestion(
                    question="Which draft?",
                    header="draft",
                    options=[AskUserOption(label="Monday"), AskUserOption(label="New")],
                )
            ]
        ),
        conversation_id=conversation_id,
        tool_call_id="call-1",
    )
    receipt = await delivery.deliver_envelope_receipt(
        _target(email, conversation_id, mail),
        envelope=SurfaceEnvelope(text="On it.", choices=plan),
        metadata={},
        conversation_id=conversation_id,
    )
    assert receipt is not None


async def test_a_pause_asked_by_email_is_one_email_and_its_line_is_that_email():
    email, conversation_id, mail = _place(), uuid4(), _Mail()
    await _the_surface_asks(email, conversation_id, mail)

    line = _paused_line(email, conversation_id)
    outcome = await shown_when_paused(line, email)

    assert len(mail.sent) == 1, "the prompt is the one email"
    assert outcome is not None
    assert outcome.result is Result.SENT
    assert outcome.platform == "RESEND"
    # What a reply to the prompt names, so it finds the line it answers.
    assert outcome.external_message_id == PROMPT_ID
    assert outcome.reason == SHOWN_WHEN_PAUSED


async def test_a_paused_question_is_no_run_answer():
    """Sent, it carries none of the run's files and closes no stream."""
    email = _place()
    line = _paused_line(email, uuid4())

    assert is_paused_question(line) is True
    assert is_run_answer(line) is False
    assert is_run_answer(line.model_copy(update={"question": None})) is True


async def test_a_pause_the_surface_never_showed_there_is_sent_by_its_line():
    """The second pause of one step -- a WAITING event renders only the first
    -- or a prompt shown at another place: its line goes itself, once."""
    email, conversation_id = _place(), uuid4()
    await remember_prompt_shown(
        f"{conversation_id}|call-1", source_id=email.id, external_message_id=PROMPT_ID
    )

    second = _paused_line(email, conversation_id, call="call-2")
    elsewhere = _place("WHATSAPP")
    first_elsewhere = _paused_line(elsewhere, conversation_id).model_copy(
        update={"target_source_id": elsewhere.id}
    )

    assert await shown_when_paused(second, email) is None
    assert await shown_when_paused(first_elsewhere, elsewhere) is None


async def test_a_prompt_asked_again_in_plain_words_is_the_lines_delivery():
    """Its buttons reached nobody, so it was asked in words at the run's
    place: shown all the same, and a native prompt's id is never lost."""
    email, conversation_id = _place(), uuid4()
    worded = _paused_line(email, conversation_id, call="call-1")
    await remember_prompt_asked_in_words(f"{conversation_id}|call-1")

    outcome = await shown_when_paused(worded, email)
    assert outcome is not None and outcome.result is Result.SENT
    assert outcome.external_message_id is None

    native = _paused_line(email, conversation_id, call="call-2")
    await remember_prompt_shown(
        f"{conversation_id}|call-2", source_id=email.id, external_message_id=PROMPT_ID
    )
    await remember_prompt_asked_in_words(f"{conversation_id}|call-2")
    outcome = await shown_when_paused(native, email)
    assert outcome is not None and outcome.external_message_id == PROMPT_ID


async def test_a_record_that_cannot_be_read_is_tried_again_not_guessed(
    prompts_in_redis,
):
    """While the record cannot be read, whether the surface showed the prompt
    is unknown: the delivery is tried again on its backoff -- never closed as
    shown, so a prompt that never arrived is not lost, nor sent, so one that
    did is not repeated. Once the record reads, it is whichever it was."""

    class _Down:
        async def get(self, *_args, **_kwargs):
            raise RedisConnectionError("down")

    email, conversation_id = _place(), uuid4()
    shown = _paused_line(email, conversation_id, call="call-1")
    never = _paused_line(email, conversation_id, call="call-2")
    await remember_prompt_shown(
        f"{conversation_id}|call-1", source_id=email.id, external_message_id=PROMPT_ID
    )
    working, prompts_in_redis._redis = prompts_in_redis._redis, _Down()

    for line in (shown, never):
        outcome = await shown_when_paused(line, email)
        assert outcome is not None and outcome.result is Result.FAILED
        assert outcome.code is Code.TRANSIENT, "retried on its backoff"
        assert outcome.reason == NOT_KNOWN_YET

    prompts_in_redis._redis = working
    outcome = await shown_when_paused(shown, email)
    assert outcome is not None and outcome.result is Result.SENT
    assert outcome.external_message_id == PROMPT_ID
    assert await shown_when_paused(never, email) is None, "sent by its line"


async def test_a_line_asking_nothing_is_sent_as_it_is():
    email = _place()
    answer = _paused_line(email, uuid4()).model_copy(update={"question": None})

    assert is_paused_question(answer) is False
    assert await shown_when_paused(answer, email) is None
