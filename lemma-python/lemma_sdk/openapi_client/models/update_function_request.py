from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define

from ..models.function_type import FunctionType
from ..models.resource_visibility import ResourceVisibility
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.function_permissions_replace_request import (
        FunctionPermissionsReplaceRequest,
    )
    from ..models.json_object import JsonObject


T = TypeVar("T", bound="UpdateFunctionRequest")


@_attrs_define
class UpdateFunctionRequest:
    """Request to update a function.

    Attributes:
        assistant_invoke (bool | None | Unset): Offer this function to the Lemma's assistant, or stop. Omit to leave it
            as it is.
        code (None | str | Unset): Updated Python source for the function. When provided, the platform re-analyzes the
            code and refreshes input_schema, output_schema, and config_schema on the returned function.
        config (JsonObject | None | Unset):
        description (None | str | Unset):
        expected_revision_hash (None | str | Unset): The revision_hash this edit was made against. When given and the
            function's live revision is different -- someone else saved in the meantime -- the update is refused with 409
            and nothing changes. Omit to save unconditionally.
        icon_url (None | str | Unset):
        permissions (FunctionPermissionsReplaceRequest | None | Unset): Optional resource grants to REPLACE on this
            function, in the same request. Equivalent to calling the permissions-replace endpoint right after this call —
            grants are keyed by resource_name. Omit the key to leave existing grants alone; an empty grant list revokes
            them.
        type_ (FunctionType | None | Unset):
        visibility (None | ResourceVisibility | Unset):
    """

    assistant_invoke: bool | None | Unset = UNSET
    code: None | str | Unset = UNSET
    config: JsonObject | None | Unset = UNSET
    description: None | str | Unset = UNSET
    expected_revision_hash: None | str | Unset = UNSET
    icon_url: None | str | Unset = UNSET
    permissions: FunctionPermissionsReplaceRequest | None | Unset = UNSET
    type_: FunctionType | None | Unset = UNSET
    visibility: None | ResourceVisibility | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        from ..models.function_permissions_replace_request import (
            FunctionPermissionsReplaceRequest,
        )
        from ..models.json_object import JsonObject

        assistant_invoke: bool | None | Unset
        if isinstance(self.assistant_invoke, Unset):
            assistant_invoke = UNSET
        else:
            assistant_invoke = self.assistant_invoke

        code: None | str | Unset
        if isinstance(self.code, Unset):
            code = UNSET
        else:
            code = self.code

        config: dict[str, Any] | None | Unset
        if isinstance(self.config, Unset):
            config = UNSET
        elif isinstance(self.config, JsonObject):
            config = self.config.to_dict()
        else:
            config = self.config

        description: None | str | Unset
        if isinstance(self.description, Unset):
            description = UNSET
        else:
            description = self.description

        expected_revision_hash: None | str | Unset
        if isinstance(self.expected_revision_hash, Unset):
            expected_revision_hash = UNSET
        else:
            expected_revision_hash = self.expected_revision_hash

        icon_url: None | str | Unset
        if isinstance(self.icon_url, Unset):
            icon_url = UNSET
        else:
            icon_url = self.icon_url

        permissions: dict[str, Any] | None | Unset
        if isinstance(self.permissions, Unset):
            permissions = UNSET
        elif isinstance(self.permissions, FunctionPermissionsReplaceRequest):
            permissions = self.permissions.to_dict()
        else:
            permissions = self.permissions

        type_: None | str | Unset
        if isinstance(self.type_, Unset):
            type_ = UNSET
        elif isinstance(self.type_, FunctionType):
            type_ = self.type_.value
        else:
            type_ = self.type_

        visibility: None | str | Unset
        if isinstance(self.visibility, Unset):
            visibility = UNSET
        elif isinstance(self.visibility, ResourceVisibility):
            visibility = self.visibility.value
        else:
            visibility = self.visibility

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if assistant_invoke is not UNSET:
            field_dict["assistant_invoke"] = assistant_invoke
        if code is not UNSET:
            field_dict["code"] = code
        if config is not UNSET:
            field_dict["config"] = config
        if description is not UNSET:
            field_dict["description"] = description
        if expected_revision_hash is not UNSET:
            field_dict["expected_revision_hash"] = expected_revision_hash
        if icon_url is not UNSET:
            field_dict["icon_url"] = icon_url
        if permissions is not UNSET:
            field_dict["permissions"] = permissions
        if type_ is not UNSET:
            field_dict["type"] = type_
        if visibility is not UNSET:
            field_dict["visibility"] = visibility

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.function_permissions_replace_request import (
            FunctionPermissionsReplaceRequest,
        )
        from ..models.json_object import JsonObject

        d = dict(src_dict)

        def _parse_assistant_invoke(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        assistant_invoke = _parse_assistant_invoke(d.pop("assistant_invoke", UNSET))

        def _parse_code(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        code = _parse_code(d.pop("code", UNSET))

        def _parse_config(data: object) -> JsonObject | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                config_type_0 = JsonObject.from_dict(data)

                return config_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(JsonObject | None | Unset, data)

        config = _parse_config(d.pop("config", UNSET))

        def _parse_description(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        description = _parse_description(d.pop("description", UNSET))

        def _parse_expected_revision_hash(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        expected_revision_hash = _parse_expected_revision_hash(
            d.pop("expected_revision_hash", UNSET)
        )

        def _parse_icon_url(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        icon_url = _parse_icon_url(d.pop("icon_url", UNSET))

        def _parse_permissions(
            data: object,
        ) -> FunctionPermissionsReplaceRequest | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                permissions_type_0 = FunctionPermissionsReplaceRequest.from_dict(data)

                return permissions_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(FunctionPermissionsReplaceRequest | None | Unset, data)

        permissions = _parse_permissions(d.pop("permissions", UNSET))

        def _parse_type_(data: object) -> FunctionType | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                type_type_0 = FunctionType(data)

                return type_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(FunctionType | None | Unset, data)

        type_ = _parse_type_(d.pop("type", UNSET))

        def _parse_visibility(data: object) -> None | ResourceVisibility | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                visibility_type_0 = ResourceVisibility(data)

                return visibility_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(None | ResourceVisibility | Unset, data)

        visibility = _parse_visibility(d.pop("visibility", UNSET))

        update_function_request = cls(
            assistant_invoke=assistant_invoke,
            code=code,
            config=config,
            description=description,
            expected_revision_hash=expected_revision_hash,
            icon_url=icon_url,
            permissions=permissions,
            type_=type_,
            visibility=visibility,
        )

        return update_function_request
