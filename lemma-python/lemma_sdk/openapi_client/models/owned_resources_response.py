from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

T = TypeVar("T", bound="OwnedResourcesResponse")


@_attrs_define
class OwnedResourcesResponse:
    """How much of one kind of resource a person owns here.

    Attributes:
        can_hand_over (bool): Whether you may hand this kind over: you could already change and delete any of them.
        count (int):
        personal_count (int): Of `count`, the ones only that person can see.
        resource_type (str):
    """

    can_hand_over: bool
    count: int
    personal_count: int
    resource_type: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        can_hand_over = self.can_hand_over

        count = self.count

        personal_count = self.personal_count

        resource_type = self.resource_type

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "can_hand_over": can_hand_over,
                "count": count,
                "personal_count": personal_count,
                "resource_type": resource_type,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        can_hand_over = d.pop("can_hand_over")

        count = d.pop("count")

        personal_count = d.pop("personal_count")

        resource_type = d.pop("resource_type")

        owned_resources_response = cls(
            can_hand_over=can_hand_over,
            count=count,
            personal_count=personal_count,
            resource_type=resource_type,
        )

        owned_resources_response.additional_properties = d
        return owned_resources_response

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
