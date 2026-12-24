"""Handing one person's work in a pod to another member."""

from __future__ import annotations

from uuid import UUID

from pydantic import Field

from app.core.api.schemas import BaseSchema


class OwnedResourcesResponse(BaseSchema):
    """How much of one kind of resource a person owns here."""

    resource_type: str
    count: int
    personal_count: int = Field(
        description="Of `count`, the ones only that person can see."
    )
    can_hand_over: bool = Field(
        description="Whether you may hand this kind over: you could already "
        "change and delete any of them."
    )


class MemberWorkResponse(BaseSchema):
    """What a person owns in this pod."""

    user_id: UUID
    is_member: bool = Field(description="Whether they are still in this pod.")
    resources: list[OwnedResourcesResponse]


class HandoverRequest(BaseSchema):
    from_user_id: UUID = Field(
        description="Whose work to hand over. They may have left the pod already."
    )
    to_user_id: UUID = Field(description="The member of this pod who takes it on.")
    include_personal: bool = Field(
        default=False,
        description="Also hand over what only that person could see. Refused "
        "while they are still in the pod.",
    )


class HandoverResponse(BaseSchema):
    moved_count: int = Field(
        description="Agents, apps, functions and workflows moved already. Tables, "
        "rows, team automations and customers' chats follow in the background."
    )
