from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import Any, TypeVar, cast
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field
from dateutil.parser import isoparse

from ..types import UNSET, Unset

T = TypeVar("T", bound="EnrolmentResponse")


@_attrs_define
class EnrolmentResponse:
    """One member's own instance of a PER_MEMBER schedule.

    Attributes:
        created_at (datetime.datetime):
        is_active (bool):
        schedule_id (UUID):
        updated_at (datetime.datetime):
        user_id (UUID):
        consecutive_failures (int | Unset):  Default: 0.
        paused_reason (None | str | Unset): Why the platform paused it for this member, e.g. `consecutive_failures` or
            `NEEDS_YOUR_SETUP`. Absent when they turned it off themselves.
        pod_account_id (None | Unset | UUID): Your own account it listens through, when it listens for an event. Shown
            only to you.
    """

    created_at: datetime.datetime
    is_active: bool
    schedule_id: UUID
    updated_at: datetime.datetime
    user_id: UUID
    consecutive_failures: int | Unset = 0
    paused_reason: None | str | Unset = UNSET
    pod_account_id: None | Unset | UUID = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        created_at = self.created_at.isoformat()

        is_active = self.is_active

        schedule_id = str(self.schedule_id)

        updated_at = self.updated_at.isoformat()

        user_id = str(self.user_id)

        consecutive_failures = self.consecutive_failures

        paused_reason: None | str | Unset
        if isinstance(self.paused_reason, Unset):
            paused_reason = UNSET
        else:
            paused_reason = self.paused_reason

        pod_account_id: None | str | Unset
        if isinstance(self.pod_account_id, Unset):
            pod_account_id = UNSET
        elif isinstance(self.pod_account_id, UUID):
            pod_account_id = str(self.pod_account_id)
        else:
            pod_account_id = self.pod_account_id

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "created_at": created_at,
                "is_active": is_active,
                "schedule_id": schedule_id,
                "updated_at": updated_at,
                "user_id": user_id,
            }
        )
        if consecutive_failures is not UNSET:
            field_dict["consecutive_failures"] = consecutive_failures
        if paused_reason is not UNSET:
            field_dict["paused_reason"] = paused_reason
        if pod_account_id is not UNSET:
            field_dict["pod_account_id"] = pod_account_id

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        created_at = isoparse(d.pop("created_at"))

        is_active = d.pop("is_active")

        schedule_id = UUID(d.pop("schedule_id"))

        updated_at = isoparse(d.pop("updated_at"))

        user_id = UUID(d.pop("user_id"))

        consecutive_failures = d.pop("consecutive_failures", UNSET)

        def _parse_paused_reason(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        paused_reason = _parse_paused_reason(d.pop("paused_reason", UNSET))

        def _parse_pod_account_id(data: object) -> None | Unset | UUID:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                pod_account_id_type_0 = UUID(data)

                return pod_account_id_type_0
            except TypeError, ValueError, AttributeError, KeyError:
                pass
            return cast(None | Unset | UUID, data)

        pod_account_id = _parse_pod_account_id(d.pop("pod_account_id", UNSET))

        enrolment_response = cls(
            created_at=created_at,
            is_active=is_active,
            schedule_id=schedule_id,
            updated_at=updated_at,
            user_id=user_id,
            consecutive_failures=consecutive_failures,
            paused_reason=paused_reason,
            pod_account_id=pod_account_id,
        )

        enrolment_response.additional_properties = d
        return enrolment_response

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
