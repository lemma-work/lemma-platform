"""Whether each organization's hold on a GitHub installation is still backed.

A row in ``connector_installations`` gives one Lemma organization the App's
token on every repository in the installation and its webhooks (audit H4). It
is written on the proof of one person (``github_bindings.claim_installation``),
but GitHub moves on without telling Lemma: that person stops being an admin of
the GitHub organization, leaves it, or leaves the Lemma organization. Kept on
the strength of a proof nobody could give any more, the row would let a Lemma
organization keep the App's reach into a GitHub organization that no longer
has anyone there -- and the GitHub organization's owner could end it only by
uninstalling the App for every organization at once.

So each row is checked, daily and whenever GitHub says the GitHub
organization's members changed (``mark_due``): is one of the Lemma
organization's installation managers (``org.installation.manage``), with a
GitHub account connected there, still the installation's GitHub user or an
admin of its GitHub organization? GitHub is asked as the App itself, on the
installation's own token, so nobody's user token is spent.

- **Yes:** the row is stamped -- proven, if migration 0063 derived it -- and
  that person backs it.
- **No**, GitHub having answered for every candidate (or there being none):
  the row is ended (``github_bindings.end_for_organization``, reason
  ``github_installation_lapsed``), and the editors of the pods whose GitHub
  triggers stood down are told. Any of the organization's installation
  managers who is a GitHub admin of it can connect it again.
- **GitHub could not say** -- the App is unavailable, the installation never
  accepted Members: read, a call failed: the row stays as it is, and is looked
  at again the next day. Not knowing is not a "no".
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum
from urllib.parse import quote
from uuid import UUID

import httpx
from sqlalchemy import select

from app.core.infrastructure.db.uow_factory import UnitOfWorkFactory
from app.core.log.log import get_logger
from app.modules.connectors.domain.app_installation import AppInstallation
from app.modules.connectors.infrastructure.models.account import Account
from app.modules.connectors.services.auth.github_app import (
    GitHubAppUnavailable,
    installation_token,
)
from app.modules.connectors.services.auth.github_app_installations import (
    fetch_app_installation,
)
from app.modules.connectors.services.auth.github_bindings import (
    GITHUB,
    LAPSED,
    end_for_organization,
    mark_backed,
    may_install,
    rows_due,
    touch_checked,
)

logger = get_logger(__name__)

#: How long a row's backing stands before it is checked again.
RECHECK_AFTER = timedelta(days=1)
#: Rows checked per run. The job runs hourly; a row marked due is looked at
#: within the hour, and every row at least daily.
BATCH = 50
_TIMEOUT_SECONDS = 15.0
_GITHUB_API = "https://api.github.com"
_ORGANIZATION = "Organization"
#: Candidates asked about per row: an organization's installation managers
#: with GitHub connected are a handful; the bound keeps one row from spending
#: the installation's rate budget.
_MAX_CANDIDATES = 20
#: Connected GitHub accounts read to find them.
_ACCOUNTS_READ = 500


class Verdict(Enum):
    BACKED = "backed"
    UNBACKED = "unbacked"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Candidate:
    user_id: UUID
    #: Their GitHub login, as the account connected in this organization says.
    login: str


@dataclass(frozen=True, slots=True)
class Answer:
    verdict: Verdict
    backer: UUID | None = None


#: Asks GitHub about one installation, as the App; ``None`` when it won't say.
Fetch = Callable[[str], Awaitable[AppInstallation | None]]
#: Mints the installation's own token.
Mint = Callable[[str], Awaitable[str]]
#: ``(installation token, GitHub organization, login) -> role``: ``"admin"``,
#: ``"member"``, ``None`` for not a member, or raises when GitHub won't say.
Membership = Callable[[str, str, str], Awaitable[str | None]]


class CannotTell(Exception):
    """GitHub would not say whether somebody is a member."""


async def _membership(token: str, organization: str, login: str) -> str | None:
    async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
        response = await client.get(
            f"{_GITHUB_API}/orgs/{quote(organization, safe='')}"
            f"/memberships/{quote(login, safe='')}",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
    if response.status_code == 404:
        return None
    if response.status_code != 200:
        # 403: the installation never accepted Members: read.
        raise CannotTell(str(response.status_code))
    body = response.json()
    if not isinstance(body, dict) or body.get("state") != "active":
        return None
    return str(body.get("role") or "") or None


async def candidates(session, organization_id: UUID) -> list[Candidate]:
    """The organization's installation managers with a GitHub account
    connected here, the person who last backed a row first."""
    rows = await session.execute(
        select(Account.user_id, Account.provider_account_id)
        .where(
            Account.organization_id == organization_id,
            Account.connector_id == GITHUB,
            Account.provider_account_id.is_not(None),
        )
        .order_by(Account.created_at, Account.id)
        # GitHub accounts connected in one organization: a few per person.
        .limit(_ACCOUNTS_READ)
    )
    found: dict[UUID, Candidate] = {}
    for user_id, login in rows.all():
        if user_id in found or not login:
            continue
        if await may_install(session, user_id, organization_id):
            found[user_id] = Candidate(user_id=user_id, login=str(login))
        if len(found) >= _MAX_CANDIDATES:
            break
    return list(found.values())


async def judge(
    installation_id: str,
    people: Sequence[Candidate],
    *,
    fetch: Fetch | None = None,
    mint: Mint | None = None,
    membership: Membership = _membership,
) -> Answer:
    """Who among ``people`` still controls the installation, asked of GitHub
    with no session held."""
    installation = await (fetch or fetch_app_installation)(installation_id)
    if installation is None or not installation.account_login:
        return Answer(Verdict.UNKNOWN)
    owner = installation.account_login
    if installation.account_type != _ORGANIZATION:
        for one in people:
            if one.login.casefold() == owner.casefold():
                return Answer(Verdict.BACKED, one.user_id)
        return Answer(Verdict.UNBACKED)
    if not people:
        return Answer(Verdict.UNBACKED)
    try:
        token = await (mint or installation_token)(installation_id)
    except GitHubAppUnavailable:
        return Answer(Verdict.UNKNOWN)
    unsure = False
    for one in people:
        try:
            role = await membership(token, owner, one.login)
        except CannotTell, httpx.HTTPError, ValueError:
            unsure = True
            continue
        if role == "admin":
            return Answer(Verdict.BACKED, one.user_id)
    return Answer(Verdict.UNKNOWN if unsure else Verdict.UNBACKED)


async def check_backing(
    uow_factory: UnitOfWorkFactory,
    *,
    now: datetime | None = None,
    batch: int = BATCH,
    fetch: Fetch | None = None,
    mint: Mint | None = None,
    membership: Membership = _membership,
) -> dict[str, int]:
    """Check the rows due, one at a time. Returns how many of each verdict."""
    from app.core.authorization.scope import uow_scope

    now = now or datetime.now(UTC)
    async with uow_scope(uow_factory) as uow:
        due = await rows_due(
            uow.session, verified_before=now - RECHECK_AFTER, limit=batch
        )
    counts = {verdict.value: 0 for verdict in Verdict}
    for installation_id, organization_id in due:
        answer = await check_row(
            uow_factory,
            installation_id,
            organization_id,
            fetch=fetch,
            mint=mint,
            membership=membership,
        )
        counts[answer.verdict.value] += 1
    if due:
        logger.info(
            "connectors.github_binding_backing.checked",
            backed=counts[Verdict.BACKED.value],
            unbacked=counts[Verdict.UNBACKED.value],
            unknown=counts[Verdict.UNKNOWN.value],
        )
    return counts


async def check_row(
    uow_factory: UnitOfWorkFactory,
    installation_id: str,
    organization_id: UUID,
    *,
    fetch: Fetch | None = None,
    mint: Mint | None = None,
    membership: Membership = _membership,
) -> Answer:
    """One organization's hold: read who could back it, ask GitHub with no
    session held, then keep, stamp or end the row."""
    from app.core.authorization.scope import uow_scope

    async with uow_scope(uow_factory) as uow:
        people = await candidates(uow.session, organization_id)
    answer = await judge(
        installation_id, people, fetch=fetch, mint=mint, membership=membership
    )
    async with uow_scope(uow_factory) as uow:
        await _apply(uow, installation_id, organization_id, answer)
    return answer


async def _apply(uow, installation_id: str, organization_id: UUID, answer: Answer):
    session = uow.session
    if answer.verdict is Verdict.BACKED:
        await mark_backed(session, installation_id, organization_id, answer.backer)
        await uow.commit()
        return
    if answer.verdict is Verdict.UNKNOWN:
        logger.warning(
            "connectors.github_binding_backing.unknown.degraded",
            organization_id=str(organization_id),
        )
        await touch_checked(session, installation_id, organization_id)
        await uow.commit()
        return
    ended = await end_for_organization(
        session, installation_id, organization_id, reason=LAPSED
    )
    if ended is None:
        return
    from app.modules.connectors.services.github_installation_holders import (
        tell_editors_github_ended,
    )

    await tell_editors_github_ended(
        uow,
        ended,
        text=(
            "Nobody who may install apps in this organization is an admin of "
            "its GitHub installation on GitHub any more, so the organization "
            "stopped using it and its GitHub triggers are switched off. An "
            "admin of that GitHub account who may install apps here can "
            "connect it again from the Connections page."
        ),
        key=f"github-installation-lapsed:{installation_id}:{organization_id}",
    )
    logger.warning(
        "connectors.github_binding_backing.lapsed.denied",
        organization_id=str(organization_id),
    )
    await uow.commit()
    from app.modules.connectors.services.auth.github_reconciler import forget_accounts

    await forget_accounts(ended.account_ids)


__all__ = [
    "Answer",
    "Candidate",
    "RECHECK_AFTER",
    "Verdict",
    "candidates",
    "check_backing",
    "check_row",
    "judge",
]
