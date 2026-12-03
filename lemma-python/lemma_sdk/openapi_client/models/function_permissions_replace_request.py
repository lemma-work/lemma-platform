from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.function_resource_permission_request import (
        FunctionResourcePermissionRequest,
    )


T = TypeVar("T", bound="FunctionPermissionsReplaceRequest")


@_attrs_define
class FunctionPermissionsReplaceRequest:
    """
    Attributes:
        grants (list[FunctionResourcePermissionRequest] | Unset):
        hold_missing_tables (bool | Unset): Hold each grant on a table the pod does not have yet, instead of refusing
            the request: it is granted when a pod-wide table of that name is created. Held grants are replaced like the
            rest, so a replace that no longer names the table stops waiting for it. Without it, a grant on an unknown table
            is a 400. Default: False.
    """

    grants: list[FunctionResourcePermissionRequest] | Unset = UNSET
    hold_missing_tables: bool | Unset = False
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        grants: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.grants, Unset):
            grants = []
            for grants_item_data in self.grants:
                grants_item = grants_item_data.to_dict()
                grants.append(grants_item)

        hold_missing_tables = self.hold_missing_tables

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if grants is not UNSET:
            field_dict["grants"] = grants
        if hold_missing_tables is not UNSET:
            field_dict["hold_missing_tables"] = hold_missing_tables

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.function_resource_permission_request import (
            FunctionResourcePermissionRequest,
        )

        d = dict(src_dict)
        _grants = d.pop("grants", UNSET)
        grants: list[FunctionResourcePermissionRequest] | Unset = UNSET
        if _grants is not UNSET:
            grants = []
            for grants_item_data in _grants:
                grants_item = FunctionResourcePermissionRequest.from_dict(
                    grants_item_data
                )

                grants.append(grants_item)

        hold_missing_tables = d.pop("hold_missing_tables", UNSET)

        function_permissions_replace_request = cls(
            grants=grants,
            hold_missing_tables=hold_missing_tables,
        )

        function_permissions_replace_request.additional_properties = d
        return function_permissions_replace_request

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
