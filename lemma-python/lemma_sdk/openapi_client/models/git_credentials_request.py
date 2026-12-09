from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.git_credentials_request_access import GitCredentialsRequestAccess
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.git_credentials_request_permissions_type_0 import (
        GitCredentialsRequestPermissionsType0,
    )


T = TypeVar("T", bound="GitCredentialsRequest")


@_attrs_define
class GitCredentialsRequest:
    """
    Attributes:
        connector (str): The pod connector whose GitHub account or App `git` and `gh` use, e.g. `github`. On a pod
            machine only a connector that acts as the organization's GitHub App is accepted: a person's account token would
            be readable by everyone who can use the machine.
        access (GitCredentialsRequestAccess | Unset): `read` needs `connector.read` and, for a connector that acts as
            the organization's GitHub App, gets a token that can only read. `write` can also push and open pull requests. A
            connector that runs as a person's account always needs `connector.use`: its token cannot be narrowed. An App
            token lasts an hour and is not renewed while the process runs; a service gets a fresh one when it is started
            again. Default: GitCredentialsRequestAccess.READ.
        permissions (GitCredentialsRequestPermissionsType0 | None | Unset): Further permissions for a GitHub App token,
            beyond `contents` (and `pull_requests` to write), e.g. `{"issues": "write"}`. Only `actions`, `checks`,
            `deployments`, `issues`, `pull_requests`, `statuses`; `write` needs `access: write`. Refused with
            `GIT_CREDENTIALS_PERMISSION_NOT_GRANTED` when the installation has not granted the App that permission. Ignored
            for a connector that runs as a person's account, whose token cannot be narrowed.
        repositories (list[str] | None | Unset): `owner/repo`, one owner. Required for a connector that acts as the
            GitHub App: its token reaches only these.
    """

    connector: str
    access: GitCredentialsRequestAccess | Unset = GitCredentialsRequestAccess.READ
    permissions: GitCredentialsRequestPermissionsType0 | None | Unset = UNSET
    repositories: list[str] | None | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.git_credentials_request_permissions_type_0 import (
            GitCredentialsRequestPermissionsType0,
        )

        connector = self.connector

        access: str | Unset = UNSET
        if not isinstance(self.access, Unset):
            access = self.access.value

        permissions: dict[str, Any] | None | Unset
        if isinstance(self.permissions, Unset):
            permissions = UNSET
        elif isinstance(self.permissions, GitCredentialsRequestPermissionsType0):
            permissions = self.permissions.to_dict()
        else:
            permissions = self.permissions

        repositories: list[str] | None | Unset
        if isinstance(self.repositories, Unset):
            repositories = UNSET
        elif isinstance(self.repositories, list):
            repositories = self.repositories

        else:
            repositories = self.repositories

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "connector": connector,
            }
        )
        if access is not UNSET:
            field_dict["access"] = access
        if permissions is not UNSET:
            field_dict["permissions"] = permissions
        if repositories is not UNSET:
            field_dict["repositories"] = repositories

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.git_credentials_request_permissions_type_0 import (
            GitCredentialsRequestPermissionsType0,
        )

        d = dict(src_dict)
        connector = d.pop("connector")

        _access = d.pop("access", UNSET)
        access: GitCredentialsRequestAccess | Unset
        if isinstance(_access, Unset):
            access = UNSET
        else:
            access = GitCredentialsRequestAccess(_access)

        def _parse_permissions(
            data: object,
        ) -> GitCredentialsRequestPermissionsType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                permissions_type_0 = GitCredentialsRequestPermissionsType0.from_dict(
                    data
                )

                return permissions_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(GitCredentialsRequestPermissionsType0 | None | Unset, data)

        permissions = _parse_permissions(d.pop("permissions", UNSET))

        def _parse_repositories(data: object) -> list[str] | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                repositories_type_0 = cast(list[str], data)

                return repositories_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(list[str] | None | Unset, data)

        repositories = _parse_repositories(d.pop("repositories", UNSET))

        git_credentials_request = cls(
            connector=connector,
            access=access,
            permissions=permissions,
            repositories=repositories,
        )

        git_credentials_request.additional_properties = d
        return git_credentials_request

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
