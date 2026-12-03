from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.agent_resource_permission_response import (
        AgentResourcePermissionResponse,
    )
    from ..models.waiting_table_grant_response import WaitingTableGrantResponse


T = TypeVar("T", bound="AgentPermissionsResponse")


@_attrs_define
class AgentPermissionsResponse:
    """
    Attributes:
        agent_id (UUID):
        agent_name (str):
        grants (list[AgentResourcePermissionResponse] | Unset):
        waiting (list[WaitingTableGrantResponse] | Unset): Grants held for tables the pod does not have yet. Filled in
            on a replace with hold_missing_tables; empty otherwise.
    """

    agent_id: UUID
    agent_name: str
    grants: list[AgentResourcePermissionResponse] | Unset = UNSET
    waiting: list[WaitingTableGrantResponse] | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        agent_id = str(self.agent_id)

        agent_name = self.agent_name

        grants: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.grants, Unset):
            grants = []
            for grants_item_data in self.grants:
                grants_item = grants_item_data.to_dict()
                grants.append(grants_item)

        waiting: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.waiting, Unset):
            waiting = []
            for waiting_item_data in self.waiting:
                waiting_item = waiting_item_data.to_dict()
                waiting.append(waiting_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "agent_id": agent_id,
                "agent_name": agent_name,
            }
        )
        if grants is not UNSET:
            field_dict["grants"] = grants
        if waiting is not UNSET:
            field_dict["waiting"] = waiting

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.agent_resource_permission_response import (
            AgentResourcePermissionResponse,
        )
        from ..models.waiting_table_grant_response import WaitingTableGrantResponse

        d = dict(src_dict)
        agent_id = UUID(d.pop("agent_id"))

        agent_name = d.pop("agent_name")

        _grants = d.pop("grants", UNSET)
        grants: list[AgentResourcePermissionResponse] | Unset = UNSET
        if _grants is not UNSET:
            grants = []
            for grants_item_data in _grants:
                grants_item = AgentResourcePermissionResponse.from_dict(
                    grants_item_data
                )

                grants.append(grants_item)

        _waiting = d.pop("waiting", UNSET)
        waiting: list[WaitingTableGrantResponse] | Unset = UNSET
        if _waiting is not UNSET:
            waiting = []
            for waiting_item_data in _waiting:
                waiting_item = WaitingTableGrantResponse.from_dict(waiting_item_data)

                waiting.append(waiting_item)

        agent_permissions_response = cls(
            agent_id=agent_id,
            agent_name=agent_name,
            grants=grants,
            waiting=waiting,
        )

        agent_permissions_response.additional_properties = d
        return agent_permissions_response

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
