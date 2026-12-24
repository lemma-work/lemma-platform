from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field

if TYPE_CHECKING:
    from ..models.owned_resources_response import OwnedResourcesResponse


T = TypeVar("T", bound="MemberWorkResponse")


@_attrs_define
class MemberWorkResponse:
    """What a person owns in this pod.

    Attributes:
        is_member (bool): Whether they are still in this pod.
        resources (list[OwnedResourcesResponse]):
        user_id (UUID):
    """

    is_member: bool
    resources: list[OwnedResourcesResponse]
    user_id: UUID
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        is_member = self.is_member

        resources = []
        for resources_item_data in self.resources:
            resources_item = resources_item_data.to_dict()
            resources.append(resources_item)

        user_id = str(self.user_id)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "is_member": is_member,
                "resources": resources,
                "user_id": user_id,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.owned_resources_response import OwnedResourcesResponse

        d = dict(src_dict)
        is_member = d.pop("is_member")

        resources = []
        _resources = d.pop("resources")
        for resources_item_data in _resources:
            resources_item = OwnedResourcesResponse.from_dict(resources_item_data)

            resources.append(resources_item)

        user_id = UUID(d.pop("user_id"))

        member_work_response = cls(
            is_member=is_member,
            resources=resources,
            user_id=user_id,
        )

        member_work_response.additional_properties = d
        return member_work_response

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
