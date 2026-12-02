from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.part_to_forget_request import PartToForgetRequest
    from ..models.part_to_record_request import PartToRecordRequest


T = TypeVar("T", bound="RecordInstallPartsRequest")


@_attrs_define
class RecordInstallPartsRequest:
    """
    Attributes:
        digest (None | str | Unset):
        forget (list[PartToForgetRequest] | Unset): Parts no longer the bundle's -- removed, or a table detached, by an
            upgrade done outside the server's import. Their records go, so a later uninstall does not act on them and no
            other bundle's part of the same name is counted as held by this one. A part not recorded is ignored.
        parts (list[PartToRecordRequest] | Unset):
        version (None | str | Unset):
    """

    digest: None | str | Unset = UNSET
    forget: list[PartToForgetRequest] | Unset = UNSET
    parts: list[PartToRecordRequest] | Unset = UNSET
    version: None | str | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        digest: None | str | Unset
        if isinstance(self.digest, Unset):
            digest = UNSET
        else:
            digest = self.digest

        forget: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.forget, Unset):
            forget = []
            for forget_item_data in self.forget:
                forget_item = forget_item_data.to_dict()
                forget.append(forget_item)

        parts: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.parts, Unset):
            parts = []
            for parts_item_data in self.parts:
                parts_item = parts_item_data.to_dict()
                parts.append(parts_item)

        version: None | str | Unset
        if isinstance(self.version, Unset):
            version = UNSET
        else:
            version = self.version

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if digest is not UNSET:
            field_dict["digest"] = digest
        if forget is not UNSET:
            field_dict["forget"] = forget
        if parts is not UNSET:
            field_dict["parts"] = parts
        if version is not UNSET:
            field_dict["version"] = version

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.part_to_forget_request import PartToForgetRequest
        from ..models.part_to_record_request import PartToRecordRequest

        d = dict(src_dict)

        def _parse_digest(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        digest = _parse_digest(d.pop("digest", UNSET))

        _forget = d.pop("forget", UNSET)
        forget: list[PartToForgetRequest] | Unset = UNSET
        if _forget is not UNSET:
            forget = []
            for forget_item_data in _forget:
                forget_item = PartToForgetRequest.from_dict(forget_item_data)

                forget.append(forget_item)

        _parts = d.pop("parts", UNSET)
        parts: list[PartToRecordRequest] | Unset = UNSET
        if _parts is not UNSET:
            parts = []
            for parts_item_data in _parts:
                parts_item = PartToRecordRequest.from_dict(parts_item_data)

                parts.append(parts_item)

        def _parse_version(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        version = _parse_version(d.pop("version", UNSET))

        record_install_parts_request = cls(
            digest=digest,
            forget=forget,
            parts=parts,
            version=version,
        )

        return record_install_parts_request
