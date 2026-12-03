from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class BaseSchema(BaseModel):
    """Base schema with common configuration."""

    model_config = ConfigDict(from_attributes=True)


class ErrorResponse(BaseModel):
    """Unified error envelope returned by every error response.

    All error responses (domain errors, HTTP exceptions, request validation
    failures, and unexpected errors) share this shape. See
    ``app.core.api.exception_handlers``.
    """

    message: str
    code: str
    request_id: str | None = None
    details: Any | None = None


class WaitingTableGrantResponse(BaseModel):
    """A workload's grant on a table the pod does not have yet: held under the
    table's name, and granted when a pod-wide table of that name is created."""

    resource_name: str = Field(description="The table the grant waits for.")
    permission_ids: list[str] = Field(default_factory=list)


def waiting_table_grants(
    held: Mapping[str, list[str]],
) -> list[WaitingTableGrantResponse]:
    """The response shape of what a replace held, by table."""
    return [
        WaitingTableGrantResponse(resource_name=name, permission_ids=sorted(ids))
        for name, ids in sorted(held.items())
    ]
