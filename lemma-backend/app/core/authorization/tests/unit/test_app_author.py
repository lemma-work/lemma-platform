"""A pod app's page does no more than its publisher could (``app_author``).

The viewer's decision stands for a read. For a change it stands only when the
publisher holds the permission too -- in their role, or on the resource -- and
otherwise it becomes ``APP_EXCEEDS_AUTHOR``.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TypedDict
from uuid import UUID, uuid4

import pytest

from app.core.authorization.app_author import (
    _author_of,
    APP_EXCEEDS_AUTHOR,
    bind_app_author,
    bounded_by_app_author,
)
from app.core.authorization.context import (
    AuthorizationDecision,
    Context,
    Person,
    ResourceRef,
)
from app.core.authorization.denials import denial_message
from app.core.authorization.permissions import Permissions

POD_ID = uuid4()
ORG_ID = uuid4()
VIEWER = uuid4()
PUBLISHER = uuid4()


class _Authorizer:
    """Answers the publisher's resource check with ``allows``."""

    def __init__(self, allows: bool) -> None:
        self.allows = allows
        self.asked: list[tuple[object, str]] = []

    async def authorize(self, ctx, permission_id, resource=None):
        self.asked.append((ctx.user_id, permission_id))
        return AuthorizationDecision(self.allows, "X", permission_id, resource)

    async def _describe_resource(self, resource):
        return None


def _ctx(user_id, permission_ids=frozenset(), author=None) -> Context:
    return Context(
        actor=Person(user_id=user_id),
        actor_id=str(user_id),
        authorizer=_Authorizer(False),
        user_id=user_id,
        organization_id=ORG_ID,
        pod_id=POD_ID,
        permission_ids=frozenset(permission_ids),
        app_author=author,
    )


def _allowed(permission_id: str) -> AuthorizationDecision:
    return AuthorizationDecision(
        True, "POD_VISIBLE", permission_id, ResourceRef.pod(POD_ID, ORG_ID)
    )


@pytest.mark.asyncio
async def test_a_change_the_publisher_lacks_is_refused():
    """An editor's app, opened by a pod admin, may not manage the pod's roles."""
    viewer = _ctx(
        VIEWER,
        {Permissions.POD_ROLE_MANAGE},
        author=_ctx(PUBLISHER, {Permissions.DATASTORE_RECORD_WRITE}),
    )
    decision = await bounded_by_app_author(
        _Authorizer(False),
        viewer,
        Permissions.POD_ROLE_MANAGE,
        None,
        _allowed(Permissions.POD_ROLE_MANAGE),
    )

    assert not decision.allowed
    assert decision.reason_code == APP_EXCEEDS_AUTHOR
    assert "publisher" in denial_message(Permissions.POD_ROLE_MANAGE, decision)


@pytest.mark.asyncio
async def test_a_change_the_publisher_holds_by_role_goes_through():
    """Including on the viewer's own PERSONAL row, which the publisher could not
    read: holding the write in their role is enough."""
    viewer = _ctx(VIEWER, author=_ctx(PUBLISHER, {Permissions.DATASTORE_RECORD_WRITE}))
    authorizer = _Authorizer(False)
    decision = await bounded_by_app_author(
        authorizer,
        viewer,
        Permissions.DATASTORE_RECORD_WRITE,
        None,
        _allowed(Permissions.DATASTORE_RECORD_WRITE),
    )

    assert decision.allowed
    assert authorizer.asked == []


@pytest.mark.asyncio
async def test_a_change_the_publisher_holds_on_the_resource_goes_through():
    viewer = _ctx(VIEWER, author=_ctx(PUBLISHER))
    authorizer = _Authorizer(True)
    decision = await bounded_by_app_author(
        authorizer,
        viewer,
        Permissions.POD_UPDATE,
        None,
        _allowed(Permissions.POD_UPDATE),
    )

    assert decision.allowed
    assert authorizer.asked == [(PUBLISHER, Permissions.POD_UPDATE)]


@pytest.mark.asyncio
async def test_a_read_is_the_viewer_alone():
    """A dashboard of what only its viewer can see is the point of an app."""
    viewer = _ctx(VIEWER, author=_ctx(PUBLISHER))
    decision = await bounded_by_app_author(
        _Authorizer(False),
        viewer,
        Permissions.DATASTORE_TABLE_READ,
        None,
        _allowed(Permissions.DATASTORE_TABLE_READ),
    )

    assert decision.allowed


@pytest.mark.asyncio
async def test_the_viewers_refusal_stands():
    viewer = _ctx(VIEWER, author=_ctx(PUBLISHER, {Permissions.POD_UPDATE}))
    refused = AuthorizationDecision(
        False, "INSUFFICIENT_PERMISSION", Permissions.POD_UPDATE, None
    )
    decision = await bounded_by_app_author(
        _Authorizer(True), viewer, Permissions.POD_UPDATE, None, refused
    )

    assert decision is refused


def _request(app) -> SimpleNamespace:
    return SimpleNamespace(state=SimpleNamespace(app_request=app))


_APP = SimpleNamespace(pod_id=POD_ID, organization_id=ORG_ID)


class _BuildArgs(TypedDict):
    user_id: UUID
    pod_id: UUID
    request_id: str | None


