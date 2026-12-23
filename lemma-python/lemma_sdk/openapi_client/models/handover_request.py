from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="HandoverRequest")


@_attrs_define
class HandoverRequest:
    """
    Attributes:
        from_user_id (UUID): Whose work to hand over. They may have left the pod already.
        to_user_id (UUID): The member of this pod who takes it on.
        include_personal (bool | Unset): Also hand over what only that person could see. Refused while they are still in
            the pod. Default: False.
    """

    from_user_id: UUID
    to_user_id: UUID
    include_personal: bool | Unset = False
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from_user_id = str(self.from_user_id)

        to_user_id = str(self.to_user_id)

        include_personal = self.include_personal

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "from_user_id": from_user_id,
                "to_user_id": to_user_id,
            }
        )
        if include_personal is not UNSET:
            field_dict["include_personal"] = include_personal

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        from_user_id = UUID(d.pop("from_user_id"))

        to_user_id = UUID(d.pop("to_user_id"))

        include_personal = d.pop("include_personal", UNSET)

        handover_request = cls(
            from_user_id=from_user_id,
            to_user_id=to_user_id,
            include_personal=include_personal,
        )

        handover_request.additional_properties = d
        return handover_request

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
