"""The two things standing between a public key and a contact's authority.

A host token is the only way a visitor is named without a code, so it is held
to its widget's secret, its widget's key, a subject and a short life. An origin
check is a courtesy, never trust -- but it must still refuse the pages it names.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from uuid import uuid4

import jwt
import pytest

from app.modules.agent_surfaces.domain.web_widgets import (
    WebWidget,
    WidgetAnswer,
    mint_public_key,
    mint_secret,
)
from app.modules.agent_surfaces.services.web_visitors import verify_host_token

pytestmark = pytest.mark.unit

KEY = mint_public_key()
SECRET = mint_secret()


def _token(**claims) -> str:
    body = {"sub": "cust-1", "aud": KEY, "exp": int(time.time()) + 300, **claims}
    return jwt.encode({k: v for k, v in body.items() if v is not None}, SECRET, "HS256")


def test_a_token_from_the_customers_server_names_their_user():
    claims = verify_host_token(_token(name="Ana"), secret=SECRET, public_key=KEY)

    assert claims is not None
    assert claims.subject == "cust-1"
    assert claims.name == "Ana"


@pytest.mark.parametrize(
    "token",
    [
        jwt.encode(
            {"sub": "cust-1", "aud": KEY, "exp": int(time.time()) + 300},
            "sk_x",
            "HS256",
        ),
        _token(aud="pk_another_widget"),
        _token(exp=int(time.time()) + 3600),
        _token(exp=int(time.time()) - 120),
        _token(sub=None),
        _token(exp=None),
        "not.a.token",
    ],
    ids=[
        "other-secret",
        "other-widget",
        "long-lived",
        "expired",
        "no-subject",
        "no-expiry",
        "junk",
    ],
)
def test_anything_else_names_nobody(token):
    assert verify_host_token(token, secret=SECRET, public_key=KEY) is None


def test_an_unsigned_token_names_nobody():
    unsigned = jwt.encode(
        {"sub": "cust-1", "aud": KEY, "exp": int(time.time()) + 300},
        None,
        algorithm="none",
    )

    assert verify_host_token(unsigned, secret=SECRET, public_key=KEY) is None


def _widget(origins: tuple[str, ...]) -> WebWidget:
    return WebWidget(
        id=uuid4(),
        pod_id=uuid4(),
        agent_id=uuid4(),
        name="Shop chat",
        public_key=KEY,
        allowed_origins=origins,
        answer=WidgetAnswer.ANYONE,
        looked_after_by=None,
        created_at=datetime.now(timezone.utc),
    )


def test_a_widget_answers_only_the_pages_it_names():
    widget = _widget(("https://shop.example",))

    assert widget.allows_origin("https://shop.example")
    assert widget.allows_origin("https://SHOP.example/")
    assert not widget.allows_origin("https://evil.example")
    assert not widget.allows_origin(None)


def test_a_widget_naming_no_pages_may_be_embedded_anywhere():
    assert _widget(()).allows_origin("https://anywhere.example")


@pytest.mark.asyncio
async def test_anonymous_row_session_respects_rate_limit():
    from unittest.mock import AsyncMock
    from app.modules.agent_surfaces.domain.web_widgets import WebChatRefused
    from app.modules.agent_surfaces.services.web_chat import WebChat
    from app.modules.agent_surfaces.services.web_visitors import WebVisitors
    from app.modules.datastore.contracts.public_rows import (
        OpenTable,
        PublicAudience,
        PublicColumn,
    )

    limiter = AsyncMock()
    limiter.allow_session.return_value = False

    uow_factory = AsyncMock()
    visitors = WebVisitors(uow_factory, limiter=limiter)
    widget = _widget(())
    opened = OpenTable(
        pod_id=widget.pod_id,
        name="signups",
        audience=PublicAudience.ANYONE,
        contact_owned=False,
        columns=(PublicColumn(name="full_name", type="TEXT", required=True),),
    )
    chat = WebChat(uow_factory, limiter=limiter, visitors=visitors)
    chat.visitor_table = AsyncMock(return_value=(opened, False))

    with pytest.raises(WebChatRefused) as exc:
        await chat.save_visitor_row(
            widget,
            None,
            table="signups",
            answers={"full_name": "Ana"},
            address="1.2.3.4",
        )
    assert exc.value.status_code == 429
    assert exc.value.code == "rate_limited"


@pytest.mark.asyncio
async def test_anonymous_row_validation_failure_does_not_open_session(monkeypatch):
    from unittest.mock import AsyncMock
    from app.modules.agent_surfaces.domain.web_widgets import WebChatRefused
    from app.modules.agent_surfaces.services import web_rows
    from app.modules.agent_surfaces.services.web_chat import WebChat
    from app.modules.datastore.contracts.public_rows import (
        OpenTable,
        PublicAudience,
        PublicColumn,
    )

    prepare_row_session = AsyncMock()
    monkeypatch.setattr(web_rows, "_prepare_row_session", prepare_row_session)
    visitors = AsyncMock()
    chat = WebChat(AsyncMock(), limiter=AsyncMock(), visitors=visitors)
    widget = _widget(())
    opened = OpenTable(
        pod_id=widget.pod_id,
        name="signups",
        audience=PublicAudience.ANYONE,
        contact_owned=False,
        columns=(PublicColumn(name="full_name", type="TEXT", required=True),),
    )
    chat.visitor_table = AsyncMock(return_value=(opened, False))

    with pytest.raises(WebChatRefused) as exc:
        await chat.save_visitor_row(
            widget,
            None,
            table="signups",
            answers={},
            address="1.2.3.4",
        )
    assert exc.value.status_code == 422
    assert exc.value.code == "bad_answer"
    prepare_row_session.assert_not_awaited()


@pytest.mark.asyncio
async def test_anonymous_row_session_resumes_live_kept_secret(monkeypatch):
    from datetime import timedelta
    from unittest.mock import AsyncMock, MagicMock
    from uuid import uuid4
    from app.modules.agent_surfaces.services import web_rows
    from app.modules.agent_surfaces.services.web_chat import WebChat
    from app.modules.agent_surfaces.services.web_visitors import (
        StartedSession,
        WebVisitors,
    )
    from app.modules.contacts.contracts.visitor_sessions import (
        VisitorSession,
        VisitorStrength,
    )
    from app.modules.datastore.contracts.public_rows import (
        OpenTable,
        PublicAudience,
        PublicColumn,
    )

    now = datetime.now(timezone.utc)
    widget = _widget(())
    existing = VisitorSession(
        id=uuid4(),
        pod_id=widget.pod_id,
        widget_id=widget.id,
        contact_id=uuid4(),
        conversation_id=None,
        strength=VisitorStrength.ANONYMOUS,
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(days=7),
        revoked_at=None,
    )
    started = StartedSession(
        access_token="at_kept",
        secret=None,
        is_contact=False,
        display_name=None,
        expires_in=900,
    )
    uow = AsyncMock()
    uow.__aenter__ = AsyncMock(return_value=uow)
    uow.__aexit__ = AsyncMock(return_value=False)
    uow_factory = MagicMock(return_value=uow)
    limiter = AsyncMock()
    visitors = WebVisitors(uow_factory, limiter=limiter)
    opened = OpenTable(
        pod_id=widget.pod_id,
        name="signups",
        audience=PublicAudience.ANYONE,
        contact_owned=False,
        columns=(PublicColumn(name="full_name", type="TEXT", required=True),),
    )
    chat = WebChat(uow_factory, limiter=limiter, visitors=visitors)
    chat.visitor_table = AsyncMock(return_value=(opened, False))
    monkeypatch.setattr(
        web_rows, "visitor_session_by_secret", AsyncMock(return_value=existing)
    )
    monkeypatch.setattr(visitors, "issue_row_access", AsyncMock(return_value=started))
    add_row = AsyncMock()
    monkeypatch.setattr(web_rows, "add_visitor_row", add_row)

    resumed = await chat.save_visitor_row(
        widget,
        None,
        table="signups",
        answers={"full_name": "Ana"},
        address="1.2.3.4",
        kept_secret="vs_kept",
    )
    assert resumed is started
    assert resumed.secret is None
    assert add_row.await_args.kwargs["contact_id"] == existing.contact_id
    assert add_row.await_args.kwargs["uow"] is uow
    uow.commit.assert_awaited_once()
    limiter.allow_session.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("raised", "expected_status", "expected_code"),
    [
        ("closed", 403, "table_closed"),
        ("refused", 422, "bad_answer"),
    ],
)
async def test_anonymous_row_refusal_does_not_commit_session_or_contact(
    monkeypatch, raised: str, expected_status: int, expected_code: str
):
    from unittest.mock import AsyncMock, MagicMock
    from uuid import uuid4
    from app.modules.agent_surfaces.domain.web_widgets import WebChatRefused
    from app.modules.agent_surfaces.services import web_rows
    from app.modules.agent_surfaces.services.web_chat import WebChat
    from app.modules.agent_surfaces.services.web_visitors import (
        StartedSession,
        WebVisitors,
    )
    from app.modules.contacts.contracts.visitor_sessions import (
        VisitorSession,
        VisitorStrength,
    )
    from app.modules.datastore.contracts.public_rows import (
        OpenTable,
        PublicAudience,
        PublicColumn,
        PublicRowRefused,
        PublicRowsClosed,
    )

    now = datetime.now(timezone.utc)
    widget = _widget(())
    session = VisitorSession(
        id=uuid4(),
        pod_id=widget.pod_id,
        widget_id=widget.id,
        contact_id=None,
        conversation_id=None,
        strength=VisitorStrength.ANONYMOUS,
        created_at=now,
        last_seen_at=now,
        expires_at=now,
        revoked_at=None,
    )
    contact = MagicMock(id=uuid4())
    started = StartedSession(
        access_token="at_new",
        secret="vs_new",
        is_contact=False,
        display_name=None,
        expires_in=900,
    )
    uow = AsyncMock()
    uow.__aenter__ = AsyncMock(return_value=uow)
    uow.__aexit__ = AsyncMock(return_value=False)
    uow_factory = MagicMock(return_value=uow)
    limiter = AsyncMock()
    limiter.allow_session.return_value = True
    visitors = WebVisitors(uow_factory, limiter=limiter)
    opened = OpenTable(
        pod_id=widget.pod_id,
        name="signups",
        audience=PublicAudience.ANYONE,
        contact_owned=False,
        columns=(PublicColumn(name="full_name", type="TEXT", required=True),),
    )
    chat = WebChat(uow_factory, limiter=limiter, visitors=visitors)
    chat.visitor_table = AsyncMock(return_value=(opened, False))
    monkeypatch.setattr(
        web_rows,
        "open_visitor_session",
        AsyncMock(return_value=(session, "vs_new")),
    )
    monkeypatch.setattr(
        web_rows, "open_anonymous_contact", AsyncMock(return_value=contact)
    )
    monkeypatch.setattr(visitors, "issue_row_access", AsyncMock(return_value=started))

    error = (
        PublicRowsClosed("signups")
        if raised == "closed"
        else PublicRowRefused("We couldn't save that answer")
    )
    monkeypatch.setattr(web_rows, "add_visitor_row", AsyncMock(side_effect=error))

    with pytest.raises(WebChatRefused) as exc:
        await chat.save_visitor_row(
            widget,
            None,
            table="signups",
            answers={"full_name": "Ana"},
            address="1.2.3.4",
        )
    assert exc.value.status_code == expected_status
    assert exc.value.code == expected_code
    uow.commit.assert_not_awaited()
