from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field
from dateutil.parser import isoparse

from ..models.git_credential_response_access import GitCredentialResponseAccess

T = TypeVar("T", bound="GitCredentialResponse")


@_attrs_define
class GitCredentialResponse:
    """
    Attributes:
        access (GitCredentialResponseAccess):
        expires_at (datetime.datetime):
        repository (str):
        token (str): The App's installation token, narrowed to `repository` and `access`. Put it where only the process
            that needs it reads it.
        username (str): What git sends as the user name: `x-access-token`.
    """

    access: GitCredentialResponseAccess
    expires_at: datetime.datetime
    repository: str
    token: str
    username: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        access = self.access.value

        expires_at = self.expires_at.isoformat()

        repository = self.repository

        token = self.token

        username = self.username

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "access": access,
                "expires_at": expires_at,
                "repository": repository,
                "token": token,
                "username": username,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        access = GitCredentialResponseAccess(d.pop("access"))

        expires_at = isoparse(d.pop("expires_at"))

        repository = d.pop("repository")

        token = d.pop("token")

        username = d.pop("username")

        git_credential_response = cls(
            access=access,
            expires_at=expires_at,
            repository=repository,
            token=token,
            username=username,
        )

        git_credential_response.additional_properties = d
        return git_credential_response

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
