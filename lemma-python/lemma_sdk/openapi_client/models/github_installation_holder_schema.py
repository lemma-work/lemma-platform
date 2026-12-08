from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import Any, TypeVar, cast
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field
from dateutil.parser import isoparse

from ..types import UNSET, Unset

T = TypeVar("T", bound="GithubInstallationHolderSchema")


@_attrs_define
class GithubInstallationHolderSchema:
    """One Lemma organization holding a GitHub App installation.

    Attributes:
        bound_at (datetime.datetime):
        is_this_organization (bool):
        organization_id (UUID):
        proven (bool): Whether somebody proved control of it for this organization. False only for a binding derived
            before proof existed.
        backing_checked_at (datetime.datetime | None | Unset): When it was last checked that one of the organization's
            installation managers is still an admin of it on GitHub.
        organization_name (None | str | Unset):
    """

    bound_at: datetime.datetime
    is_this_organization: bool
    organization_id: UUID
    proven: bool
    backing_checked_at: datetime.datetime | None | Unset = UNSET
    organization_name: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        bound_at = self.bound_at.isoformat()

        is_this_organization = self.is_this_organization

        organization_id = str(self.organization_id)

        proven = self.proven

        backing_checked_at: None | str | Unset
        if isinstance(self.backing_checked_at, Unset):
            backing_checked_at = UNSET
        elif isinstance(self.backing_checked_at, datetime.datetime):
            backing_checked_at = self.backing_checked_at.isoformat()
        else:
            backing_checked_at = self.backing_checked_at

        organization_name: None | str | Unset
        if isinstance(self.organization_name, Unset):
            organization_name = UNSET
        else:
            organization_name = self.organization_name

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "bound_at": bound_at,
                "is_this_organization": is_this_organization,
                "organization_id": organization_id,
                "proven": proven,
            }
        )
        if backing_checked_at is not UNSET:
            field_dict["backing_checked_at"] = backing_checked_at
        if organization_name is not UNSET:
            field_dict["organization_name"] = organization_name

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        bound_at = isoparse(d.pop("bound_at"))

        is_this_organization = d.pop("is_this_organization")

        organization_id = UUID(d.pop("organization_id"))

        proven = d.pop("proven")

        def _parse_backing_checked_at(data: object) -> datetime.datetime | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                backing_checked_at_type_0 = isoparse(data)

                return backing_checked_at_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(datetime.datetime | None | Unset, data)

        backing_checked_at = _parse_backing_checked_at(
            d.pop("backing_checked_at", UNSET)
        )

        def _parse_organization_name(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        organization_name = _parse_organization_name(d.pop("organization_name", UNSET))

        github_installation_holder_schema = cls(
            bound_at=bound_at,
            is_this_organization=is_this_organization,
            organization_id=organization_id,
            proven=proven,
            backing_checked_at=backing_checked_at,
            organization_name=organization_name,
        )

        github_installation_holder_schema.additional_properties = d
        return github_installation_holder_schema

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
