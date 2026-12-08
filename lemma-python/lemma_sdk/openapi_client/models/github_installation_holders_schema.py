from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.github_installation_holder_schema import (
        GithubInstallationHolderSchema,
    )


T = TypeVar("T", bound="GithubInstallationHoldersSchema")


@_attrs_define
class GithubInstallationHoldersSchema:
    """Every Lemma organization a GitHub App installation serves.

    Attributes:
        items (list[GithubInstallationHolderSchema] | Unset):
    """

    items: list[GithubInstallationHolderSchema] | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        items: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.items, Unset):
            items = []
            for items_item_data in self.items:
                items_item = items_item_data.to_dict()
                items.append(items_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if items is not UNSET:
            field_dict["items"] = items

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.github_installation_holder_schema import (
            GithubInstallationHolderSchema,
        )

        d = dict(src_dict)
        _items = d.pop("items", UNSET)
        items: list[GithubInstallationHolderSchema] | Unset = UNSET
        if _items is not UNSET:
            items = []
            for items_item_data in _items:
                items_item = GithubInstallationHolderSchema.from_dict(items_item_data)

                items.append(items_item)

        github_installation_holders_schema = cls(
            items=items,
        )

        github_installation_holders_schema.additional_properties = d
        return github_installation_holders_schema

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
