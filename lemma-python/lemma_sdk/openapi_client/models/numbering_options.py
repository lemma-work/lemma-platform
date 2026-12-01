from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, cast

from attrs import define as _attrs_define

from ..types import UNSET, Unset

T = TypeVar("T", bound="NumberingOptions")


@_attrs_define
class NumberingOptions:
    """How a numbered column formats and scopes the numbers it hands out.

    Attributes:
        pad (int | Unset): Zero-pad the number to at least this many digits: 5 gives '00042'. Zero pads nothing. TEXT
            columns only. Default: 0.
        prefix (str | Unset): Text put before every number, e.g. 'INV-'. TEXT columns only. Default: ''.
        scope_column (None | str | Unset): Number each value of this other column separately (tickets per project). Rows
            with no value in it share one sequence of their own. A TEXT, ENUM, FILE_PATH, INTEGER, BOOLEAN, UUID or USER
            column.
    """

    pad: int | Unset = 0
    prefix: str | Unset = ""
    scope_column: None | str | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        pad = self.pad

        prefix = self.prefix

        scope_column: None | str | Unset
        if isinstance(self.scope_column, Unset):
            scope_column = UNSET
        else:
            scope_column = self.scope_column

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if pad is not UNSET:
            field_dict["pad"] = pad
        if prefix is not UNSET:
            field_dict["prefix"] = prefix
        if scope_column is not UNSET:
            field_dict["scope_column"] = scope_column

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        pad = d.pop("pad", UNSET)

        prefix = d.pop("prefix", UNSET)

        def _parse_scope_column(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        scope_column = _parse_scope_column(d.pop("scope_column", UNSET))

        numbering_options = cls(
            pad=pad,
            prefix=prefix,
            scope_column=scope_column,
        )

        return numbering_options
