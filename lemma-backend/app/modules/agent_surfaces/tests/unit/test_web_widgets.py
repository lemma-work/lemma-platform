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


class _FakeUoW:
    def __init__(self, *, commit_error: Exception | None = None) -> None:
        self.commit_error = commit_error
        self.commit_calls = 0

    async def __aenter__(self) -> "_FakeUoW":
        return self

    async def __aexit__(self, *_exc) -> bool:
        return False

    async def commit(self) -> None:
        self.commit_calls += 1
        if self.commit_error is not None:
            raise self.commit_error


class _FakeLimiter:
    def __init__(self, *, allow_session_value: bool = True) -> None:
        self.allow_session_value = allow_session_value
        self.session_checks = 0

    async def allow_session(self, *, widget_id, address: str) -> bool:
        self.session_checks += 1
        return self.allow_session_value


class _FakeVisitors:
    def __init__(self, *, limiter: _FakeLimiter, started=None) -> None:
        self.limiter = limiter
        self.started = started
        self.issued_calls = 0

    async def issue_row_access(self, uow, widget, session, *, secret):
        self.issued_calls += 1
        return self.started


class _FakeRowStore:
    def __init__(
        self,
        *,
        opened,
        kept_session=None,
        session_pair=None,
        contact_id=None,
        stored_plans=(),
        add_error: Exception | None = None,
    ) -> None:
        self.opened = opened
        self.kept_session = kept_session
        self.session_pair = session_pair
        self.contact_id = contact_id
        self.stored_plans = list(stored_plans)
        self.add_error = add_error
        self.opened_sessions = 0
        self.opened_contacts = 0
        self.added_rows: list[dict[str, object]] = []
        self.discarded: list[tuple[object, tuple[object, ...]]] = []

    async def fetch_table(self, uow_factory, widget, *, table: str):
        return self.opened, False

    async def find_session(self, uow_factory, widget, *, secret: str):
        return self.kept_session

    async def open_session(self, uow, *, pod_id, widget_id, ip_hash: str):
        self.opened_sessions += 1
        assert self.session_pair is not None
        return self.session_pair

    async def open_contact(self, uow, *, pod_id, session_id):
        self.opened_contacts += 1
        assert self.contact_id is not None
        return self.contact_id

    async def add_row(
        self,
        uow_factory,
        *,
        pod_id,
        table: str,
        answers: dict[str, object],
        contact_id,
        vouched: bool,
        attachments,
        uow=None,
    ):
        self.added_rows.append(
            {
                "pod_id": pod_id,
                "table": table,
                "answers": answers,
                "contact_id": contact_id,
                "vouched": vouched,
                "attachments": attachments,
                "uow": uow,
            }
        )
        if self.add_error is not None:
            raise self.add_error
        return list(self.stored_plans)

    async def discard_attachments(self, uow, stored) -> None:
        self.discarded.append((uow, tuple(stored)))


@pytest.mark.asyncio
async def test_anonymous_row_session_respects_rate_limit():
    from app.modules.agent_surfaces.domain.web_widgets import WebChatRefused
    from app.modules.agent_surfaces.services.web_chat import WebChat
    from app.modules.datastore.contracts.public_rows import (
        OpenTable,
        PublicAudience,
        PublicColumn,
    )

    limiter = _FakeLimiter(allow_session_value=False)
    visitors = _FakeVisitors(limiter=limiter)
    widget = _widget(())
    opened = OpenTable(
        pod_id=widget.pod_id,
        name="signups",
        audience=PublicAudience.ANYONE,
        contact_owned=False,
        columns=(PublicColumn(name="full_name", type="TEXT", required=True),),
    )
    store = _FakeRowStore(opened=opened)
    chat = WebChat(
        lambda: _FakeUoW(),
        limiter=limiter,  # type: ignore[arg-type]
        visitors=visitors,  # type: ignore[arg-type]
        row_store=store,
    )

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
    assert store.opened_sessions == 0


@pytest.mark.asyncio
async def test_anonymous_row_validation_failure_does_not_open_session():
    from app.modules.agent_surfaces.domain.web_widgets import WebChatRefused
    from app.modules.agent_surfaces.services.web_chat import WebChat
    from app.modules.datastore.contracts.public_rows import (
        OpenTable,
        PublicAudience,
        PublicColumn,
    )

    limiter = _FakeLimiter(allow_session_value=True)
    visitors = _FakeVisitors(limiter=limiter)
    widget = _widget(())
    opened = OpenTable(
        pod_id=widget.pod_id,
        name="signups",
        audience=PublicAudience.ANYONE,
        contact_owned=False,
        columns=(PublicColumn(name="full_name", type="TEXT", required=True),),
    )
    store = _FakeRowStore(opened=opened)
    chat = WebChat(
        lambda: _FakeUoW(),
        limiter=limiter,  # type: ignore[arg-type]
        visitors=visitors,  # type: ignore[arg-type]
        row_store=store,
    )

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
    assert store.opened_sessions == 0
    assert store.opened_contacts == 0
    assert visitors.issued_calls == 0


