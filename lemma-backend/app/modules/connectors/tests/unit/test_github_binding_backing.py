"""Who still backs an organization's hold on a GitHub installation.

The verdict decides whether a Lemma organization keeps the App's token on
every repository of a GitHub account and its webhooks, so each branch is
pinned: GitHub's "yes" keeps the row, its definite "no" ends it, and anything
GitHub could not say keeps it -- not knowing is not a "no".
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.modules.connectors.domain.app_installation import AppInstallation
from app.modules.connectors.services.auth.github_app import GitHubAppUnavailable
from app.modules.connectors.services.auth.github_binding_backing import (
    Candidate,
    CannotTell,
    Verdict,
    judge,
)

pytestmark = pytest.mark.unit

_ALICE = Candidate(user_id=uuid4(), login="alice")
_BOB = Candidate(user_id=uuid4(), login="Bob")


def _on(login: str, account_type: str = "Organization"):
    async def fetch(installation_id: str):
        return AppInstallation(
            installation_id=installation_id,
            account_login=login,
            account_type=account_type,
            checked=True,
        )

    return fetch


async def _mint(_installation_id: str) -> str:
    return "ghs_installation"


class _Roles:
    """GitHub's membership answers, recording who was asked about."""

    def __init__(self, by_login) -> None:
        self.by_login = by_login
        self.asked: list[tuple[str, str]] = []

    async def __call__(self, token: str, organization: str, login: str):
        self.asked.append((organization, login))
        role = self.by_login.get(login)
        if isinstance(role, Exception):
            raise role
        return role


def _roles(**by_login):
    return _Roles(by_login)


async def test_an_admin_of_the_github_organization_backs_it():
    answer = await judge(
        "7",
        [_ALICE, _BOB],
        fetch=_on("mercari"),
        mint=_mint,
        membership=_roles(alice="member", Bob="admin"),
    )

    assert answer.verdict is Verdict.BACKED
    assert answer.backer == _BOB.user_id


async def test_members_who_are_not_admins_do_not():
    answer = await judge(
        "7",
        [_ALICE, _BOB],
        fetch=_on("mercari"),
        mint=_mint,
        membership=_roles(alice="member", Bob=None),
    )

    assert answer.verdict is Verdict.UNBACKED


async def test_nobody_to_ask_is_nobody_backing_it():
    """An organization with no installation manager connected to GitHub has
    nobody who could prove control of it."""
    answer = await judge("7", [], fetch=_on("mercari"), mint=_mint)

    assert answer.verdict is Verdict.UNBACKED


async def test_an_installation_without_members_read_cannot_be_judged():
    """GitHub refuses to say who its admins are: not a "no" about anybody."""
    answer = await judge(
        "7",
        [_ALICE],
        fetch=_on("mercari"),
        mint=_mint,
        membership=_roles(alice=CannotTell("403")),
    )

    assert answer.verdict is Verdict.UNKNOWN


async def test_one_unanswered_question_keeps_a_no_from_counting():
    answer = await judge(
        "7",
        [_ALICE, _BOB],
        fetch=_on("mercari"),
        mint=_mint,
        membership=_roles(alice=None, Bob=CannotTell("502")),
    )

    assert answer.verdict is Verdict.UNKNOWN


async def test_a_yes_counts_whatever_else_went_unanswered():
    answer = await judge(
        "7",
        [_ALICE, _BOB],
        fetch=_on("mercari"),
        mint=_mint,
        membership=_roles(alice=CannotTell("502"), Bob="admin"),
    )

    assert answer.verdict is Verdict.BACKED


async def test_a_personal_installation_is_backed_by_its_own_user():
    """No membership to ask: the GitHub user it is installed on is its owner.
    Logins compare without case, as GitHub's do."""
    membership = _roles()
    answer = await judge(
        "7",
        [_ALICE, _BOB],
        fetch=_on("bob", "User"),
        mint=_mint,
        membership=membership,
    )

    assert answer.verdict is Verdict.BACKED
    assert answer.backer == _BOB.user_id
    assert membership.asked == []


async def test_a_personal_installation_nobody_here_is_is_unbacked():
    answer = await judge("7", [_ALICE], fetch=_on("carol", "User"), mint=_mint)

    assert answer.verdict is Verdict.UNBACKED


async def test_github_not_saying_what_the_installation_is_keeps_it():
    async def _silent(_installation_id):
        return None

    answer = await judge("7", [_ALICE], fetch=_silent, mint=_mint)

    assert answer.verdict is Verdict.UNKNOWN


async def test_no_installation_token_keeps_it():
    async def _refused(_installation_id):
        raise GitHubAppUnavailable("no key")

    answer = await judge("7", [_ALICE], fetch=_on("mercari"), mint=_refused)

    assert answer.verdict is Verdict.UNKNOWN
