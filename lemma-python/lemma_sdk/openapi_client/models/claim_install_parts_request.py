from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar

from attrs import define as _attrs_define

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.part_to_forget_request import PartToForgetRequest


T = TypeVar("T", bound="ClaimInstallPartsRequest")


@_attrs_define
class ClaimInstallPartsRequest:
    """
    Attributes:
        all_adopted (bool | Unset): Claim every part the install records as adopted, instead of naming them in `parts`.
            Default: False.
        parts (list[PartToForgetRequest] | Unset): The parts to claim, by kind and name.
    """

    all_adopted: bool | Unset = False
    parts: list[PartToForgetRequest] | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        all_adopted = self.all_adopted

        parts: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.parts, Unset):
            parts = []
            for parts_item_data in self.parts:
                parts_item = parts_item_data.to_dict()
                parts.append(parts_item)

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if all_adopted is not UNSET:
            field_dict["all_adopted"] = all_adopted
        if parts is not UNSET:
            field_dict["parts"] = parts

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.part_to_forget_request import PartToForgetRequest

        d = dict(src_dict)
        all_adopted = d.pop("all_adopted", UNSET)

        _parts = d.pop("parts", UNSET)
        parts: list[PartToForgetRequest] | Unset = UNSET
        if _parts is not UNSET:
            parts = []
            for parts_item_data in _parts:
                parts_item = PartToForgetRequest.from_dict(parts_item_data)

                parts.append(parts_item)

        claim_install_parts_request = cls(
            all_adopted=all_adopted,
            parts=parts,
        )

        return claim_install_parts_request
