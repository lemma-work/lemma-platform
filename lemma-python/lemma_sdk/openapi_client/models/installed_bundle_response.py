from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field
from dateutil.parser import isoparse

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.installed_part_response import InstalledPartResponse


T = TypeVar("T", bound="InstalledBundleResponse")


@_attrs_define
class InstalledBundleResponse:
    """
    Attributes:
        bundle_key (str): The bundle's pod.json name as a slug: what it is installed as.
        created_at (datetime.datetime):
        part_count (int):
        updated_at (datetime.datetime):
        digest (None | str | Unset):
        installed_by (None | Unset | UUID):
        parts (list[InstalledPartResponse] | Unset): Empty in a listing.
        version (None | str | Unset):
    """

    bundle_key: str
    created_at: datetime.datetime
    part_count: int
    updated_at: datetime.datetime
    digest: None | str | Unset = UNSET
    installed_by: None | Unset | UUID = UNSET
    parts: list[InstalledPartResponse] | Unset = UNSET
    version: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        bundle_key = self.bundle_key

        created_at = self.created_at.isoformat()

        part_count = self.part_count

        updated_at = self.updated_at.isoformat()

        digest: None | str | Unset
        if isinstance(self.digest, Unset):
            digest = UNSET
        else:
            digest = self.digest

        installed_by: None | str | Unset
        if isinstance(self.installed_by, Unset):
            installed_by = UNSET
        elif isinstance(self.installed_by, UUID):
            installed_by = str(self.installed_by)
        else:
            installed_by = self.installed_by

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
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "bundle_key": bundle_key,
                "created_at": created_at,
                "part_count": part_count,
                "updated_at": updated_at,
            }
        )
        if digest is not UNSET:
            field_dict["digest"] = digest
        if installed_by is not UNSET:
            field_dict["installed_by"] = installed_by
        if parts is not UNSET:
            field_dict["parts"] = parts
        if version is not UNSET:
            field_dict["version"] = version

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.installed_part_response import InstalledPartResponse

        d = dict(src_dict)
        bundle_key = d.pop("bundle_key")

        created_at = isoparse(d.pop("created_at"))

        part_count = d.pop("part_count")

        updated_at = isoparse(d.pop("updated_at"))

        def _parse_digest(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        digest = _parse_digest(d.pop("digest", UNSET))

        def _parse_installed_by(data: object) -> None | Unset | UUID:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                installed_by_type_0 = UUID(data)

                return installed_by_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(None | Unset | UUID, data)

        installed_by = _parse_installed_by(d.pop("installed_by", UNSET))

        _parts = d.pop("parts", UNSET)
        parts: list[InstalledPartResponse] | Unset = UNSET
        if _parts is not UNSET:
            parts = []
            for parts_item_data in _parts:
                parts_item = InstalledPartResponse.from_dict(parts_item_data)

                parts.append(parts_item)

        def _parse_version(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        version = _parse_version(d.pop("version", UNSET))

        installed_bundle_response = cls(
            bundle_key=bundle_key,
            created_at=created_at,
            part_count=part_count,
            updated_at=updated_at,
            digest=digest,
            installed_by=installed_by,
            parts=parts,
            version=version,
        )

        installed_bundle_response.additional_properties = d
        return installed_bundle_response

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
