from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.notice_delivery_response import NoticeDeliveryResponse


T = TypeVar("T", bound="NoticeResponse")


@_attrs_define
class NoticeResponse:
    """
    Attributes:
        channel_id (UUID):
        message_id (UUID):
        deliveries (list[NoticeDeliveryResponse] | Unset): Where the line has gone outside Lemma so far. A push may be
            planned after the line is written; read the notice back (`GET .../notices/{message_id}`) to follow it.
        remaining_this_minute (int | None | Unset): How many more notices the caller may send this minute. Absent on a
            read, or when it could not be counted.
    """

    channel_id: UUID
    message_id: UUID
    deliveries: list[NoticeDeliveryResponse] | Unset = UNSET
    remaining_this_minute: int | None | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        channel_id = str(self.channel_id)

        message_id = str(self.message_id)

        deliveries: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.deliveries, Unset):
            deliveries = []
            for deliveries_item_data in self.deliveries:
                deliveries_item = deliveries_item_data.to_dict()
                deliveries.append(deliveries_item)

        remaining_this_minute: int | None | Unset
        if isinstance(self.remaining_this_minute, Unset):
            remaining_this_minute = UNSET
        else:
            remaining_this_minute = self.remaining_this_minute

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "channel_id": channel_id,
                "message_id": message_id,
            }
        )
        if deliveries is not UNSET:
            field_dict["deliveries"] = deliveries
        if remaining_this_minute is not UNSET:
            field_dict["remaining_this_minute"] = remaining_this_minute

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.notice_delivery_response import NoticeDeliveryResponse

        d = dict(src_dict)
        channel_id = UUID(d.pop("channel_id"))

        message_id = UUID(d.pop("message_id"))

        _deliveries = d.pop("deliveries", UNSET)
        deliveries: list[NoticeDeliveryResponse] | Unset = UNSET
        if _deliveries is not UNSET:
            deliveries = []
            for deliveries_item_data in _deliveries:
                deliveries_item = NoticeDeliveryResponse.from_dict(deliveries_item_data)

                deliveries.append(deliveries_item)

        def _parse_remaining_this_minute(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        remaining_this_minute = _parse_remaining_this_minute(
            d.pop("remaining_this_minute", UNSET)
        )

        notice_response = cls(
            channel_id=channel_id,
            message_id=message_id,
            deliveries=deliveries,
            remaining_this_minute=remaining_this_minute,
        )

        notice_response.additional_properties = d
        return notice_response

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
