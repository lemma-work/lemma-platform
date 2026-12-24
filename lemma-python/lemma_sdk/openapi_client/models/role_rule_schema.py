from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, cast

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
        hidden_columns (list[str] | Unset): Columns this role never reads, filters, sorts on or writes. Someone with
            several roles reads a column any of them reads.
        read_only_columns (list[str] | Unset): Columns this role reads but never writes.
        reassign (bool | Unset): Hand a row they may change to another member. Default: False.
        see (RoleRuleSchemaSee | Unset): NONE: no rows. OWN: rows they own or are named in by a people column. ALL:
            every row. Default: RoleRuleSchemaSee.OWN.
        unassigned (bool | Unset): Also see rows nobody owns, and claim them. Default: False.
    """

    change: RoleRuleSchemaChange | Unset = RoleRuleSchemaChange.OWN
    hidden_columns: list[str] | Unset = UNSET
    read_only_columns: list[str] | Unset = UNSET
    reassign: bool | Unset = False
    see: RoleRuleSchemaSee | Unset = RoleRuleSchemaSee.OWN
    unassigned: bool | Unset = False
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        change: str | Unset = UNSET
        if not isinstance(self.change, Unset):
            change = self.change.value

        hidden_columns: list[str] | Unset = UNSET
        if not isinstance(self.hidden_columns, Unset):
            hidden_columns = self.hidden_columns

        read_only_columns: list[str] | Unset = UNSET
        if not isinstance(self.read_only_columns, Unset):
            read_only_columns = self.read_only_columns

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
        if hidden_columns is not UNSET:
            field_dict["hidden_columns"] = hidden_columns
        if read_only_columns is not UNSET:
            field_dict["read_only_columns"] = read_only_columns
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

        hidden_columns = cast(list[str], d.pop("hidden_columns", UNSET))

        read_only_columns = cast(list[str], d.pop("read_only_columns", UNSET))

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
            hidden_columns=hidden_columns,
            read_only_columns=read_only_columns,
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
