"""What no app does, whoever wrote it and whoever is viewing (``app_limits``)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.core.api.actor_policy import APP_PERSON_ONLY
from app.core.authorization.app_limits import (
    NEVER_FROM_AN_APP,
    held_to_an_app,
    refused_to_an_app,
)
from app.core.authorization.conferral import assert_can_confer
from app.core.authorization.context import (
    Context,
    Person,
    ResourceRef,
    ResourceType,
)
from app.core.authorization.denials import denial_message
from app.core.authorization.grants import _applicable_permission_ids
from app.core.authorization.permissions import POD_ADMIN_PERMISSIONS, Permissions
from app.core.domain.errors import DomainError

POD = uuid4()
VIEWER = uuid4()


class _Unasked:
    async def authorize(self, ctx, permission_id, resource=None):
        raise AssertionError("not asked here")

    async def accessible_resource_ids(self, ctx, permission_id, resource_type, pod_id):
        raise AssertionError("not asked here")


def _admin(*, superuser: bool = False) -> Context:
    return Context(
        actor=Person(user_id=VIEWER),
        actor_id=str(VIEWER),
        authorizer=_Unasked(),
        user_id=VIEWER,
        pod_id=POD,
        permission_ids=POD_ADMIN_PERMISSIONS,
        is_superuser=superuser,
    )


@pytest.mark.parametrize("superuser", [False, True])
@pytest.mark.parametrize("permission_id", sorted(NEVER_FROM_AN_APP))
def test_an_app_never_manages_who_is_in_the_pod(permission_id: str, superuser: bool):
    pod = ResourceRef.pod(POD)
    person, app = _admin(superuser=superuser), held_to_an_app(_admin())
    app.is_superuser = superuser

    assert refused_to_an_app(person, permission_id, pod) is None
    refused = refused_to_an_app(app, permission_id, pod)

    assert refused is not None and not refused.allowed
    assert refused.reason_code == APP_PERSON_ONLY
    assert "in Lemma themselves" in denial_message(permission_id, refused)


def test_an_app_is_decided_as_its_viewer_for_everything_else():
    app = held_to_an_app(_admin())

    for permission_id in POD_ADMIN_PERMISSIONS - NEVER_FROM_AN_APP:
        assert refused_to_an_app(app, permission_id, None) is None
        assert app.has_permission(permission_id)


def test_an_app_hands_none_of_it_to_a_role():
    """Conferral reads the permissions held rather than asking for each."""
    wanted = [Permissions.POD_MEMBER_MANAGE]
    assert_can_confer(_admin(), wanted, action="write a role")

    with pytest.raises(DomainError):
        assert_can_confer(held_to_an_app(_admin()), wanted, action="write a role")


@pytest.mark.parametrize("resource_type", list(ResourceType))
def test_nobody_grants_it_to_an_agent_or_function(resource_type: ResourceType):
    """An app may set up agents and functions, and import a bundle of them. None
    can be handed these, whoever asks, so none of that is a way round."""
    assert not _applicable_permission_ids(resource_type) & NEVER_FROM_AN_APP
