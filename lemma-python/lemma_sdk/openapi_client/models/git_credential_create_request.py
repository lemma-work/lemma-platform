from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.git_credential_create_request_access import (
    GitCredentialCreateRequestAccess,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="GitCredentialCreateRequest")


@_attrs_define
class GitCredentialCreateRequest:
    """
    Attributes:
        repository (str): The one `owner/repo` the token is for.
        access (GitCredentialCreateRequestAccess | Unset): `read` needs `connector.read` and can only read code. `write`
            needs `connector.use` and can also push and open pull requests. Default: GitCredentialCreateRequestAccess.READ.
    """

    repository: str
    access: GitCredentialCreateRequestAccess | Unset = (
        GitCredentialCreateRequestAccess.READ
    )
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        repository = self.repository

        access: str | Unset = UNSET
        if not isinstance(self.access, Unset):
            access = self.access.value

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "repository": repository,
            }
        )
        if access is not UNSET:
            field_dict["access"] = access

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        repository = d.pop("repository")

        _access = d.pop("access", UNSET)
        access: GitCredentialCreateRequestAccess | Unset
        if isinstance(_access, Unset):
            access = UNSET
        else:
            access = GitCredentialCreateRequestAccess(_access)

        git_credential_create_request = cls(
            repository=repository,
            access=access,
        )

        git_credential_create_request.additional_properties = d
        return git_credential_create_request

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
