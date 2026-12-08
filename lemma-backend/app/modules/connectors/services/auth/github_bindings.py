"""A GitHub App installation, bound to each Lemma organization that proved it.

Audit H4. GitHub names an installation by a bare number and one App serves
every organization that installs it, so the number alone says nothing about
who may act on it. Anyone who can *see* an installation -- a contractor with
read on one repository can -- used to be able to name it, and the account
that carried the number then got the App's token on every repository in the
installation, and the installation's webhooks ran its organization's
schedules.

So an installation is bound to organizations (``connector_installations``,
with ``connector_id = 'github'``, one row per organization), and everything
that acts on one looks its own organization's row up:

- **minting** an App token, and **provisioning** a schedule's routing key, use
  an account's installation only while its own organization has a row
  (``routable_external_ref``);
- **webhooks** route a delivery to schedules in the organizations that have a
  row (``bound_organizations``), and drop one nobody has.

GitHub allows one installation of an App per GitHub account, so a GitHub
organization worked on from two Lemma organizations is one installation with
a row in each. A row is never evidence for another: each organization earns
its own.

**A row exists only while it is backed.** It is written only on an explicit
claim -- the connect callback, or picking the installation on an account --
by somebody GitHub says controls the installation (its GitHub user, or an
admin of its GitHub organization) who may install apps for the Lemma
organization (``org.installation.manage``). Reading an account or a pod's
Connections page never writes one; it says the installation is there to be
used, and the person picks it. A row then stays only while one of its
organization's installation managers is still such a GitHub admin, which
``github_binding_backing`` checks daily and whenever GitHub says the GitHub
organization's members changed. A row nobody backs any more is deleted, its
organization's accounts forget the installation and its schedules on it stand
down, with the reason; it can be claimed again on fresh proof.

Letting go is the same deletion, asked for by the organization itself, or by a
GitHub admin of the installation for any organization holding it -- so the
installation's owner can end one organization's use without uninstalling the
App for all of them. Uninstalling on GitHub (``installation.deleted``) deletes
every row.

Migration 0063 derived rows nobody proved (``proven_at`` NULL). They keep
working for the organization holding them, the bot (APP mode) never acts on
them, and the same daily check stamps them proven or ends them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid7

from sqlalchemy import delete, exists, func, literal, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authorization.permissions import Permissions
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.log.log import get_logger
from app.modules.connectors.domain.account import AccountEntity
from app.modules.connectors.domain.github_administration import AdministrationCheck
from app.modules.connectors.domain.github_installation_errors import (
    InstallationClaimNotPermittedError,
    not_administered_error,
)
from app.modules.connectors.infrastructure.adapters.organization_access import (
    SqlAlchemyOrganizationAccessAdapter,
)
from app.modules.connectors.infrastructure.models.account import Account
from app.modules.connectors.infrastructure.models.connector_installation import (
    ConnectorInstallation,
)

logger = get_logger(__name__)

GITHUB = "github"

#: Why an organization's schedules on an installation stood down. Each is
#: undone by the organization holding the installation again.
RELEASED = "github_installation_released"
LAPSED = "github_installation_lapsed"
REVOKED = "github_installation_revoked"
_ENDED_REASONS = (RELEASED, LAPSED, REVOKED)


def is_github(connector_id: str | None) -> bool:
    return (connector_id or "").strip().lower() == GITHUB


def _row(installation_id: str, organization_id: UUID):
    return (
        ConnectorInstallation.connector_id == GITHUB,
        ConnectorInstallation.external_id == str(installation_id),
        ConnectorInstallation.organization_id == organization_id,
    )


async def is_bound_to(
    session: AsyncSession, installation_id: str, organization_id: UUID
) -> bool:
    """Whether this organization holds the installation, proven or not."""
    return (
        await session.scalar(
            select(ConnectorInstallation.id).where(
                *_row(installation_id, organization_id)
            )
        )
        is not None
    )


#: Bindings read per page when routing a delivery or listing holders.
_ORGANIZATIONS_PAGE = 100


async def _holder_rows(session: AsyncSession, installation_id: str) -> list:
    """Every row of one installation, paged rather than capped: a holder left
    out would silently stop hearing deliveries it is entitled to."""
    found: list = []
    after: tuple[object, UUID] | None = None
    while True:
        query = (
            select(
                ConnectorInstallation.organization_id,
                ConnectorInstallation.created_at,
                ConnectorInstallation.id,
                ConnectorInstallation.proven_at,
                ConnectorInstallation.backing_checked_at,
            )
            .where(
                ConnectorInstallation.connector_id == GITHUB,
                ConnectorInstallation.external_id == str(installation_id),
            )
            .order_by(ConnectorInstallation.created_at, ConnectorInstallation.id)
            .limit(_ORGANIZATIONS_PAGE)
        )
        if after is not None:
            query = query.where(
                tuple_(ConnectorInstallation.created_at, ConnectorInstallation.id)
                > tuple_(literal(after[0]), literal(after[1]))
            )
        rows = (await session.execute(query)).all()
        found.extend(rows)
        if len(rows) < _ORGANIZATIONS_PAGE:
            return found
        after = (rows[-1].created_at, rows[-1].id)


async def bound_organizations(
    session: AsyncSession, installation_id: str
) -> frozenset[UUID]:
    """Every organization holding this installation; empty if none.

    Unproven rows (migration 0063) included: they route deliveries to their
    organization until the backing check stamps or ends them. Only the bot's
    own lookup (``bound_app_installations``) asks for proven rows.
    """
    return frozenset(
        row.organization_id for row in await _holder_rows(session, installation_id)
    )


@dataclass(frozen=True, slots=True)
class Holder:
    organization_id: UUID
    bound_at: datetime
    proven: bool
    backing_checked_at: datetime | None


async def holders(session: AsyncSession, installation_id: str) -> list[Holder]:
    """The organizations holding an installation, for a GitHub admin of it."""
    return [
        Holder(
            organization_id=row.organization_id,
            bound_at=row.created_at,
            proven=row.proven_at is not None,
            backing_checked_at=row.backing_checked_at,
        )
        for row in await _holder_rows(session, installation_id)
    ]


#: Installations one organization is read for. One per GitHub account its
#: people work in -- their own, their GitHub organizations -- which is a
#: handful; the bound keeps a picker from walking past what anyone uses.
_MAX_BOUND_INSTALLATIONS = 50


async def bound_installations(
    session: AsyncSession, organization_id: UUID
) -> tuple[str, ...]:
    """Every installation the organization holds, oldest binding first.

    What a person in it may open a conversation in is drawn from these: an
    organization connected through more than one GitHub account -- someone's
    own, and the GitHub organization they work in -- reaches the repositories
    of each, and never an installation it has not bound itself.
    """
    rows = await session.scalars(
        select(ConnectorInstallation.external_id)
        .where(
            ConnectorInstallation.connector_id == GITHUB,
            ConnectorInstallation.organization_id == organization_id,
        )
        .order_by(ConnectorInstallation.created_at, ConnectorInstallation.id)
        .limit(_MAX_BOUND_INSTALLATIONS)
    )
    return tuple(str(installation_id) for installation_id in rows)


async def held_proven_by(
    session: AsyncSession, installation_id: str, organization_id: UUID
) -> bool:
    """Whether this organization holds the installation on a proven claim.

    Anything else -- not held, or held unproven -- is a claim that GitHub's
    proof can still change, so a caller about to claim asks for it.
    """
    proven_at = await session.scalar(
        select(ConnectorInstallation.proven_at).where(
            *_row(installation_id, organization_id)
        )
    )
    return proven_at is not None


async def may_install(
    session: AsyncSession, user_id: UUID | None, organization_id: UUID
) -> bool:
    """Whether this person may install apps for the organization in Lemma."""
    if user_id is None:
        return False
    access = SqlAlchemyOrganizationAccessAdapter(SqlAlchemyUnitOfWork(session))
    return await access.user_holds_organization_permission(
        user_id, organization_id, Permissions.ORG_INSTALLATION_MANAGE
    )


async def claim_installation(
    session: AsyncSession,
    *,
    installation_id: str,
    organization_id: UUID,
    user_id: UUID | None,
    administered: bool,
    refusal: AdministrationCheck | None = None,
) -> None:
    """Hold an installation for this organization, or refuse.

    Called only on an explicit act: the connect callback, or a person picking
    the installation on an account. Never on a read.

    Already this organization's: nothing to do, and no proof needed -- anyone
    in it may connect through an installation it holds; a proven claim stamps
    a row migration 0063 derived. Not this organization's -- whether or not
    another holds it -- bound here only if ``administered`` (GitHub said the
    claimant controls it) and the claimant may install apps for the
    organization in Lemma (``org.installation.manage``). Another
    organization's row is neither a reason to refuse nor a reason to accept,
    and this claim never touches it. ``refusal``, when the caller has GitHub's
    reason, picks the refusal: a missing ``members`` permission is not "not an
    admin".
    """
    proven = await session.scalar(
        select(ConnectorInstallation.proven_at.is_not(None)).where(
            *_row(installation_id, organization_id)
        )
    )
    if proven is not None:
        if (
            not proven
            and administered
            and await may_install(session, user_id, organization_id)
        ):
            await mark_backed(session, installation_id, organization_id, user_id)
        return
    if not administered:
        logger.warning(
            "connectors.github_bindings.claim_unproven.denied",
            organization_id=str(organization_id),
        )
        raise not_administered_error(refusal)
    if not await may_install(session, user_id, organization_id):
        logger.warning(
            "connectors.github_bindings.claim_not_permitted.denied",
            organization_id=str(organization_id),
        )
        raise InstallationClaimNotPermittedError()
    # Nothing on conflict: a second claim from this organization racing this
    # one bound the same row, and either way the organization holds it.
    inserted = await session.execute(
        insert(ConnectorInstallation)
        .values(
            id=uuid7(),
            connector_id=GITHUB,
            external_id=str(installation_id),
            organization_id=organization_id,
            bound_by_user_id=user_id,
            proven_at=func.now(),
            backing_checked_at=func.now(),
        )
        .on_conflict_do_nothing(
            index_elements=["connector_id", "external_id", "organization_id"]
        )
        .returning(ConnectorInstallation.id)
    )
    if inserted.scalar() is None:
        return
    logger.info(
        "connectors.github_bindings.installation_bound",
        organization_id=str(organization_id),
    )
    from app.modules.schedule.contracts.retirement import (
        reactivate_organization_schedules,
    )

    # Held again after it was let go of, lapsed or revoked: the schedules that
    # stood down for that reason run again. Any other reason is left alone.
    await reactivate_organization_schedules(
        session,
        criteria={"source": GITHUB, "installation_id": str(installation_id)},
        reasons=_ENDED_REASONS,
        organization_id=organization_id,
    )


async def mark_backed(
    session: AsyncSession,
    installation_id: str,
    organization_id: UUID,
    user_id: UUID | None,
) -> None:
    """Somebody in the organization still proves control of the installation:
    the row is proven as of now, and they are who backs it."""
    values: dict[str, object] = {
        "proven_at": func.coalesce(ConnectorInstallation.proven_at, func.now()),
        "backing_checked_at": func.now(),
    }
    if user_id is not None:
        values["bound_by_user_id"] = user_id
    await session.execute(
        update(ConnectorInstallation)
        .where(*_row(installation_id, organization_id))
        .values(**values)
    )


async def claim_for_account(
    session: AsyncSession,
    account: AccountEntity,
    installation_id: str | None,
    *,
    administered: bool,
    refusal: AdministrationCheck | None = None,
) -> None:
    """``claim_installation`` for the organization and person an account is."""
    if not installation_id or not is_github(account.connector_id):
        return
    await claim_installation(
        session,
        installation_id=installation_id,
        organization_id=account.organization_id,
        user_id=account.user_id,
        administered=administered,
        refusal=refusal,
    )


async def record_if_held(
    session: AsyncSession, account: AccountEntity, installation_id: str
) -> bool:
    """Write the account's routing key, only while its organization holds the
    installation -- in the same statement, so a release committing in between
    cannot leave the account naming an installation nobody here holds."""
    written = await session.execute(
        update(Account)
        .where(
            Account.id == account.id,
            exists().where(*_row(installation_id, account.organization_id)),
        )
        .values(external_ref=str(installation_id))
        .returning(Account.id)
    )
    return written.scalar() is not None


async def release_installation(session: AsyncSession, installation_id: str) -> int:
    """Let go of an installation GitHub says was uninstalled, everywhere.

    Only on GitHub's own signed ``installation.deleted``: the installation no
    longer exists upstream, so whoever installs the App again claims it afresh,
    with proof, organization by organization. A suspended one keeps its
    bindings: suspending is undone by unsuspending it, not by a new claim.
    Returns how many organizations held it.
    """
    released = await session.execute(
        delete(ConnectorInstallation)
        .where(
            ConnectorInstallation.connector_id == GITHUB,
            ConnectorInstallation.external_id == str(installation_id),
        )
        .returning(ConnectorInstallation.id)
    )
    return len(released.scalars().all())


@dataclass(frozen=True, slots=True)
class Ended:
    """What ending one organization's hold changed, for the caller to clear
    caches and tell people once it commits."""

    account_ids: tuple[UUID, ...]
    pod_ids: tuple[UUID, ...]


async def end_for_organization(
    session: AsyncSession,
    installation_id: str,
    organization_id: UUID,
    *,
    reason: str,
) -> Ended | None:
    """This organization stops holding the installation; the others keep theirs.

    The row is deleted: nothing but an explicit claim writes one, so nothing
    takes it back behind anybody's back. Its accounts naming the installation
    forget it, so the next read asks GitHub again instead of resting on a
    routing key that acts on nothing. Its schedules routing on it stand down
    with ``reason`` -- RELEASED, LAPSED or REVOKED -- rather than read active
    while no delivery reaches them; claiming it again switches them back on.

    ``None`` when the organization did not hold it.
    """
    ended = await session.execute(
        delete(ConnectorInstallation)
        .where(*_row(installation_id, organization_id))
        .returning(ConnectorInstallation.id)
    )
    if ended.scalar() is None:
        return None
    forgot = await session.execute(
        update(Account)
        .where(
            Account.organization_id == organization_id,
            Account.connector_id == GITHUB,
            Account.external_ref == str(installation_id),
        )
        .values(external_ref=None)
        .returning(Account.id)
    )
    from app.modules.schedule.contracts.retirement import (
        stand_down_organization_schedules,
    )

    pods = await stand_down_organization_schedules(
        session,
        criteria={"source": GITHUB, "installation_id": str(installation_id)},
        reason=reason,
        organization_id=organization_id,
    )
    logger.info(
        "connectors.github_bindings.installation_ended",
        organization_id=str(organization_id),
        reason=reason,
    )
    return Ended(account_ids=tuple(forgot.scalars().all()), pod_ids=tuple(pods))


async def rows_due(
    session: AsyncSession, *, verified_before: datetime, limit: int
) -> list[tuple[str, UUID]]:
    """Rows whose backing was last checked before ``verified_before``, never
    checked first: what the backing check works through."""
    rows = await session.execute(
        select(ConnectorInstallation.external_id, ConnectorInstallation.organization_id)
        .where(
            ConnectorInstallation.connector_id == GITHUB,
            (ConnectorInstallation.backing_checked_at.is_(None))
            | (ConnectorInstallation.backing_checked_at < verified_before),
        )
        .order_by(
            ConnectorInstallation.backing_checked_at.asc().nulls_first(),
            ConnectorInstallation.id,
        )
        .limit(limit)
    )
    return [(str(row.external_id), row.organization_id) for row in rows.all()]


async def mark_due(
    session: AsyncSession,
    *,
    installation_id: str | None = None,
    organization_id: UUID | None = None,
    bound_by_user_id: UUID | None = None,
) -> int:
    """Have the backing check look at these rows on its next run: something
    that can change who backs them just happened."""
    scope = [ConnectorInstallation.connector_id == GITHUB]
    if installation_id is not None:
        scope.append(ConnectorInstallation.external_id == str(installation_id))
    if organization_id is not None:
        scope.append(ConnectorInstallation.organization_id == organization_id)
    if bound_by_user_id is not None:
        scope.append(ConnectorInstallation.bound_by_user_id == bound_by_user_id)
    marked = await session.execute(
        update(ConnectorInstallation)
        .where(*scope)
        .values(backing_checked_at=None)
        .returning(ConnectorInstallation.id)
    )
    return len(marked.scalars().all())


async def touch_checked(
    session: AsyncSession, installation_id: str, organization_id: UUID
) -> None:
    """GitHub could not say who backs it: keep the row as it is, and look again
    on the next day's run rather than on every one."""
    await session.execute(
        update(ConnectorInstallation)
        .where(*_row(installation_id, organization_id))
        .values(backing_checked_at=func.now())
    )


