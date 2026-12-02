from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define

from ..models.part_to_record_request_kind import PartToRecordRequestKind
from ..models.part_to_record_request_origin import PartToRecordRequestOrigin

T = TypeVar("T", bound="PartToRecordRequest")


@_attrs_define
class PartToRecordRequest:
    """
    Attributes:
        kind (PartToRecordRequestKind):
        name (str):
        origin (PartToRecordRequestOrigin):
    """

    kind: PartToRecordRequestKind
    name: str
    origin: PartToRecordRequestOrigin

    def to_dict(self) -> dict[str, Any]:
        kind = self.kind.value

        name = self.name

        origin = self.origin.value

        field_dict: dict[str, Any] = {}

        field_dict.update(
            {
                "kind": kind,
                "name": name,
                "origin": origin,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        kind = PartToRecordRequestKind(d.pop("kind"))

        name = d.pop("name")

        origin = PartToRecordRequestOrigin(d.pop("origin"))

        part_to_record_request = cls(
            kind=kind,
            name=name,
            origin=origin,
        )

        return part_to_record_request