def _published_by(monkeypatch, publisher: UUID | None) -> list[_BuildArgs]:
    """``app_publisher`` answering ``publisher``; contexts built recorded."""
    built: list[_BuildArgs] = []

    async def _app_publisher(session, connection, app):
        return publisher

    class _Service:
        def __init__(self, session):
            pass

        async def build_user_context(
            self, *, user_id: UUID, pod_id: UUID, request_id: str | None = None
        ) -> Context:
            built.append(
                _BuildArgs(user_id=user_id, pod_id=pod_id, request_id=request_id)
            )
            return _ctx(user_id)

    monkeypatch.setattr("app.core.app_pin.app_publisher", _app_publisher)
    monkeypatch.setattr(
        "app.core.authorization.service.AuthorizationDataService", _Service
    )
    return built


@pytest.mark.asyncio
async def test_a_person_in_lemma_is_not_bound():
    ctx = _ctx(VIEWER)

    assert (await bind_app_author(None, _request(None), ctx)).app_author is None


@pytest.mark.asyncio
async def test_the_publisher_viewing_their_own_app_is_not_bound(monkeypatch):
    _published_by(monkeypatch, VIEWER)

    bound = await bind_app_author(object(), _request(_APP), _ctx(VIEWER))

    assert await _author_of(bound) is None


@pytest.mark.asyncio
async def test_another_viewer_is_bound_by_the_publisher_in_the_apps_pod(monkeypatch):
    built = _published_by(monkeypatch, PUBLISHER)

    bound = await bind_app_author(object(), _request(_APP), _ctx(VIEWER))
    author = await _author_of(bound)

    assert author is not None
    assert author.user_id == PUBLISHER
    assert built[0]["pod_id"] == POD_ID


@pytest.mark.asyncio
async def test_a_page_whose_publisher_is_unknown_is_held_to_nobody(monkeypatch):
    """A preview reference matching releases by two people names no one: the
    page may change nothing, rather than run on its viewer's authority."""
    built = _published_by(monkeypatch, None)
    viewer = _ctx(VIEWER, {Permissions.POD_UPDATE})

    bound = await bind_app_author(object(), _request(_APP), viewer)
    decision = await bounded_by_app_author(
        _Authorizer(False),
        bound,
        Permissions.POD_UPDATE,
        None,
        _allowed(Permissions.POD_UPDATE),
    )

    assert built == []
    assert bound.app_author is not None
    assert not bound.app_author.permission_ids
    assert decision.reason_code == APP_EXCEEDS_AUTHOR


@pytest.mark.asyncio
async def test_a_pages_reads_never_look_up_its_publisher(monkeypatch):
    """Most of an app's calls are reads, which the bound never asks about: the
    publisher is looked up only when a change is, and then only once."""
    looked_up: list[UUID] = []

    async def _app_publisher(session, connection, app):
        looked_up.append(PUBLISHER)
        return PUBLISHER

    _published_by(monkeypatch, PUBLISHER)
    monkeypatch.setattr("app.core.app_pin.app_publisher", _app_publisher)
    viewer = _ctx(VIEWER, {Permissions.POD_UPDATE})
    bound = await bind_app_author(object(), _request(_APP), viewer)

    await bounded_by_app_author(
        _Authorizer(True),
        bound,
        Permissions.POD_READ,
        None,
        _allowed(Permissions.POD_READ),
    )
    assert looked_up == []

    for _ in range(2):
        await bounded_by_app_author(
            _Authorizer(True),
            bound,
            Permissions.POD_UPDATE,
            None,
            _allowed(Permissions.POD_UPDATE),
        )
    assert looked_up == [PUBLISHER]


@pytest.mark.asyncio
async def test_a_failed_publisher_lookup_refuses_and_is_tried_again(monkeypatch):
    """A lookup that fails must not leave the page unbounded: the change fails
    with it, and the next change asks again rather than going through."""
    calls: list[int] = []

    async def _app_publisher(session, connection, app):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("database away")
        return PUBLISHER

    _published_by(monkeypatch, PUBLISHER)
    monkeypatch.setattr("app.core.app_pin.app_publisher", _app_publisher)
    bound = await bind_app_author(
        object(), _request(_APP), _ctx(VIEWER, {Permissions.POD_UPDATE})
    )

    with pytest.raises(RuntimeError):
        await _author_of(bound)
    author = await _author_of(bound)

    assert author is not None and author.user_id == PUBLISHER
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_overlapping_checks_share_one_lookup(monkeypatch):
    """Two checks of one context at once: neither sees "unbound" while the
    other's lookup is under way."""
    import asyncio

    started = asyncio.Event()
    release = asyncio.Event()
    calls: list[int] = []

    async def _app_publisher(session, connection, app):
        calls.append(1)
        started.set()
        await release.wait()
        return PUBLISHER

    _published_by(monkeypatch, PUBLISHER)
    monkeypatch.setattr("app.core.app_pin.app_publisher", _app_publisher)
    bound = await bind_app_author(
        object(), _request(_APP), _ctx(VIEWER, {Permissions.POD_UPDATE})
    )

    first = asyncio.create_task(_author_of(bound))
    await started.wait()
    second = asyncio.create_task(_author_of(bound))
    await asyncio.sleep(0)
    release.set()

    assert (await first).user_id == PUBLISHER
    assert (await second).user_id == PUBLISHER
    assert len(calls) == 1