class InstallationBindings:
    """The binding reads, over one session.

    What the reconciler is handed rather than reaching for module functions,
    so a test can stand in front of the database without patching the
    reconciler's own names. It claims nothing: a read never binds.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def holds(self, organization_id: UUID, installation_id: str) -> bool:
        return await is_bound_to(self._session, installation_id, organization_id)

    async def may_claim(self, user_id: UUID | None, organization_id: UUID) -> bool:
        """Whether Lemma lets this person install apps for the organization:
        the half of a claim GitHub's proof does not cover."""
        return await may_install(self._session, user_id, organization_id)

    async def record(self, account: AccountEntity, installation_id: str) -> bool:
        return await record_if_held(self._session, account, installation_id)


async def routable_external_ref(
    session: AsyncSession, account: AccountEntity
) -> str | None:
    """The account's upstream tenant, as far as acting on it is concerned.

    For every connector but GitHub this is ``external_ref`` unchanged. For
    GitHub it is the installation only while that installation is bound to the
    account's own organization: an account naming an installation its
    organization does not hold mints no App token for it and provisions no
    routing key on it, whoever else holds it.
    """
    ref = account.external_ref
    if not ref or not is_github(account.connector_id):
        return ref
    if await is_bound_to(session, ref, account.organization_id):
        return str(ref)
    logger.warning(
        "connectors.github_bindings.unbound_installation_ignored.denied",
        account_id=str(account.id),
    )
    return None


__all__ = [
    "LAPSED",
    "RELEASED",
    "REVOKED",
    "Ended",
    "Holder",
    "InstallationBindings",
    "bound_installations",
    "bound_organizations",
    "claim_for_account",
    "claim_installation",
    "end_for_organization",
    "held_proven_by",
    "holders",
    "is_bound_to",
    "is_github",
    "mark_backed",
    "mark_due",
    "may_install",
    "record_if_held",
    "release_installation",
    "routable_external_ref",
    "rows_due",
    "touch_checked",
]