@pytest.mark.asyncio
async def test_anonymous_row_session_resumes_live_kept_secret():
    from datetime import timedelta
    from app.modules.agent_surfaces.services.web_chat import WebChat
    from app.modules.agent_surfaces.services.web_visitors import StartedSession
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
    uow = _FakeUoW()
    limiter = _FakeLimiter()
    visitors = _FakeVisitors(limiter=limiter, started=started)
    opened = OpenTable(
        pod_id=widget.pod_id,
        name="signups",
        audience=PublicAudience.ANYONE,
        contact_owned=False,
        columns=(PublicColumn(name="full_name", type="TEXT", required=True),),
    )
    store = _FakeRowStore(opened=opened, kept_session=existing)
    chat = WebChat(
        lambda: uow,
        limiter=limiter,  # type: ignore[arg-type]
        visitors=visitors,  # type: ignore[arg-type]
        row_store=store,
    )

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
    assert len(store.added_rows) == 1
    assert store.added_rows[0]["contact_id"] == existing.contact_id
    assert store.added_rows[0]["uow"] is uow
    assert uow.commit_calls == 1
    assert limiter.session_checks == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("raised", "expected_status", "expected_code"),
    [
        ("closed", 403, "table_closed"),
        ("refused", 422, "bad_answer"),
    ],
)
async def test_anonymous_row_refusal_does_not_commit_session_or_contact(
    raised: str, expected_status: int, expected_code: str
):
    from app.modules.agent_surfaces.domain.web_widgets import WebChatRefused
    from app.modules.agent_surfaces.services.web_chat import WebChat
    from app.modules.agent_surfaces.services.web_visitors import StartedSession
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
    contact_id = uuid4()
    started = StartedSession(
        access_token="at_new",
        secret="vs_new",
        is_contact=False,
        display_name=None,
        expires_in=900,
    )
    uow = _FakeUoW()
    limiter = _FakeLimiter(allow_session_value=True)
    visitors = _FakeVisitors(limiter=limiter, started=started)
    opened = OpenTable(
        pod_id=widget.pod_id,
        name="signups",
        audience=PublicAudience.ANYONE,
        contact_owned=False,
        columns=(PublicColumn(name="full_name", type="TEXT", required=True),),
    )
    error = (
        PublicRowsClosed("signups")
        if raised == "closed"
        else PublicRowRefused("We couldn't save that answer")
    )
    store = _FakeRowStore(
        opened=opened,
        session_pair=(session, "vs_new"),
        contact_id=contact_id,
        add_error=error,
    )
    chat = WebChat(
        lambda: uow,
        limiter=limiter,  # type: ignore[arg-type]
        visitors=visitors,  # type: ignore[arg-type]
        row_store=store,
    )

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
    assert uow.commit_calls == 0
    assert store.discarded == []


@pytest.mark.asyncio
async def test_anonymous_row_commit_failure_discards_stored_attachments():
    from app.modules.agent_surfaces.services.web_chat import WebChat
    from app.modules.agent_surfaces.services.web_visitors import StartedSession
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
    contact_id = uuid4()
    started = StartedSession(
        access_token="at_new",
        secret="vs_new",
        is_contact=False,
        display_name=None,
        expires_in=900,
    )
    uow = _FakeUoW(commit_error=RuntimeError("commit failed"))
    limiter = _FakeLimiter(allow_session_value=True)
    visitors = _FakeVisitors(limiter=limiter, started=started)
    opened = OpenTable(
        pod_id=widget.pod_id,
        name="signups",
        audience=PublicAudience.ANYONE,
        contact_owned=False,
        columns=(PublicColumn(name="full_name", type="TEXT", required=True),),
    )
    staged_plan = object()
    store = _FakeRowStore(
        opened=opened,
        session_pair=(session, "vs_new"),
        contact_id=contact_id,
        stored_plans=(staged_plan,),
    )
    chat = WebChat(
        lambda: uow,
        limiter=limiter,  # type: ignore[arg-type]
        visitors=visitors,  # type: ignore[arg-type]
        row_store=store,
    )

    with pytest.raises(RuntimeError, match="commit failed"):
        await chat.save_visitor_row(
            widget,
            None,
            table="signups",
            answers={"full_name": "Ana"},
            address="1.2.3.4",
        )
    assert uow.commit_calls == 1
    assert store.discarded == [(uow, (staged_plan,))]
