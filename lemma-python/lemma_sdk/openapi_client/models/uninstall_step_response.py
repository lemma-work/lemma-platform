from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.uninstall_step_response_action import UninstallStepResponseAction
from ..models.uninstall_step_response_kind import UninstallStepResponseKind
from ..models.uninstall_step_response_status import UninstallStepResponseStatus
from ..types import UNSET, Unset

T = TypeVar("T", bound="UninstallStepResponse")


@_attrs_define
class UninstallStepResponse:
    """
    Attributes:
        action (UninstallStepResponseAction):
        kind (UninstallStepResponseKind):
        name (str):
        reason (str):
        status (UninstallStepResponseStatus): PLANNED on a dry run. KEPT: a part planned for deletion that was changed
            (or made again under the same name) after the plan was made, so it was left as it is; `error` says so.
        error (None | str | Unset):
    """

    action: UninstallStepResponseAction
    kind: UninstallStepResponseKind
    name: str
    reason: str
    status: UninstallStepResponseStatus
    error: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        action = self.action.value

        kind = self.kind.value

        name = self.name

        reason = self.reason

        status = self.status.value

        error: None | str | Unset
        if isinstance(self.error, Unset):
            error = UNSET
        else:
            error = self.error

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "action": action,
                "kind": kind,
                "name": name,
                "reason": reason,
                "status": status,
            }
        )
        if error is not UNSET:
            field_dict["error"] = error

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        action = UninstallStepResponseAction(d.pop("action"))

        kind = UninstallStepResponseKind(d.pop("kind"))

        name = d.pop("name")

        reason = d.pop("reason")

        status = UninstallStepResponseStatus(d.pop("status"))

        def _parse_error(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        error = _parse_error(d.pop("error", UNSET))

        uninstall_step_response = cls(
            action=action,
            kind=kind,
            name=name,
            reason=reason,
            status=status,
            error=error,
        )

        uninstall_step_response.additional_properties = d
        return uninstall_step_response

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
