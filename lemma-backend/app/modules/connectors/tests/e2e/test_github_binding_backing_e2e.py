"""An organization's hold on a GitHub installation lasts only while backed.

The row gives a Lemma organization the App's token on every repository of the
GitHub account and its webhooks. It is written on one person's proof, and
GitHub moves on without telling Lemma: that person leaves the GitHub
organization, or stops being its admin. The backing check asks GitHub, as the
App, whether one of the organization's installation managers still controls
the installation, and:

- keeps the row, stamping it -- proven, if migration 0063 derived it;
- ends it when GitHub says nobody here does: the organization's accounts
  forget the installation and its schedules on it stand down, while every
  other organization holding it keeps its own;
- keeps it untouched when GitHub cannot say -- the installation never granted
  Members: read.

GitHub's membership answer comes through the HTTP boundary
(``tests/support/fake_github.py``); which GitHub account an installation is on,
and its token, are the App's own key's to fetch and are handed in.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import func, select, update

from app.core.api.dependencies import get_uow_factory
from app.modules.connectors.domain.app_installation import AppInstallation
from app.modules.connectors.infrastructure.models.connector_installation import (
    ConnectorInstallation,
)
from app.modules.connectors.services.auth.github_binding_backing import (
    Verdict,
    check_row,
)
from app.modules.connectors.services.auth.github_bindings import (
    claim_installation,
    rows_due,
)
from app.modules.connectors.tests.e2e.test_github_installation_binding_e2e import (  # noqa: F401
    _account_in,
    _accounts_on,
    _github_connector,
    _holders,
    _installation_id,
    _org_of_someone_else,
    github,  # fixture
)
from app.modules.connectors.tests.e2e.test_github_installation_several_orgs_e2e import (
    _github_schedule,
    _pod_in,
    _schedule_standing,
)
from app.modules.test_support.e2e_authz import auth_headers, invite_org_member

pytestmark = pytest.mark.e2e


def _on_octo(installation_id: str):
    async def fetch(asked: str):
        assert asked == installation_id
        return AppInstallation(
            installation_id=asked,
            account_login="octo",
            account_type="Organization",
            checked=True,
        )

    return fetch


async def _mint(_installation_id: str) -> str:
    return "ghs_octo"


async def _check(installation_id: str, organization_id: str):
    return await check_row(
        get_uow_factory(),
        installation_id,
        UUID(organization_id),
        fetch=_on_octo(installation_id),
        mint=_mint,
    )


async def _row(db_session, installation_id: str, organization_id: str):
    db_session.expire_all()
    return (
        await db_session.execute(
            select(
                ConnectorInstallation.proven_at,
                ConnectorInstallation.backing_checked_at,
                ConnectorInstallation.bound_by_user_id,
            ).where(
                ConnectorInstallation.external_id == installation_id,
                ConnectorInstallation.organization_id == UUID(organization_id),
            )
        )
    ).one_or_none()


async def _held(
    scenario, db_session, installation_id: str, *, login: str, proven: bool = True
) -> str:
    """The scenario's organization holds the installation, and its owner has
    GitHub connected there as ``login``, on the installation."""
    await scenario.create_org(name_prefix="Backing")
    await _github_connector(db_session)
    org_id = scenario.org_id
    if proven:
        await claim_installation(
            db_session,
            installation_id=installation_id,
            organization_id=UUID(org_id),
            user_id=UUID(scenario.owner_user["id"]),
            administered=True,
        )
    else:
        db_session.add(
            ConnectorInstallation(
                connector_id="github",
                external_id=installation_id,
                organization_id=UUID(org_id),
                proven_at=None,
            )
        )
    await db_session.commit()
    await _account_in(
        db_session,
        org_id=org_id,
        user_id=scenario.owner_user["id"],
        token=f"gho_{login}",
        login=login,
        external_ref=installation_id,
    )
    return org_id


async def test_an_installation_manager_still_its_github_admin_keeps_it(
    scenario,
    db_session,
    github,  # noqa: F811
):
    installation_id = _installation_id()
    github.install(installation_id, on="octo")
    org_id = await _held(scenario, db_session, installation_id, login="octo-admin")

    answer = await _check(installation_id, org_id)

    assert answer.verdict is Verdict.BACKED
    proven_at, checked_at, backer = await _row(db_session, installation_id, org_id)
    assert proven_at is not None and checked_at is not None
    assert backer == UUID(scenario.owner_user["id"])


async def test_a_derived_binding_its_admin_backs_is_stamped_proven(
    scenario,
    db_session,
    github,  # noqa: F811
):
    installation_id = _installation_id()
    github.install(installation_id, on="octo")
    org_id = await _held(
        scenario, db_session, installation_id, login="octo-admin", proven=False
    )

    assert (await _check(installation_id, org_id)).verdict is Verdict.BACKED

    proven_at, _, _ = await _row(db_session, installation_id, org_id)
    assert proven_at is not None


async def test_nobody_here_its_admin_any_more_ends_this_orgs_hold_only(
    scenario,
    db_session,
    github,  # noqa: F811
):
    """The case the review found: whoever bound the installation is no longer
    a GitHub admin of it, and nobody else in the organization is. Its hold
    ends -- accounts forget it, its schedules stand down -- and another
    organization's hold, backed by its own admin, is untouched."""
    installation_id = _installation_id()
    github.install(installation_id, on="octo")
    # The scenario owner is now only a member of `octo` on GitHub.
    org_id = await _held(scenario, db_session, installation_id, login="mallory")
    schedule = await _github_schedule(
        db_session,
        pod_id=await _pod_in(
            scenario, auth_headers(scenario.owner_user), org_id, "Lapsed"
        ),
        user_id=scenario.owner_user["id"],
        installation_id=installation_id,
    )
    other_person, _, other_org = await _org_of_someone_else(scenario, "backing-b")
    await claim_installation(
        db_session,
        installation_id=installation_id,
        organization_id=UUID(other_org),
        user_id=UUID(other_person["id"]),
        administered=True,
    )
    await db_session.commit()

    answer = await _check(installation_id, org_id)

    assert answer.verdict is Verdict.UNBACKED
    assert await _holders(db_session, installation_id) == {UUID(other_org)}
    [account] = await _accounts_on(db_session, org_id)
    assert account.external_ref is None
    assert await _schedule_standing(db_session, schedule) == (
        False,
        "github_installation_lapsed",
    )


