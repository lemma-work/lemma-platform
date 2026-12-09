from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define

from ..types import UNSET, Unset

T = TypeVar("T", bound="UninstallBundleRequest")


@_attrs_define
class UninstallBundleRequest:
    """
    Attributes:
        drop_data (bool | Unset): Delete the bundle's tables and their rows. Without it a table is kept with its rows
            and detached from the bundle. Default: False.
        dry_run (bool | Unset): Plan only: say what would happen, change nothing. Default: False.
    """

    drop_data: bool | Unset = False
    dry_run: bool | Unset = False

    def to_dict(self) -> dict[str, Any]:
        drop_data = self.drop_data

        dry_run = self.dry_run

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if drop_data is not UNSET:
            field_dict["drop_data"] = drop_data
        if dry_run is not UNSET:
            field_dict["dry_run"] = dry_run

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        drop_data = d.pop("drop_data", UNSET)

        dry_run = d.pop("dry_run", UNSET)

        uninstall_bundle_request = cls(
            drop_data=drop_data,
            dry_run=dry_run,
        )

        return uninstall_bundle_request
