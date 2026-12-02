from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.uninstall_step_response import UninstallStepResponse


T = TypeVar("T", bound="UninstallBundleResponse")


@_attrs_define
class UninstallBundleResponse:
    """
    Attributes:
        bundle_key (str):
        completed (bool): Every step landed and the install record is gone. False on a dry run, and when a step failed:
            the steps before it are done and no longer recorded, so asking again continues.
        dry_run (bool):
        steps (list[UninstallStepResponse] | Unset):
        warnings (list[str] | Unset):
    """

    bundle_key: str
    completed: bool
    dry_run: bool
    steps: list[UninstallStepResponse] | Unset = UNSET
    warnings: list[str] | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        bundle_key = self.bundle_key

        completed = self.completed

        dry_run = self.dry_run

        steps: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.steps, Unset):
            steps = []
            for steps_item_data in self.steps:
                steps_item = steps_item_data.to_dict()
                steps.append(steps_item)

        warnings: list[str] | Unset = UNSET
        if not isinstance(self.warnings, Unset):
            warnings = self.warnings

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "bundle_key": bundle_key,
                "completed": completed,
                "dry_run": dry_run,
            }
        )
        if steps is not UNSET:
            field_dict["steps"] = steps
        if warnings is not UNSET:
            field_dict["warnings"] = warnings

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.uninstall_step_response import UninstallStepResponse

        d = dict(src_dict)
        bundle_key = d.pop("bundle_key")

        completed = d.pop("completed")

        dry_run = d.pop("dry_run")

        _steps = d.pop("steps", UNSET)
        steps: list[UninstallStepResponse] | Unset = UNSET
        if _steps is not UNSET:
            steps = []
            for steps_item_data in _steps:
                steps_item = UninstallStepResponse.from_dict(steps_item_data)

                steps.append(steps_item)

        warnings = cast(list[str], d.pop("warnings", UNSET))

        uninstall_bundle_response = cls(
            bundle_key=bundle_key,
            completed=completed,
            dry_run=dry_run,
            steps=steps,
            warnings=warnings,
        )

        uninstall_bundle_response.additional_properties = d
        return uninstall_bundle_response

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
