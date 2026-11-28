"""``connector.read``: grantable on a pod connector, held by whoever holds
``connector.use``, and never by another pod."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.core.authorization.approval_wording import permission_scope
from app.core.authorization.context import ResourceType
from app.core.authorization.grants import validate_pod_resource_grant_permissions
from app.core.authorization.permissions import (
    PERMISSION_BY_ID,
    Permissions,
    equivalent_permission_ids,
    pod_principal_may_hold,
)
from app.core.authorization.resource_actions import RESOURCE_ACTIONS
from app.core.domain.errors import DomainError


def test_it_is_a_pod_permission_on_a_connector():
    definition = PERMISSION_BY_ID[Permissions.CONNECTOR_READ]
    assert definition.id == "connector.read"
    assert definition.resource_type == "connector"
    assert definition.scope.value == "POD"
    assert Permissions.CONNECTOR_READ in RESOURCE_ACTIONS[ResourceType.CONNECTOR]


def test_connector_use_satisfies_a_read_and_not_the_other_way():
    assert Permissions.CONNECTOR_USE in equivalent_permission_ids(
        Permissions.CONNECTOR_READ
    )
    assert Permissions.CONNECTOR_READ not in equivalent_permission_ids(
        Permissions.CONNECTOR_USE
    )


def test_a_linked_pod_never_holds_it():
    # It runs calls on this pod's credentials, whatever its name says.
    assert not pod_principal_may_hold(Permissions.CONNECTOR_READ)


def test_an_approval_card_says_what_it_allows():
    assert permission_scope(Permissions.CONNECTOR_READ) == (
        "read through any of this Lemma's connectors"
    )


def test_a_grant_on_a_connector_may_name_it():
    grant = SimpleNamespace(
        resource_type=ResourceType.CONNECTOR,
        resource_name="github",
        permission_ids=[Permissions.CONNECTOR_READ],
    )
    validate_pod_resource_grant_permissions([grant])


def test_a_grant_on_a_table_may_not():
    grant = SimpleNamespace(
        resource_type=ResourceType.DATASTORE_TABLE,
        resource_name="tickets",
        permission_ids=[Permissions.CONNECTOR_READ],
    )
    with pytest.raises(DomainError):
        validate_pod_resource_grant_permissions([grant])
