"""Why GitHub did, or did not, say a person controls an installation.

Binding an installation nobody holds needs proof that the claimant owns it on
GitHub's side (audit H4). "No" used to be one answer, and the refusal read as
"you are not an admin" even when the claimant was one and the App simply could
not ask: an installation that has not accepted the App's ``members: read``
permission answers the membership check with 403 "Resource not accessible by
integration". Each reason needs something different from a person, so each is
kept, and the claim refuses with the one that names the fix.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass


class Administration(str, enum.Enum):
    """What GitHub said about a claimant and an installation."""

    #: The installation is on the claimant's own GitHub user, or on a GitHub
    #: organization they are an active admin of.
    ADMINISTERED = "ADMINISTERED"
    #: ``/user/installations`` does not list it for this token.
    NOT_VISIBLE = "NOT_VISIBLE"
    #: GitHub answered, and the claimant is not its owner or an org admin.
    NOT_ADMIN = "NOT_ADMIN"
    #: The installation has not granted the App ``members: read``, so GitHub
    #: will not say whether anyone is an admin of the organization.
    MISSING_MEMBERS_PERMISSION = "MISSING_MEMBERS_PERMISSION"
    #: GitHub did not answer the question: a failed call, an unexpected status.
    UNVERIFIABLE = "UNVERIFIABLE"


@dataclass(frozen=True, slots=True)
class AdministrationCheck:
    """The answer, and the GitHub account it was asked about when known."""

    reason: Administration
    owner: str | None = None

    @property
    def administered(self) -> bool:
        return self.reason is Administration.ADMINISTERED


__all__ = ["Administration", "AdministrationCheck"]
