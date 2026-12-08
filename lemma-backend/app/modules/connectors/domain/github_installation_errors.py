"""The refusals a GitHub installation gives.

To an organization that does not hold it, and to a repository it does not
cover -- the second asked whenever a person names one to work in.
"""

from __future__ import annotations

from app.modules.connectors.domain.errors import (
    ConnectorDomainError,
)
from app.modules.connectors.domain.github_administration import (
    Administration,
    AdministrationCheck,
)


class GithubInstallationNotAdministeredError(ConnectorDomainError):
    """This organization does not hold the installation, and the claimant
    cannot bind it.

    Binding hands the claimant's organization the App's token on every
    repository in the installation, so only its owner on GitHub's side may do
    it: the GitHub user it is installed on, or an admin of the GitHub
    organization it is installed on (audit H4). Seeing a repository in it is
    not enough.
    """

    def __init__(self, check: AdministrationCheck | None = None) -> None:
        reason = check.reason if check else None
        owner = check.owner if check else None
        if reason is Administration.NOT_ADMIN and owner:
            message = (
                f"GitHub says you are not an admin of '{owner}', where this app "
                "is installed, so you cannot connect this installation to "
                f"Lemma. Ask an admin of '{owner}' on GitHub to connect it "
                "first; after that, anyone in this organization can use it."
            )
        else:
            message = (
                "Only the GitHub account this app is installed on, or an admin "
                "of that GitHub organization, can connect this installation to "
                "Lemma. Ask them to connect it first; after that, anyone in "
                "this organization can use it."
            )
        details = {"reason": reason.value} if reason else None
        if details is not None and owner:
            details["owner"] = owner
        super().__init__(
            message=message,
            code="GITHUB_INSTALLATION_NOT_ADMINISTERED",
            status_code=403,
            details=details,
        )


class GithubInstallationMissingPermissionError(GithubInstallationNotAdministeredError):
    """The installation has not accepted ``members: read``, so nothing proves it.

    The claimant may well be an admin: GitHub answers the membership check
    with 403 "Resource not accessible by integration" until an owner of the
    GitHub organization accepts the App's updated permissions, and the
    refusal says that rather than "you are not an admin". A subclass, so every
    caller that leaves an unproven installation alone does the same here.
    """

    def __init__(self, owner: str | None) -> None:
        where = f"'{owner}'" if owner else "the GitHub organization"
        ConnectorDomainError.__init__(
            self,
            message=(
                f"The Lemma app on {where} has not been granted the "
                "'members: read' permission, so GitHub will not say who is an "
                f"admin there. An owner of {where} has to accept the app's new "
                "permissions on GitHub (Settings -> GitHub Apps -> Lemma -> "
                "Review request), then bind the installation again."
            ),
            code="GITHUB_INSTALLATION_MISSING_PERMISSION",
            status_code=409,
            details={"permission": "members", "level": "read", "owner": owner},
        )


def not_administered_error(
    check: AdministrationCheck | None,
) -> GithubInstallationNotAdministeredError:
    """The refusal for a claim GitHub did not prove, naming its fix."""
    if check is not None and check.reason is Administration.MISSING_MEMBERS_PERMISSION:
        return GithubInstallationMissingPermissionError(check.owner)
    return GithubInstallationNotAdministeredError(check)


class InstallationClaimNotPermittedError(GithubInstallationNotAdministeredError):
    """The claimant controls the installation on GitHub, but not in Lemma.

    Binding an installation is installing an app for the whole organization,
    so it takes ``org.installation.manage`` as well -- the same rule as
    binding Lemma's Slack app to a workspace. A subclass, so every caller that
    leaves an unproven installation for an admin does the same with this one.
    """

    def __init__(self) -> None:
        ConnectorDomainError.__init__(
            self,
            message=(
                "Connecting this GitHub installation installs the app for your "
                "whole Lemma organization, which only someone who manages its "
                "connectors can do. Ask one of them to connect it first; after "
                "that, anyone in this organization can use it."
            ),
            code="INSTALLATION_CLAIM_NOT_PERMITTED",
            status_code=403,
        )


class GithubInstallationAdminRequiredError(ConnectorDomainError):
    """Only an admin of the installation on GitHub sees which Lemma
    organizations use it, or ends one's use of it."""

    def __init__(self) -> None:
        super().__init__(
            message=(
                "Only the GitHub account this app is installed on, or an admin "
                "of that GitHub organization, can see or change which Lemma "
                "organizations use it."
            ),
            code="GITHUB_INSTALLATION_ADMIN_REQUIRED",
            status_code=403,
        )


class GithubInstallationNotHeldError(ConnectorDomainError):
    """The organization holds no binding to that installation to let go of."""

    def __init__(self) -> None:
        super().__init__(
            message="This organization is not using that GitHub installation.",
            code="GITHUB_INSTALLATION_NOT_HELD",
            status_code=404,
        )