async def test_a_plain_member_who_is_a_github_admin_backs_nothing(
    scenario,
    db_session,
    github,  # noqa: F811
):
    """Backing needs both halves of a claim: control on GitHub and
    `org.installation.manage` here. A GitHub admin who is a plain member of
    the Lemma organization is no backer."""
    installation_id = _installation_id()
    github.install(installation_id, on="octo")
    org_id = await _held(scenario, db_session, installation_id, login="mallory")
    member = await scenario.create_user("backing-member")
    await invite_org_member(
        scenario.owner_client, scenario.async_client, org_id=org_id, user=member
    )
    await _account_in(
        db_session,
        org_id=org_id,
        user_id=member["id"],
        token="gho_octo-admin",
        login="octo-admin",
    )

    assert (await _check(installation_id, org_id)).verdict is Verdict.UNBACKED
    assert UUID(org_id) not in await _holders(db_session, installation_id)


async def test_github_unable_to_say_keeps_the_hold(
    scenario,
    db_session,
    github,  # noqa: F811
):
    """The installation never granted Members: read: GitHub refuses to say
    who its admins are, which is not a "no" about anybody."""
    installation_id = _installation_id()
    github.install(installation_id, on="octo", members=False)
    org_id = await _held(scenario, db_session, installation_id, login="mallory")

    assert (await _check(installation_id, org_id)).verdict is Verdict.UNKNOWN

    assert UUID(org_id) in await _holders(db_session, installation_id)
    _, checked_at, _ = await _row(db_session, installation_id, org_id)
    assert checked_at is not None, "it would be asked again on every run"


async def test_a_row_is_due_daily_and_at_once_when_github_says_members_changed(
    scenario,
    db_session,
    github,  # noqa: F811
):
    """Checked today, a row waits a day -- unless GitHub's `organization`
    delivery says somebody left or joined, which makes it due now."""
    from app.modules.connectors.infrastructure.webhook_sources.github import (
        _recheck_backing,
    )

    installation_id = _installation_id()
    github.install(installation_id, on="octo")
    org_id = await _held(scenario, db_session, installation_id, login="octo-admin")
    await db_session.execute(
        update(ConnectorInstallation)
        .where(ConnectorInstallation.external_id == installation_id)
        .values(backing_checked_at=func.now())
    )
    await db_session.commit()

    async def _due() -> bool:
        db_session.expire_all()
        due = await rows_due(
            db_session,
            verified_before=datetime.now(UTC) - timedelta(days=1),
            limit=10_000,
        )
        return (installation_id, UUID(org_id)) in due

    assert not await _due()
    await _recheck_backing(installation_id)
    assert await _due()
