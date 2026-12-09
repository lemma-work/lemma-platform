"""Which Lemma organizations hold a GitHub App installation, for its admin."""

from __future__ import annotations

import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class GithubInstallationHolderSchema(BaseModel):
    """One Lemma organization holding a GitHub App installation."""

    organization_id: UUID
    organization_name: Optional[str] = None
    bound_at: datetime.datetime
    proven: bool = Field(
        description="Whether somebody proved control of it for this "
        "organization. False only for a binding derived before proof existed."
    )
    backing_checked_at: Optional[datetime.datetime] = Field(
        default=None,
        description="When it was last checked that one of the organization's "
        "installation managers is still an admin of it on GitHub.",
    )
    is_this_organization: bool


class GithubInstallationHoldersSchema(BaseModel):
    """Every Lemma organization a GitHub App installation serves."""

    items: List[GithubInstallationHolderSchema] = Field(default_factory=list)