class GithubInstallationRequiredError(ConnectorDomainError):
    """The account is connected, and no installation is bound to it yet.

    A GitHub App's user token reaches only what the App is installed on, so
    until one is bound there is no repository to name -- the connect flow's
    ``INSTALL_REQUIRED``, met somewhere other than the connectors page.
    """

    def __init__(self) -> None:
        super().__init__(
            message=(
                "Your GitHub account is connected, but the Lemma app is not "
                "installed on anything it can reach yet. Install it from the "
                "connectors page, then try again."
            ),
            code="GITHUB_INSTALLATION_REQUIRED",
            status_code=409,
        )


class GithubInstallationUnreachableError(ConnectorDomainError):
    """The bound installation no longer answers to this account's token.

    The app was uninstalled, or the person lost access to the account it is
    installed on, or GitHub stopped honouring the token. Each is fixed on the
    GitHub side or by reconnecting, never by choosing another repository.
    """

    def __init__(self) -> None:
        super().__init__(
            message=(
                "Your GitHub account can no longer reach this organization's "
                "GitHub installation. Reconnect GitHub, or ask whoever manages "
                "the installation to reinstall the Lemma app."
            ),
            code="GITHUB_INSTALLATION_UNREACHABLE",
            status_code=409,
        )


class GithubRepositoryNotFoundError(ConnectorDomainError):
    """GitHub has no such repository that this account can see.

    Said as one answer on purpose: GitHub itself answers 404 both for a
    repository that does not exist and for a private one the token cannot
    see, so telling them apart here would be a guess.
    """

    def __init__(self, full_name: str) -> None:
        super().__init__(
            message=(
                f"GitHub has no repository '{full_name}' that your GitHub "
                "account can reach. Check the name, and that you have access "
                "to it."
            ),
            code="GITHUB_REPOSITORY_NOT_FOUND",
            status_code=422,
            details={"repository": full_name},
        )


class GithubRepositoryNotInstalledError(ConnectorDomainError):
    """The repository exists, and the organization's installation does not cover it.

    Two shapes, one remedy each: the installation is on another GitHub account
    altogether, or it is on the right one and this repository is not among
    those it was given. ``manage_url`` is where the second is fixed -- there is
    no API to add a repository to an installation with.
    """

    def __init__(
        self,
        full_name: str,
        *,
        installed_on: str | tuple[str, ...] | None,
        manage_url: str,
    ) -> None:
        owner = full_name.partition("/")[0]
        # One account, or every account the organization's installations are
        # on when none of them is the repository's owner.
        accounts = (
            (installed_on,) if isinstance(installed_on, str) else installed_on or ()
        )
        if accounts and owner.lower() not in {one.lower() for one in accounts}:
            if len(accounts) == 1:
                message = (
                    "This organization's GitHub installation is on "
                    f"'{accounts[0]}', so it does not cover '{full_name}'."
                )
            else:
                named = ", ".join(f"'{one}'" for one in accounts)
                message = (
                    f"This organization's GitHub installations are on {named}, "
                    f"so none of them covers '{full_name}'. Install the Lemma "
                    f"app on '{owner}' and connect it to reach it."
                )
        else:
            message = (
                f"'{full_name}' is not one of the repositories this "
                "organization's GitHub installation covers. Add it to the "
                f"installation at {manage_url}"
            )
        super().__init__(
            message=message,
            code="GITHUB_REPOSITORY_NOT_INSTALLED",
            status_code=422,
            details={
                "repository": full_name,
                "installed_on": ", ".join(accounts) or None,
                "manage_url": manage_url,
            },
        )


class GithubRepositoryUncheckedError(ConnectorDomainError):
    """A public repository not found before an installation's selection ran out.

    Not "not installed": the walk stopped before GitHub's list did, so the
    answer is unknown, and adding the repository to the installation -- the
    remedy that refusal names -- may already be done. An installation on every
    repository of the account is decided without the walk.
    """

    def __init__(self, full_name: str, *, installed_on: str | None) -> None:
        account = installed_on or full_name.partition("/")[0]
        super().__init__(
            message=(
                f"'{full_name}' could not be confirmed: this organization's "
                "GitHub installation is on more selected repositories than one "
                "check reads. Installing the app on every repository of "
                f"'{account}' lets it be checked."
            ),
            code="GITHUB_REPOSITORY_UNCHECKED",
            status_code=422,
            details={"repository": full_name, "installed_on": installed_on},
        )


class GithubUnavailableError(ConnectorDomainError):
    """GitHub did not give an answer, so nothing was decided.

    Refused rather than waved through: the check exists so that what a person
    picks is something the sandbox can actually clone.
    """

    def __init__(self) -> None:
        super().__init__(
            message=(
                "GitHub did not answer, so the repository could not be checked. "
                "Try again in a moment."
            ),
            code="GITHUB_UNAVAILABLE",
            status_code=503,
        )
