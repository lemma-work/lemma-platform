"""``channel.notify_member``: software telling one named member something.

``POST /pods/{pod}/members/{member}/notices`` asks for it. A named function or
agent can be granted it on the pod (named ``/``), and nowhere else; people hold
it through ``channel.write`` -- and through ``channel.manage``, which names it
itself because implication reads one level -- and never the other way round.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from app.core.authorization.context import ResourceType
from app.core.authorization.grants import validate_pod_resource_grant_permissions
from app.core.authorization.permissions import (
    PERMISSION_BY_ID,
    POD_USER_PERMISSIONS,
    POD_VIEWER_PERMISSIONS,
    PermissionScope,
    Permissions,
    equivalent_permission_ids,
    pod_principal_may_hold,
)
from app.core.authorization.resource_actions import RESOURCE_ACTIONS
from app.core.domain.errors import BadRequestError

pytestmark = pytest.mark.unit

NOTIFY_MEMBER = Permissions.CHANNEL_NOTIFY_MEMBER


@dataclass(frozen=True)
class _Grant:
    resource_type: ResourceType
    resource_name: str
    permission_ids: list[str]


def test_it_is_a_pod_permission_grantable_on_the_pod() -> None:
    assert NOTIFY_MEMBER == "channel.notify_member"
    assert PERMISSION_BY_ID[NOTIFY_MEMBER].scope is PermissionScope.POD
    assert NOTIFY_MEMBER in RESOURCE_ACTIONS[ResourceType.POD]
    validate_pod_resource_grant_permissions(
        [_Grant(ResourceType.POD, "/", [NOTIFY_MEMBER])]
    )


def test_it_is_refused_on_a_channel() -> None:
    with pytest.raises(BadRequestError) as refused:
        validate_pod_resource_grant_permissions(
            [_Grant(ResourceType.CHANNEL, "c", [NOTIFY_MEMBER])]
        )
    assert refused.value.code == "PERMISSION_RESOURCE_TYPE_MISMATCH"


def test_people_hold_it_through_channel_write_and_never_the_reverse() -> None:
    assert {Permissions.CHANNEL_WRITE, Permissions.CHANNEL_MANAGE} <= (
        equivalent_permission_ids(NOTIFY_MEMBER)
    )
    assert NOTIFY_MEMBER not in equivalent_permission_ids(Permissions.CHANNEL_WRITE)
    # Nor does it stand in for telling oneself something, or posting.
    assert NOTIFY_MEMBER not in equivalent_permission_ids(
        Permissions.CHANNEL_NOTIFY_SELF
    )
    assert NOTIFY_MEMBER not in equivalent_permission_ids(Permissions.CHANNEL_POST)
    # A member who writes in channels passes the invoker ceiling; a viewer,
    # who writes nowhere, does not.
    assert equivalent_permission_ids(NOTIFY_MEMBER) & POD_USER_PERMISSIONS
    assert not equivalent_permission_ids(NOTIFY_MEMBER) & POD_VIEWER_PERMISSIONS


def test_another_pod_never_holds_it() -> None:
    assert not pod_principal_may_hold(NOTIFY_MEMBER)
