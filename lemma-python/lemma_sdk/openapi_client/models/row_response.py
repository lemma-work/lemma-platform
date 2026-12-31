from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.session_response import SessionResponse


T = TypeVar("T", bound="RowResponse")


@_attrs_define
class RowResponse:
    """
    Attributes:
        ok (bool | Unset):  Default: True.
        secret (None | str | Unset): Only when new: keep it to come back. Null means keep the one you have.
        session (None | SessionResponse | Unset): Only when new: credentials to continue chatting.
    """

    ok: bool | Unset = True
    secret: None | str | Unset = UNSET
    session: None | SessionResponse | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.session_response import SessionResponse

        ok = self.ok

        secret: None | str | Unset
        if isinstance(self.secret, Unset):
            secret = UNSET
        else:
            secret = self.secret

        session: dict[str, Any] | None | Unset
        if isinstance(self.session, Unset):
            session = UNSET
        elif isinstance(self.session, SessionResponse):
            session = self.session.to_dict()
        else:
            session = self.session

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if ok is not UNSET:
            field_dict["ok"] = ok
        if secret is not UNSET:
            field_dict["secret"] = secret
        if session is not UNSET:
            field_dict["session"] = session

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.session_response import SessionResponse

        d = dict(src_dict)
        ok = d.pop("ok", UNSET)

        def _parse_secret(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        secret = _parse_secret(d.pop("secret", UNSET))

        def _parse_session(data: object) -> None | SessionResponse | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                session_type_0 = SessionResponse.from_dict(data)

                return session_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(None | SessionResponse | Unset, data)

        session = _parse_session(d.pop("session", UNSET))

        row_response = cls(
            ok=ok,
            secret=secret,
            session=session,
        )

        row_response.additional_properties = d
        return row_response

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
