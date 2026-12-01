from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import Any, TypeVar, cast
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field
from dateutil.parser import isoparse

from ..models.installed_part_response_kind import InstalledPartResponseKind
from ..models.installed_part_response_origin import InstalledPartResponseOrigin
from ..types import UNSET, Unset

T = TypeVar("T", bound="InstalledPartResponse")


@_attrs_define
class InstalledPartResponse:
    """
    Attributes:
        created_at (datetime.datetime):
        kind (InstalledPartResponseKind):
        name (str):
        origin (InstalledPartResponseOrigin): created: the bundle made this part or wrote its content. adopted: it was
            already in the pod and the bundle left it as it was.
        content_hash (None | str | Unset): The part's fingerprint when it was recorded. A part whose fingerprint has
            changed since was edited, and an upgrade or uninstall keeps it.
        edited (bool | None | Unset): Whether the part's fingerprint now differs from the recorded one (somebody changed
            it since), or the part of that name is another one, made again after the install. An upgrade keeps an edited
            part as it is rather than rewriting it. Null when the pod no longer has it.
        present (bool | None | Unset): Whether the pod still has the part. Null in a parts listing that did not check.
        resource_id (None | Unset | UUID):
    """

    created_at: datetime.datetime
    kind: InstalledPartResponseKind
    name: str
    origin: InstalledPartResponseOrigin
    content_hash: None | str | Unset = UNSET
    edited: bool | None | Unset = UNSET
    present: bool | None | Unset = UNSET
    resource_id: None | Unset | UUID = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        created_at = self.created_at.isoformat()

        kind = self.kind.value

        name = self.name

        origin = self.origin.value

        content_hash: None | str | Unset
        if isinstance(self.content_hash, Unset):
            content_hash = UNSET
        else:
            content_hash = self.content_hash

        edited: bool | None | Unset
        if isinstance(self.edited, Unset):
            edited = UNSET
        else:
            edited = self.edited

        present: bool | None | Unset
        if isinstance(self.present, Unset):
            present = UNSET
        else:
            present = self.present

        resource_id: None | str | Unset
        if isinstance(self.resource_id, Unset):
            resource_id = UNSET
        elif isinstance(self.resource_id, UUID):
            resource_id = str(self.resource_id)
        else:
            resource_id = self.resource_id

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "created_at": created_at,
                "kind": kind,
                "name": name,
                "origin": origin,
            }
        )
        if content_hash is not UNSET:
            field_dict["content_hash"] = content_hash
        if edited is not UNSET:
            field_dict["edited"] = edited
        if present is not UNSET:
            field_dict["present"] = present
        if resource_id is not UNSET:
            field_dict["resource_id"] = resource_id

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        created_at = isoparse(d.pop("created_at"))

        kind = InstalledPartResponseKind(d.pop("kind"))

        name = d.pop("name")

        origin = InstalledPartResponseOrigin(d.pop("origin"))

        def _parse_content_hash(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        content_hash = _parse_content_hash(d.pop("content_hash", UNSET))

        def _parse_edited(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        edited = _parse_edited(d.pop("edited", UNSET))

        def _parse_present(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        present = _parse_present(d.pop("present", UNSET))

        def _parse_resource_id(data: object) -> None | Unset | UUID:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                resource_id_type_0 = UUID(data)

                return resource_id_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(None | Unset | UUID, data)

        resource_id = _parse_resource_id(d.pop("resource_id", UNSET))

        installed_part_response = cls(
            created_at=created_at,
            kind=kind,
            name=name,
            origin=origin,
            content_hash=content_hash,
            edited=edited,
            present=present,
            resource_id=resource_id,
        )

        installed_part_response.additional_properties = d
        return installed_part_response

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
