"""``channel.post``: one group channel, grantable to software, held by writers.

A named agent or function granted it on a channel posts there and nowhere
else. What keeps it narrow is pinned here: it is the only action a channel
takes; people hold it through ``channel.write`` and never the other way round;
another pod over a link never holds it; making a group confers nothing.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from app.core.authorization.approval_wording import permission_scope
from app.core.authorization.context import ResourceType
from app.core.authorization.grants import validate_pod_resource_grant_permissions
from app.core.authorization.permissions import (
    PERMISSION_BY_ID,
    POD_USER_PERMISSIONS,
    POD_VIEWER_PERMISSIONS,
    Permissions,
    equivalent_permission_ids,
    pod_principal_may_hold,
)
from app.core.authorization.resource_actions import (
    RESOURCE_ACTIONS,
    owner_actions_for_resource,
)
from app.core.domain.errors import BadRequestError

pytestmark = pytest.mark.unit

POST = Permissions.CHANNEL_POST


@dataclass(frozen=True)
class _Grant:
    resource_type: ResourceType
    resource_name: str
    permission_ids: list[str]


def test_a_channel_takes_only_post() -> None:
    assert RESOURCE_ACTIONS[ResourceType.CHANNEL] == (POST,)
    assert POST in PERMISSION_BY_ID
    validate_pod_resource_grant_permissions([_Grant(ResourceType.CHANNEL, "c", [POST])])
    for wide in (Permissions.CHANNEL_WRITE, Permissions.CHANNEL_MANAGE):
        with pytest.raises(BadRequestError) as refused:
            validate_pod_resource_grant_permissions(
                [_Grant(ResourceType.CHANNEL, "c", [wide])]
            )
        assert refused.value.code == "PERMISSION_RESOURCE_TYPE_MISMATCH"
    # Nor is it grantable on the pod: one channel at a time.
    with pytest.raises(BadRequestError):
        validate_pod_resource_grant_permissions([_Grant(ResourceType.POD, "/", [POST])])


def test_people_hold_it_through_channel_write_and_never_the_reverse() -> None:
    assert {Permissions.CHANNEL_WRITE, Permissions.CHANNEL_MANAGE} <= (
        equivalent_permission_ids(POST)
    )
    assert POST not in equivalent_permission_ids(Permissions.CHANNEL_WRITE)
    assert equivalent_permission_ids(POST) & POD_USER_PERMISSIONS
    assert not equivalent_permission_ids(POST) & POD_VIEWER_PERMISSIONS


def test_another_pod_never_holds_it_and_making_a_group_confers_nothing() -> None:
    assert not pod_principal_may_hold(POST)
    assert owner_actions_for_resource(ResourceType.CHANNEL) == ()


def test_an_approval_says_what_it_covers() -> None:
    assert permission_scope(POST) == "post in any group channel"
