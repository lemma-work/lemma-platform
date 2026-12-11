"""A paused run's question reaches the person once, where they asked.

A member emails the agent; the run pauses on ``request_approval``. The
surface sends the prompt into that email thread as the run stops. Once the
run has ended, the pause is also a line waiting on the member
(``sync_pause_questions``). That line used to have no place, and a question
waiting on a member is always pushed -- by email, as a new chain -- so the
member got the approval twice. Now the line is the prompt: at the email
place, in reply to the email the run answers, with one delivery there that
records the prompt's id and sends nothing, and no push.

A run asked nowhere still has its question pushed, exactly once
(``channels/tests/e2e/test_delivery_producers_e2e.py``).

Against Postgres and Redis, through the Resend parser, the real harness with
a scripted model, and the fake Resend server.
"""

from __future__ import annotations

from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.infrastructure.db.session import async_session_maker
from app.core.infrastructure.db.uow_factory import create_uow_from_session_maker
from app.modules.agent.services.pause_questions import sync_pause_questions, tool_ref
from app.modules.agent_surfaces.domain.ingress_request import (
    SurfacePlatformWebhookIngress,
)
from app.modules.agent_surfaces.infrastructure.models import AgentSurface
from app.modules.agent_surfaces.services.shown_prompts import SHOWN_WHEN_PAUSED
from app.modules.agent_surfaces.tests.e2e.helpers import (
    _create_agent_surface,
    _ensure_connector_account,
    _resend_payload,
)
from app.modules.agent_surfaces.tests.e2e.mock_infrastructure import (
    wait_for_messages,
)
from app.modules.agent_surfaces.tests.e2e.scripted_llm import (
    process_ingress_and_run_scripted,
    script_request_approval,
    script_text,
)
from app.modules.agent_surfaces.tests.e2e.surface_work_support import (
    clean_surface_work,  # noqa: F401  (fixture)
    deliveries_of_line,
    send_deliveries,
)
from app.modules.channels.contracts import DeliveryStatus, QuestionAsker
from app.modules.channels.contracts import questions as channel_questions
from app.modules.channels.contracts.lines import line_by_id
from app.modules.connectors.domain.connector import AuthProvider

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.drives_work,
    pytest.mark.usefixtures("clean_surface_work"),
]

_CALL = "call_pause_asked_once_1"
_ASKED = "Add this to the draft, please."


async def _emailed_agent(client: AsyncClient, db_session, pod_id, user, fake_resend):
    """An agent that may ask for approval, reached by email; its address."""
    account = await _ensure_connector_account(
        db_session,
        user_id=user["id"],
        connector_id="resend",
        credentials={"api_key": "resend-token", "api_base_url": fake_resend.api_base},
        email="assistant@resend.test",
        provider=AuthProvider.LEMMA,
    )
    _, surface = await _create_agent_surface(
        client,
        pod_id,
        config={"type": "RESEND", "account_id": str(account.id)},
        toolsets=["USER_INTERACTION"],
    )
    address = (
        surface.get("surface_identity_email")
        or (
            await db_session.get(AgentSurface, UUID(surface["id"]))
        ).surface_identity_email
    )
    assert address
    return address


async def test_an_approval_asked_by_email_reaches_them_once_in_that_thread(
    authenticated_client: AsyncClient,
    db_session: AsyncSession,
    test_pod,
    fixed_test_user,
    fake_resend,
    message_store,
):
    address = await _emailed_agent(
        authenticated_client, db_session, test_pod["id"], fixed_test_user, fake_resend
    )
    context = await process_ingress_and_run_scripted(
        db_session,
        SurfacePlatformWebhookIngress(
            source="resend",
            payload=_resend_payload(
                sender_email=fixed_test_user["email"],
                assistant_address=address,
                message_id="pause-asked-once-1",
                text=_ASKED,
            ),
            headers={},
        ),
        script=[
            script_request_approval(
                tool_name="display_resource",
                args={"request": {"type": "WIDGET", "content": "<div>Draft</div>"}},
                title="Add it to the draft",
                reason="It changes the draft",
                tool_call_id=_CALL,
            ),
            script_text("Added."),
        ],
    )
    # The surface asked in the email thread as the run stopped.
    [prompt] = await wait_for_messages(message_store, "RESEND", min_count=1)
    assert "Add it to the draft" in str(prompt)

    # The run has ended: its pause is a line waiting on the member.
    async with create_uow_from_session_maker(async_session_maker) as uow:
        await sync_pause_questions(uow, context.conversation_id)
        await uow.commit()
        asked = await channel_questions.question_by_ref(
            uow,
            pod_id=context.pod_id,
            ref=tool_ref(context.conversation_id, _CALL),
        )
        assert asked is not None and asked.asker is QuestionAsker.TOOL
        line = await line_by_id(uow, asked.message_id)

    # At the email place, in reply to the email the run answers.
    assert line is not None
    assert line.target_source_id == context.source_id
    assert line.reply_to_id is not None
    async with create_uow_from_session_maker(async_session_maker) as uow:
        answered = await line_by_id(uow, line.reply_to_id)
    assert answered is not None and answered.source_id == context.source_id

    # One delivery, to that place; no push to the member.
    [row] = await deliveries_of_line(line.id)
    assert row.source_id == context.source_id
    assert row.recipient_user_id is None

    # That delivery is the prompt already sent: recorded with its id, and no
    # second email.
    await send_deliveries()
    [row] = await deliveries_of_line(line.id)
    assert row.status is DeliveryStatus.SENT, row
    assert row.reason == SHOWN_WHEN_PAUSED
    assert row.external_message_id == "resend-message-1"
    assert len(message_store.get_all("RESEND")) == 1
