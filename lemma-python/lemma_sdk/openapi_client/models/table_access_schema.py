from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.role_rule_schema import RoleRuleSchema
    from ..models.table_access_schema_roles import TableAccessSchemaRoles


T = TypeVar("T", bound="TableAccessSchema")


@_attrs_define
class TableAccessSchema:
    """Which rows and columns of a table each role sees and changes.

    Read with `mode=OWN` (the default) a call returns only the caller's own
    and people-column rows, whatever these rules allow; `mode=VISIBLE` returns
    everything they allow.

        Attributes:
            everyone (RoleRuleSchema | Unset): What one role sees and changes of a table's rows.
            owner_sees_all (bool | Unset): The table's owner sees and changes every row. Default: True.
            people_columns (list[str] | Unset): USER columns whose person counts as owning the row, e.g. `assignee`.
            roles (TableAccessSchemaRoles | Unset): Per role, by name (POD_ADMIN, POD_EDITOR, or a custom role's name).
                Someone with several roles gets the union.
    """

    everyone: RoleRuleSchema | Unset = UNSET
    owner_sees_all: bool | Unset = True
    people_columns: list[str] | Unset = UNSET
    roles: TableAccessSchemaRoles | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        everyone: dict[str, Any] | Unset = UNSET
        if not isinstance(self.everyone, Unset):
            everyone = self.everyone.to_dict()

        owner_sees_all = self.owner_sees_all

        people_columns: list[str] | Unset = UNSET
        if not isinstance(self.people_columns, Unset):
            people_columns = self.people_columns

        roles: dict[str, Any] | Unset = UNSET
        if not isinstance(self.roles, Unset):
            roles = self.roles.to_dict()

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if everyone is not UNSET:
            field_dict["everyone"] = everyone
        if owner_sees_all is not UNSET:
            field_dict["owner_sees_all"] = owner_sees_all
        if people_columns is not UNSET:
            field_dict["people_columns"] = people_columns
        if roles is not UNSET:
            field_dict["roles"] = roles

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.role_rule_schema import RoleRuleSchema
        from ..models.table_access_schema_roles import TableAccessSchemaRoles

        d = dict(src_dict)
        _everyone = d.pop("everyone", UNSET)
        everyone: RoleRuleSchema | Unset
        if isinstance(_everyone, Unset):
            everyone = UNSET
        else:
            everyone = RoleRuleSchema.from_dict(_everyone)

        owner_sees_all = d.pop("owner_sees_all", UNSET)

        people_columns = cast(list[str], d.pop("people_columns", UNSET))

        _roles = d.pop("roles", UNSET)
        roles: TableAccessSchemaRoles | Unset
        if isinstance(_roles, Unset):
            roles = UNSET
        else:
            roles = TableAccessSchemaRoles.from_dict(_roles)

        table_access_schema = cls(
            everyone=everyone,
            owner_sees_all=owner_sees_all,
            people_columns=people_columns,
            roles=roles,
        )

        table_access_schema.additional_properties = d
        return table_access_schema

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
