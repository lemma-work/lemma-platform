"""Which installation a freshly connected GitHub account speaks for.

Installation is the unit of access in the GitHub App model. A user token reaches
only the repositories the App is *installed* on -- GitHub says so outright, and
there is no escape hatch: `GET /user/repos` is not available to App user tokens
at all, so the only enumeration that exists is `/user/installations` and the
repositories under one. An account with no installation is not a connection with
a caveat; it is a token that can read nothing.

The install redirect names the installation in the callback query, and that is
where it arrives first. It is *not* taken on trust: GitHub warns the parameter is
spoofable, and `external_ref` is the webhook routing key, so a bad bind delivers
one tenant's events to another. Everything stated is verified against the token
that just came back before it is believed.

The connect flow itself uses the ordinary user-authorization endpoint rather than
`/apps/{slug}/installations/new`, because the install page only redirects on a
*first* install: someone who already has the App is shown the configure page and
never round-trips. That is not an edge case -- it is every reconnect, and every
second person in an organization. Authorize always round-trips, and the
installation is resolved afterwards from the token itself.

Once bound, the same enumeration answers which repositories the installation
covers: ``github_repositories``.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlencode

import httpx

from app.core.log.log import get_logger
from app.modules.connectors.config import connector_settings
from app.modules.connectors.domain.github_administration import (
    Administration,
    AdministrationCheck,
)
from app.modules.connectors.domain.install_binding import (
    CredentialBlob,
    bind_external_ref,
)

logger = get_logger(__name__)

_API_ROOT = "https://api.github.com"
_USER_INSTALLATIONS_URL = f"{_API_ROOT}/user/installations"
_TIMEOUT = 15.0

#: One entry of GitHub's `/user/installations` response. Third-party JSON: only
#: the handful of keys read below are ours, and the rest is GitHub's to change.
Installation = dict[str, Any]

#: GitHub's own word for an installation scoped to a chosen subset.
SELECTION_ALL = "all"

_ORGANIZATION = "Organization"
_SETUP_ACTION_REQUEST = "request"


class InstallState(str, enum.Enum):
    """How far a GitHub account is from being able to reach anything.

    Four states rather than a boolean because the three unfinished ones need
    different things from the person, and telling someone to "connect again"
    when they are waiting on an organization owner is advice that cannot
    succeed.
    """

    READY = "READY"
    INSTALL_REQUIRED = "INSTALL_REQUIRED"
    CHOOSE_INSTALL = "CHOOSE_INSTALL"
    PENDING_APPROVAL = "PENDING_APPROVAL"


@dataclass(frozen=True, slots=True)
class InstallationChoice:
    """One installation this person can see, in the shape a picker needs."""

    installation_id: str
    account_login: str | None = None
    account_type: str | None = None
    repository_selection: str | None = None

    @property
    def is_organization(self) -> bool:
        return (self.account_type or "") == _ORGANIZATION

    @property
    def covers_every_repository(self) -> bool:
        return (self.repository_selection or "") == SELECTION_ALL

    @property
    def manage_url(self) -> str:
        """Where this installation's repository access is actually changed.

        A deep link rather than a picker of our own, because there is no API to
        build one with: the endpoints that add or remove a repository from an
        installation take a classic personal access token and nothing else.
        """
        return manage_installation_url(
            self.installation_id,
            account_login=self.account_login,
            account_type=self.account_type,
        )


class WaitingOn(str, enum.Enum):
    """Whose act a PENDING_APPROVAL installation waits on, so the person is
    told who can unblock it rather than only that something is in the way."""

    #: An admin of the GitHub organization (or the GitHub user) it is on: this
    #: person can see it and does not control it.
    GITHUB_ADMIN = "github_admin"
    #: An owner of the GitHub organization, to accept the App's Members: read
    #: permission on the installation. Without it GitHub will not say who its
    #: admins are, so nobody's control of it can be proved.
    GITHUB_PERMISSION = "github_permission"
    #: Someone who may install apps for the Lemma organization: this person
    #: controls the installation on GitHub, and may not install it here.
    LEMMA_ADMIN = "lemma_admin"


@dataclass(frozen=True, slots=True)
class InstallationOutcome:
    """What a connect attempt established, and what is still outstanding."""

    state: InstallState
    installation_id: str | None = None
    choices: tuple[InstallationChoice, ...] = ()
    #: Set with PENDING_APPROVAL when it is known whose act it waits on.
    waiting_on: WaitingOn | None = None

    @property
    def is_ready(self) -> bool:
        return self.state is InstallState.READY


def install_url(state: str | None = None) -> str | None:
    """Where to send someone who has authorized but installed nothing.

    The `state` is the whole reason the round trip completes. Because the App
    manifest sets `request_oauth_on_install`, installing redirects back to the
    OAuth callback carrying `code`, `installation_id` and `setup_action` -- and
    GitHub preserves whatever `state` this link carried. Without one the callback
    has no connect request to claim and rejects the only redirect that ever names
    the installation, which is exactly how this flow used to dead-end.
    """
    slug = connector_settings.connector_github_app_slug
    if not slug:
        return None
    url = f"https://github.com/apps/{quote(slug, safe='')}/installations/new"
    return f"{url}?{urlencode({'state': state})}" if state else url


def manage_installation_url(
    installation_id: str,
    *,
    account_login: str | None = None,
    account_type: str | None = None,
) -> str:
    """The settings page where a person changes an installation's repositories.

    Organizations keep theirs somewhere else entirely, and sending an
    organization member to the personal page shows them their own installations
    instead of the one they were looking for.
    """
    if account_type == _ORGANIZATION and account_login:
        owner = quote(account_login, safe="")
        return f"https://github.com/organizations/{owner}/settings/installations/{installation_id}"
    return f"https://github.com/settings/installations/{installation_id}"


def installation_still_needed(connector_id: str, external_ref: str | None) -> bool:
    """Whether a just-connected account can reach nothing until someone installs.

    A GitHub App's user token is scoped to the repositories the App is installed
    on, and authorizing is not installing. So a first connect ends with a valid
    token, the right person, and no installation, and until this the flow
    reported that as "GitHub is connected" and stopped. It was true and useless:
    every repository call came back empty, and the only thing that ever mentioned
    installing was a trigger refusing to be created, much later and somewhere
    else.
    """
    return (connector_id or "").strip().lower() == "github" and not external_ref


def _headers(access_token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


async def _installations(access_token: str) -> list[Installation]:
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        response = await client.get(
            _USER_INSTALLATIONS_URL, headers=_headers(access_token)
        )
    response.raise_for_status()
    payload = response.json()
    found = payload.get("installations") if isinstance(payload, dict) else None
    return [item for item in (found or []) if isinstance(item, dict)]


def _choice(item: Installation) -> InstallationChoice | None:
    identifier = item.get("id")
    if identifier is None:
        return None
    account = item.get("account")
    account = account if isinstance(account, dict) else {}
    login = account.get("login")
    kind = account.get("type")
    selection = item.get("repository_selection")
    return InstallationChoice(
        installation_id=str(identifier),
        account_login=str(login) if login else None,
        account_type=str(kind) if kind else None,
        repository_selection=str(selection) if selection else None,
    )


def _access_token(credentials: CredentialBlob) -> str | None:
    if isinstance(credentials, dict):
        token = credentials.get("access_token")
    else:
        token = getattr(credentials, "access_token", None)
    reveal = getattr(token, "get_secret_value", None)
    if callable(reveal):
        token = reveal()
    return str(token) if token else None


async def verify_installation(access_token: str, installation_id: str) -> bool:
    """Whether this token's owner can actually reach that installation.

    GitHub is explicit that the `installation_id` on the callback cannot be
    trusted -- anyone can hit the callback URL with one they do not own. The
    documented check is the only one that proves it: ask for the installation's
    repositories *as the user who just authorized*, and let GitHub answer. A 404
    means it is not theirs.
    """
    url = (
        f"{_USER_INSTALLATIONS_URL}/{quote(str(installation_id), safe='')}/repositories"
    )
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            response = await client.get(url, headers=_headers(access_token))
    except httpx.HTTPError:
        logger.warning(
            "connectors.github_installation.verify_failed.degraded", exc_info=True
        )
        return False
    if response.status_code == 200:
        return True
    if response.status_code in {403, 404}:
        # Not a transport failure: GitHub is saying this person cannot see that
        # installation. Worth a distinct event -- it is the shape a substituted
        # `installation_id` would take.
        logger.warning(
            "connectors.github_installation.claim_rejected.denied",
            status_code=response.status_code,
        )
        return False
    logger.warning(
        "connectors.github_installation.verify_failed.degraded",
        status_code=response.status_code,
    )
    return False


#: Pages of `/user/installations` read when proving one is administered. A
#: person with more than this many visible installations is not a case worth a
#: longer walk; failing to find it refuses the claim, the safe direction.
_MAX_INSTALLATION_PAGES = 10
_PER_PAGE = 100


async def _listed(
    client: httpx.AsyncClient, access_token: str, installation_id: str
) -> Installation | None:
    """This installation as `/user/installations` lists it for this token."""
    for page in range(1, _MAX_INSTALLATION_PAGES + 1):
        response = await client.get(
            _USER_INSTALLATIONS_URL,
            headers=_headers(access_token),
            params={"per_page": _PER_PAGE, "page": page},
        )
        response.raise_for_status()
        payload = response.json()
        found = payload.get("installations") if isinstance(payload, dict) else None
        items = [item for item in (found or []) if isinstance(item, dict)]
        for item in items:
            if str(item.get("id")) == str(installation_id):
                return item
        if len(items) < _PER_PAGE:
            return None
    return None


async def _is_the_user(
    client: httpx.AsyncClient, access_token: str, account: Installation
) -> Administration:
    response = await client.get(f"{_API_ROOT}/user", headers=_headers(access_token))
    if response.status_code != 200:
        return Administration.UNVERIFIABLE
    me = response.json()
    if not isinstance(me, dict) or me.get("id") is None:
        return Administration.UNVERIFIABLE
    if str(me.get("id")) == str(account.get("id")):
        return Administration.ADMINISTERED
    return Administration.NOT_ADMIN


#: What GitHub says when an installation has not granted the App a permission
#: the call needs -- here ``members: read``, for the membership check.
_NOT_ACCESSIBLE_BY_INTEGRATION = "resource not accessible by integration"


def _membership_refusal(response: httpx.Response) -> Administration:
    """A non-200 membership answer, as the reason it is."""
    if response.status_code == 404:
        # Not a member at all: GitHub shows no membership to the token.
        return Administration.NOT_ADMIN
    if response.status_code == 403:
        try:
            body = response.json()
        except ValueError:
            body = None
        message = body.get("message") if isinstance(body, dict) else None
        if _NOT_ACCESSIBLE_BY_INTEGRATION in str(message or "").lower():
            return Administration.MISSING_MEMBERS_PERMISSION
    return Administration.UNVERIFIABLE


async def _is_org_admin(
    client: httpx.AsyncClient, access_token: str, organization: str
) -> Administration:
    response = await client.get(
        f"{_API_ROOT}/user/memberships/orgs/{quote(organization, safe='')}",
        headers=_headers(access_token),
    )
    if response.status_code != 200:
        return _membership_refusal(response)
    membership = response.json()
    if (
        isinstance(membership, dict)
        and membership.get("role") == "admin"
        and membership.get("state") == "active"
    ):
        return Administration.ADMINISTERED
    return Administration.NOT_ADMIN


def _lacks_members_permission(item: Installation) -> bool:
    """The installation's own permission list leaves ``members`` out.

    ``/user/installations`` lists what each installation granted. One installed
    before the App asked for ``members: read`` keeps its old set until an owner
    accepts the new one, and its membership check can only fail -- so it is
    named up front rather than read off a 403. A listing without a
    ``permissions`` object says nothing either way.
    """
    permissions = item.get("permissions")
    if not isinstance(permissions, dict):
        return False
    return permissions.get("members") not in {"read", "write"}


async def _administration(
    client: httpx.AsyncClient, access_token: str, installation_id: str
) -> AdministrationCheck:
    item = await _listed(client, access_token, installation_id)
    account = item.get("account") if item else None
    if item is None or not isinstance(account, dict):
        return AdministrationCheck(Administration.NOT_VISIBLE)
    login = str(account["login"]) if account.get("login") else None
    if account.get("type") == "User":
        reason = await _is_the_user(client, access_token, account)
        return AdministrationCheck(reason, owner=login)
    if account.get("type") != _ORGANIZATION or login is None:
        return AdministrationCheck(Administration.UNVERIFIABLE, owner=login)
    if _lacks_members_permission(item):
        return AdministrationCheck(
            Administration.MISSING_MEMBERS_PERMISSION, owner=login
        )
    reason = await _is_org_admin(client, access_token, login)
    return AdministrationCheck(reason, owner=login)


async def administration(
    access_token: str, installation_id: str
) -> AdministrationCheck:
    """Whether this token's GitHub user controls that installation, and why not.

    Seeing an installation is not controlling it: a contractor with read on one
    repository sees it in `/user/installations`. Binding an unbound installation
    to a Lemma organization hands that organization the App's token on every
    repository in it, so the claimant has to be the installation's owner on
    GitHub's side -- the GitHub user it is installed on, or an admin of the
    GitHub organization it is installed on (`members: read` in the manifest is
    what lets a user token ask). Anything else, a failed call included, is not
    ``ADMINISTERED``; the reason says which, so the refusal can name the fix.
    """
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            check = await _administration(client, access_token, installation_id)
    except httpx.HTTPError, ValueError:
        logger.warning(
            "connectors.github_installation.administration_unproven.degraded",
            exc_info=True,
        )
        return AdministrationCheck(Administration.UNVERIFIABLE)
    if not check.administered:
        logger.info(
            "connectors.github_installation.not_administered.denied",
            reason=check.reason.value,
        )
    return check


async def administers(access_token: str, installation_id: str) -> bool:
    """``administration``, as the yes or no the reconciler proves with (audit H4)."""
    return (await administration(access_token, installation_id)).administered


async def credentials_administer(
    credentials: CredentialBlob, installation_id: str | None
) -> bool:
    """`administers`, for a credential blob as the connect flow holds it."""
    token = _access_token(credentials)
    if not token or not installation_id:
        return False
    return await administers(token, installation_id)


async def resolve_outcome(
    access_token: str,
    *,
    stated: str | None = None,
    setup_action: str | None = None,
) -> InstallationOutcome:
    """Everything the connect flow knows about this account's installation.

    `stated` is what the callback claimed and is checked before it is believed.
    `setup_action` is GitHub's word for what the person just did on the install
    screen, and `request` is the one that changes the answer: an organization
    member without installation rights gets no `installation_id` at all, because
    nothing was installed -- an owner has to approve first.
    """
    if (setup_action or "").strip().lower() == _SETUP_ACTION_REQUEST:
        return InstallationOutcome(InstallState.PENDING_APPROVAL)

    if stated and await verify_installation(access_token, stated):
        return InstallationOutcome(InstallState.READY, installation_id=str(stated))

    try:
        installations = await _installations(access_token)
    except httpx.HTTPError, ValueError:
        # Unbound rather than guessed. A transient failure here shows the person
        # the install step they may not need; the reconciler corrects it on the
        # next read, and that is the safe direction to be wrong in.
        logger.warning(
            "connectors.github_installation.lookup_failed.degraded", exc_info=True
        )
        return InstallationOutcome(InstallState.INSTALL_REQUIRED)

    choices = tuple(
        choice for choice in (_choice(item) for item in installations) if choice
    )
    if len(choices) == 1:
        return InstallationOutcome(
            InstallState.READY,
            installation_id=choices[0].installation_id,
            choices=choices,
        )
    if not choices:
        return InstallationOutcome(InstallState.INSTALL_REQUIRED)
    # More than one, and picking whichever came back first would route another
    # organization's events at this account -- the precise failure the
    # per-account binding exists to prevent. The person chooses.
    logger.info(
        "connectors.github_installation.choice_required.diagnostic",
        count=len(choices),
    )
    return InstallationOutcome(InstallState.CHOOSE_INSTALL, choices=choices)


async def resolve_installation(access_token: str) -> str | None:
    """The single installation this token speaks for, if there is exactly one."""
    return (await resolve_outcome(access_token)).installation_id


async def bound_external_ref(
    connector_id: str,
    credentials: CredentialBlob,
    callback_url: str | None = None,
) -> str | None:
    """The tenant to bind an account to, asking GitHub when nothing else says.

    Every other connector is unchanged: this is `bind_external_ref` plus the
    GitHub-only step of proving the answer before storing it.
    """
    stated = bind_external_ref(connector_id, credentials, callback_url)
    if (connector_id or "").strip().lower() != "github":
        return stated
    token = _access_token(credentials)
    if not token:
        return None
    return (await resolve_outcome(token, stated=stated)).installation_id


async def proved_external_ref(
    connector_id: str, credentials: CredentialBlob, callback_url: str | None
) -> tuple[str | None, bool]:
    """``bound_external_ref``, and whether GitHub says the person controls it.

    The proof decides only whether an installation nobody holds yet may be
    bound (audit H4); asked here, with no connection held, by the one phase of
    the callback that may make network calls.
    """
    external_ref = await bound_external_ref(connector_id, credentials, callback_url)
    if not external_ref or (connector_id or "").strip().lower() != "github":
        return external_ref, False
    return external_ref, await credentials_administer(credentials, external_ref)
