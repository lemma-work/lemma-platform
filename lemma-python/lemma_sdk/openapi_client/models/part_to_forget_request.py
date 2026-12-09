from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define

from ..models.part_to_forget_request_kind import PartToForgetRequestKind

T = TypeVar("T", bound="PartToForgetRequest")


@_attrs_define
class PartToForgetRequest:
    """
    Attributes:
        kind (PartToForgetRequestKind):
        name (str):
    """

    kind: PartToForgetRequestKind
    name: str

    def to_dict(self) -> dict[str, Any]:
        kind = self.kind.value

        name = self.name

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "kind": kind,
                "name": name,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        kind = PartToForgetRequestKind(d.pop("kind"))

        name = d.pop("name")

        part_to_forget_request = cls(
            kind=kind,
            name=name,
        )

        return part_to_forget_request
