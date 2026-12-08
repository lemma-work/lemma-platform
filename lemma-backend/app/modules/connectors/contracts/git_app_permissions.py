"""Which further permissions a process may ask an App git token to carry.

An App token on a machine is narrowed to ``contents`` (and ``pull_requests``
to write) because that is what `git` and `gh pr create` need. A process that
also comments on an issue, posts a commit status or re-runs a workflow needs
one more, and without a way to ask it fell back to a person's token -- the
broad, long-lived credential the App token exists to avoid. So a caller may
name extra permissions, from a short allowlist:

- only these (``GRANTABLE``). Never ``workflows`` (a token that can rewrite CI
  can rewrite what CI is allowed to do), ``secrets``, ``actions_variables``,
  ``members`` or ``administration``: none is something a process needs, and
  each reaches past the repository it was named for;
- ``write`` only on a token that writes (``access: write``): a read token that
  can approve deployments is not a read token;
- never past what the installation itself granted. GitHub would refuse the
  mint; asking first names the permission an owner has to accept.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from app.core.domain.errors import DomainError
from app.modules.connectors.domain.app_installation import AppInstallation

GitPermissionLevel = Literal["read", "write"]

#: The permissions a process may add to an App git token.
GRANTABLE: frozenset[str] = frozenset(
    {"pull_requests", "checks", "statuses", "issues", "actions", "deployments"}
)

_RANK = {"read": 1, "write": 2}


def grantable_permissions(
    raw: Mapping[str, object] | None, *, access: str
) -> dict[str, GitPermissionLevel]:
    """``raw`` kept to the allowlist and to levels ``access`` allows.

    For what was stored with a service and is read back for a restart: it
    was checked when first asked, and is checked again here so nothing kept
    can widen a token later.
    """
    kept: dict[str, GitPermissionLevel] = {}
    for name, level in (raw or {}).items():
        if name not in GRANTABLE or level not in _RANK:
            continue
        if level == "write" and access != "write":
            continue
        kept[str(name)] = "write" if level == "write" else "read"
    return kept


def refuse_ungrantable(
    asked: Mapping[str, str] | None, *, access: str
) -> dict[str, GitPermissionLevel]:
    """``asked``, or a refusal naming the first permission that may not be.

    Raised as a ``DomainError``, so an HTTP caller gets the code; the request
    schema states the same rule for its 422.
    """
    for name, level in (asked or {}).items():
        if name not in GRANTABLE:
            raise DomainError(
                f"'{name}' is not a permission a process's GitHub token may "
                f"carry. Ask for one of: {', '.join(sorted(GRANTABLE))}.",
                code="GIT_CREDENTIALS_PERMISSION_NOT_ALLOWED",
                status_code=422,
                details={"permission": name},
            )
        if level == "write" and access != "write":
            raise DomainError(
                f"'{name}: write' needs a token that writes: ask for "
                "`access: write`, or for this permission at `read`.",
                code="GIT_CREDENTIALS_PERMISSION_NEEDS_WRITE",
                status_code=422,
                details={"permission": name, "level": level},
            )
    return grantable_permissions(asked, access=access)


def merged_permissions(
    base: Mapping[str, str], extra: Mapping[str, str]
) -> dict[str, str]:
    """``base`` with ``extra`` added, the higher level winning on a name."""
    merged = dict(base)
    for name, level in extra.items():
        if _RANK.get(level, 0) > _RANK.get(merged.get(name, ""), 0):
            merged[name] = level
    return merged


def first_ungranted(
    wanted: Mapping[str, str], granted: Mapping[str, str] | None
) -> tuple[str, str] | None:
    """The first permission ``wanted`` that the installation did not grant at
    that level, or None. Unknown grants (``None``) decide nothing: GitHub
    refusing the mint is still the backstop."""
    if granted is None:
        return None
    for name, level in sorted(wanted.items()):
        if _RANK.get(str(granted.get(name)), 0) < _RANK.get(level, 0):
            return name, level
    return None


#: Asks GitHub, as the App, what one installation is and what it granted.
InstallationLookup = Callable[[str], Awaitable[AppInstallation | None]]


@dataclass(frozen=True, slots=True)
class Ungranted:
    """A permission asked for that the installation did not grant."""

    name: str
    level: str
    #: The GitHub account the installation is on, when GitHub said.
    owner: str | None


async def ungranted_permission(
    installation_id: str,
    wanted: Mapping[str, str],
    *,
    lookup: InstallationLookup | None = None,
) -> Ungranted | None:
    """The first of ``wanted`` the installation lacks, asked of GitHub as the
    App (``fetch_app_installation``): GitHub would refuse the mint anyway, but
    without naming which permission an owner has to accept."""
    if lookup is None:
        from app.modules.connectors.services.auth.github_app_installations import (
            fetch_app_installation,
        )

        lookup = fetch_app_installation
    found = await lookup(installation_id)
    missing = first_ungranted(wanted, found.permissions if found else None)
    if missing is None:
        return None
    return Ungranted(missing[0], missing[1], found.account_login if found else None)


__all__ = [
    "GRANTABLE",
    "GitPermissionLevel",
    "InstallationLookup",
    "Ungranted",
    "ungranted_permission",
    "first_ungranted",
    "grantable_permissions",
    "merged_permissions",
    "refuse_ungrantable",
]
