"""A pod app's page does no more than its publisher could (``app_author``).

The viewer's decision stands for a read. For a change it stands only when the
publisher holds the permission too -- in their role, or on the resource -- and
otherwise it becomes ``APP_EXCEEDS_AUTHOR``.
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.core.authorization.app_author import (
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


def _app(publisher_id):
    return SimpleNamespace(pod_id=POD_ID, publisher_id=publisher_id)


@pytest.mark.asyncio
async def test_a_person_in_lemma_is_not_bound():
    ctx = _ctx(VIEWER)

    assert (await bind_app_author(None, _request(None), ctx)).app_author is None


@pytest.mark.asyncio
async def test_the_publisher_viewing_their_own_app_is_not_bound():
    ctx = _ctx(VIEWER)

    bound = await bind_app_author(None, _request(_app(VIEWER)), ctx)

    assert bound.app_author is None


@pytest.mark.asyncio
async def test_another_viewer_is_bound_by_the_publisher_in_the_apps_pod(monkeypatch):
    built: list[dict] = []

    class _Service:
        def __init__(self, session):
            pass

        async def build_user_context(self, **kwargs):
            built.append(kwargs)
            return _ctx(kwargs["user_id"])

    monkeypatch.setattr(
        "app.core.authorization.service.AuthorizationDataService", _Service
    )
    bound = await bind_app_author(object(), _request(_app(PUBLISHER)), _ctx(VIEWER))

    assert bound.app_author is not None
    assert bound.app_author.user_id == PUBLISHER
    assert built[0]["pod_id"] == POD_ID
