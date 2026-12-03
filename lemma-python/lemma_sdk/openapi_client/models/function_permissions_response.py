from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.function_resource_permission_response import (
        FunctionResourcePermissionResponse,
    )
    from ..models.waiting_table_grant_response import WaitingTableGrantResponse


T = TypeVar("T", bound="FunctionPermissionsResponse")


@_attrs_define
class FunctionPermissionsResponse:
    """
    Attributes:
        function_id (UUID):
        function_name (str):
        grants (list[FunctionResourcePermissionResponse] | Unset):
        waiting (list[WaitingTableGrantResponse] | Unset): Grants held for tables the pod does not have yet. Filled in
            on a replace with hold_missing_tables; empty otherwise.
    """

    function_id: UUID
    function_name: str
    grants: list[FunctionResourcePermissionResponse] | Unset = UNSET
    waiting: list[WaitingTableGrantResponse] | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        function_id = str(self.function_id)

        function_name = self.function_name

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
                "function_id": function_id,
                "function_name": function_name,
            }
        )
        if grants is not UNSET:
            field_dict["grants"] = grants
        if waiting is not UNSET:
            field_dict["waiting"] = waiting

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.function_resource_permission_response import (
            FunctionResourcePermissionResponse,
        )
        from ..models.waiting_table_grant_response import WaitingTableGrantResponse

        d = dict(src_dict)
        function_id = UUID(d.pop("function_id"))

        function_name = d.pop("function_name")

        _grants = d.pop("grants", UNSET)
        grants: list[FunctionResourcePermissionResponse] | Unset = UNSET
        if _grants is not UNSET:
            grants = []
            for grants_item_data in _grants:
                grants_item = FunctionResourcePermissionResponse.from_dict(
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

        function_permissions_response = cls(
            function_id=function_id,
            function_name=function_name,
            grants=grants,
            waiting=waiting,
        )

        function_permissions_response.additional_properties = d
        return function_permissions_response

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
