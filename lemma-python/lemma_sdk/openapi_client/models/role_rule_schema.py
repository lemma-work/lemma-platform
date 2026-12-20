from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.role_rule_schema_change import RoleRuleSchemaChange
from ..models.role_rule_schema_see import RoleRuleSchemaSee
from ..types import UNSET, Unset

T = TypeVar("T", bound="RoleRuleSchema")


@_attrs_define
class RoleRuleSchema:
    """What one role sees and changes of a table's rows.

    Attributes:
        change (RoleRuleSchemaChange | Unset): Which rows they may add, edit and delete. Default:
            RoleRuleSchemaChange.OWN.
        reassign (bool | Unset): Hand a row they may change to another member. Default: False.
        see (RoleRuleSchemaSee | Unset): NONE: no rows. OWN: rows they own or are named in by a people column. ALL:
            every row. Default: RoleRuleSchemaSee.OWN.
        unassigned (bool | Unset): Also see rows nobody owns, and claim them. Default: False.
    """

    change: RoleRuleSchemaChange | Unset = RoleRuleSchemaChange.OWN
    reassign: bool | Unset = False
    see: RoleRuleSchemaSee | Unset = RoleRuleSchemaSee.OWN
    unassigned: bool | Unset = False
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        change: str | Unset = UNSET
        if not isinstance(self.change, Unset):
            change = self.change.value

        reassign = self.reassign

        see: str | Unset = UNSET
        if not isinstance(self.see, Unset):
            see = self.see.value

        unassigned = self.unassigned

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if change is not UNSET:
            field_dict["change"] = change
        if reassign is not UNSET:
            field_dict["reassign"] = reassign
        if see is not UNSET:
            field_dict["see"] = see
        if unassigned is not UNSET:
            field_dict["unassigned"] = unassigned

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        _change = d.pop("change", UNSET)
        change: RoleRuleSchemaChange | Unset
        if isinstance(_change, Unset):
            change = UNSET
        else:
            change = RoleRuleSchemaChange(_change)

        reassign = d.pop("reassign", UNSET)

        _see = d.pop("see", UNSET)
        see: RoleRuleSchemaSee | Unset
        if isinstance(_see, Unset):
            see = UNSET
        else:
            see = RoleRuleSchemaSee(_see)

        unassigned = d.pop("unassigned", UNSET)

        role_rule_schema = cls(
            change=change,
            reassign=reassign,
            see=see,
            unassigned=unassigned,
        )

        role_rule_schema.additional_properties = d
        return role_rule_schema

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
