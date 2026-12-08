"""Resolving an installation without a redirect and without a webhook.

This is the load-bearing claim of the design: the connect redirect provably does
not always fire -- an organization owner approving a request hours later sends
nothing, and editing an installation's repository list sends nothing at all --
so the system has to be able to find out by asking.

And a read is only a read: it never binds an installation to the organization.
One the organization holds is recorded on the account; one it does not hold is
offered to somebody who could claim it, and picking it is the claim.
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.modules.connectors.services.auth import github_reconciler
from app.modules.connectors.domain.github_administration import (
    Administration,
    AdministrationCheck,
)
from app.modules.connectors.services.auth.github_installation import (
    InstallationChoice,
    InstallationOutcome,
    InstallState,
    WaitingOn,
)
from app.modules.connectors.services.auth.github_reconciler import (
    GithubInstallationReconciler,
)

pytestmark = pytest.mark.unit


class _Cache:
    """A cache, so the test asserts on behaviour rather than on Redis."""

    def __init__(self) -> None:
        self.values: dict[str, object] = {}

    async def get_json(self, key: str):
        return self.values.get(key)

    async def set_json(self, key: str, value: object, **_kwargs) -> None:
        self.values[key] = value

    async def delete(self, key: str) -> None:
        self.values.pop(key, None)


class _Service:
    def __init__(self) -> None:
        self.commits = 0
        self.uow = SimpleNamespace(commit=self._commit)

    async def _commit(self) -> None:
        self.commits += 1


def _account(**overrides):
    base = {
        "id": uuid4(),
        "user_id": uuid4(),
        "organization_id": uuid4(),
        "connector_id": "github",
        "external_ref": None,
        "credentials": {"access_token": "gho_token"},
    }
    return SimpleNamespace(**{**base, **overrides})


class _Bindings:
    """The binding table, as the reconciler is handed it: nothing is held by
    anybody unless a test says so. It has no claim: a read never makes one."""

    def __init__(
        self, holders: dict[str, set[object]] | None = None, *, may_claim: bool = True
    ) -> None:
        self.holders = {key: set(value) for key, value in (holders or {}).items()}
        self.permitted = may_claim
        self.recorded: list[tuple[object, str]] = []

    async def holds(self, organization_id, installation_id: str) -> bool:
        return organization_id in self.holders.get(installation_id, set())

    async def may_claim(self, user_id, organization_id) -> bool:
        return self.permitted

    async def record(self, account, installation_id: str) -> bool:
        if not await self.holds(account.organization_id, installation_id):
            return False
        self.recorded.append((account.id, installation_id))
        return True


def _held_by(account, installation_id: str = "158040062", **kwargs) -> _Bindings:
    return _Bindings({installation_id: {account.organization_id}}, **kwargs)


async def _administered(_token: str, _installation_id: str) -> Administration:
    return AdministrationCheck(Administration.ADMINISTERED)


def _reconciler(service, cache, *, bindings=None, prove=_administered, budget=None):
    return GithubInstallationReconciler(
        service, cache, bindings=bindings or _Bindings(), prove=prove, budget=budget
    )


@pytest.fixture
def answers(monkeypatch):
    """Whatever GitHub is pretending to say, and how often it was asked."""

    calls: list[str] = []

    def _set(outcome: InstallationOutcome):
        async def _resolve(token, **_kwargs):
            calls.append(token)
            return outcome

        monkeypatch.setattr(github_reconciler, "resolve_outcome", _resolve)

    async def _credentials(account, _user_id, **_kwargs):
        return account.credentials

    monkeypatch.setattr(github_reconciler, "fresh_credentials", _credentials)
    return _set, calls


def _one(installation_id: str = "158040062") -> InstallationOutcome:
    return InstallationOutcome(
        InstallState.READY,
        installation_id=installation_id,
        choices=(InstallationChoice(installation_id, "acme", "Organization", "all"),),
    )


async def test_a_budget_bounds_a_slow_github_and_remembers_nothing(answers):
    """A page that renders rows it already has gives GitHub a budget. Past
    it, the read raises rather than hang; nothing is written or remembered,
    so the next read asks again."""
    import asyncio

    setter, _ = answers
    setter(_one())

    async def _hangs(_token: str, _installation_id: str) -> Administration:
        await asyncio.sleep(30)
        return AdministrationCheck(Administration.ADMINISTERED)

    service, cache, bindings = _Service(), _Cache(), _Bindings()
    reconciler = _reconciler(
        service, cache, bindings=bindings, prove=_hangs, budget=0.05
    )

    with pytest.raises(TimeoutError):
        await asyncio.wait_for(reconciler.outcome(_account()), timeout=5)

    assert bindings.recorded == []
    assert cache.values == {}
    assert service.commits == 0


async def test_one_the_org_holds_made_out_of_band_is_picked_up(answers):
    """Nobody came back through a redirect and no webhook was delivered. The
    account still ends up on the installation its organization holds."""
    setter, _ = answers
    setter(_one())
    service, account = _Service(), _account()
    bindings = _held_by(account)

    outcome = await _reconciler(service, _Cache(), bindings=bindings).outcome(account)

    assert outcome.state is InstallState.READY
    assert account.external_ref == "158040062"
    assert bindings.recorded == [(account.id, "158040062")]
    assert service.commits == 1


async def test_ready_is_never_remembered(answers):
    """The routing key just written answers the next read; a READY in the
    cache would outlive the organization letting the installation go."""
    setter, _ = answers
    setter(_one())
    cache, account = _Cache(), _account()

    await _reconciler(_Service(), cache, bindings=_held_by(account)).outcome(account)

    assert cache.values == {}


async def test_one_let_go_of_between_the_read_and_the_write_is_not_ready(answers):
    """The account's routing key is written only while the organization still
    holds the installation; lost in between, the read says so."""
    setter, _ = answers
    setter(_one())
    account = _account()

    class _LetGoMeanwhile(_Bindings):
        async def holds(self, organization_id, installation_id):
            return True

        async def record(self, account, installation_id):
            return False

    outcome = await _reconciler(
        _Service(), _Cache(), bindings=_LetGoMeanwhile()
    ).outcome(account)

    assert outcome.state is InstallState.PENDING_APPROVAL
    assert account.external_ref is None


async def test_a_bound_account_costs_nothing(answers):
    """The common path. Asking would spend the person's own rate limit to be
    told what the column already says."""
    setter, calls = answers
    setter(InstallationOutcome(InstallState.INSTALL_REQUIRED))
    account = _account(external_ref="158040062")

    outcome = await _reconciler(
        _Service(), _Cache(), bindings=_held_by(account)
    ).outcome(account)

    assert outcome.installation_id == "158040062"
    assert calls == []


async def test_an_account_naming_an_installation_its_org_does_not_hold_is_not_ready(
    answers,
):
    """It mints nothing there, so READY would be the lie the Connections page
    told: the account names an installation only another organization holds."""
    setter, calls = answers
    setter(_one())
    account = _account(external_ref="158040062")
    elsewhere = _Bindings({"158040062": {uuid4()}})

    outcome = await _reconciler(_Service(), _Cache(), bindings=elsewhere).outcome(
        account
    )

    assert outcome.state is not InstallState.READY
    assert calls == ["gho_token"]


class TestAReadNeverBinds:
    """Binding is an explicit act -- the connect callback, or picking one on
    the account. A read that bound would undo an organization letting the
    installation go, on the next page load, on the proof of whoever let it go.
    """

    async def test_a_github_admin_who_may_install_here_is_offered_it(self, answers):
        setter, _ = answers
        setter(_one())
        service, account, bindings = _Service(), _account(), _Bindings()

        outcome = await _reconciler(service, _Cache(), bindings=bindings).outcome(
            account
        )

        assert outcome.state is InstallState.CHOOSE_INSTALL
        assert [one.installation_id for one in outcome.choices] == ["158040062"]
        assert bindings.recorded == []
        assert account.external_ref is None
        assert service.commits == 0

    async def test_one_another_org_holds_is_offered_the_same(self, answers):
        """Another organization's row is neither a reason to refuse nor a
        reason to accept: this one earns its own."""
        setter, _ = answers
        setter(_one())
        account = _account()

        outcome = await _reconciler(
            _Service(), _Cache(), bindings=_Bindings({"158040062": {uuid4()}})
        ).outcome(account)

        assert outcome.state is InstallState.CHOOSE_INSTALL

    async def test_the_offer_carries_the_installation_even_with_no_choices(
        self, answers
    ):
        setter, _ = answers
        setter(InstallationOutcome(InstallState.READY, installation_id="9"))

        outcome = await _reconciler(_Service(), _Cache()).outcome(_account())

        assert [one.installation_id for one in outcome.choices] == ["9"]


@pytest.mark.parametrize(
    ("said", "may_claim", "waits_on"),
    [
        (AdministrationCheck(Administration.NOT_ADMIN), True, WaitingOn.GITHUB_ADMIN),
        (
            AdministrationCheck(Administration.MISSING_MEMBERS_PERMISSION),
            True,
            WaitingOn.GITHUB_PERMISSION,
        ),
        (
            AdministrationCheck(Administration.ADMINISTERED),
            False,
            WaitingOn.LEMMA_ADMIN,
        ),
    ],
)
async def test_a_wait_says_whose_act_it_waits_on(answers, said, may_claim, waits_on):
    setter, _ = answers
    setter(_one())

    async def _prove(_token, _installation_id):
        return said

    outcome = await _reconciler(
        _Service(), _Cache(), bindings=_Bindings(may_claim=may_claim), prove=_prove
    ).outcome(_account())

    assert outcome.state is InstallState.PENDING_APPROVAL
    assert outcome.waiting_on is waits_on


class TestSomebodyElsesRead:
    """A shared account read on the Connections page by someone who is not
    its owner: GitHub is not asked whether the owner administers anything on
    their behalf, and nothing such a read hears is remembered."""

    async def test_it_proves_nothing_and_waits_on_a_github_admin(self, answers):
        setter, _ = answers
        setter(_one())
        proved: list[str] = []

        async def _prove(token, installation_id):
            proved.append(installation_id)
            return AdministrationCheck(Administration.ADMINISTERED)

        cache = _Cache()
        outcome = await _reconciler(_Service(), cache, prove=_prove).outcome(
            _account(), owner=False
        )

        assert outcome.state is InstallState.PENDING_APPROVAL
        assert outcome.waiting_on is WaitingOn.GITHUB_ADMIN
        assert proved == []
        assert cache.values == {}

    async def test_it_records_one_the_org_already_holds(self, answers):
        setter, _ = answers
        setter(_one())
        account = _account()
        bindings = _held_by(account)

        outcome = await _reconciler(_Service(), _Cache(), bindings=bindings).outcome(
            account, owner=False
        )

        assert outcome.state is InstallState.READY
        assert bindings.recorded == [(account.id, "158040062")]

    async def test_it_reads_no_cached_answer_of_the_owners(self, answers):
        setter, calls = answers
        setter(InstallationOutcome(InstallState.INSTALL_REQUIRED))
        account, cache = _account(), _Cache()
        await _reconciler(_Service(), cache).outcome(account)

        await _reconciler(_Service(), cache).outcome(account, owner=False)

        assert len(calls) == 2


async def test_refresh_asks_again_even_when_bound(answers):
    setter, calls = answers
    setter(_one("200000001"))
    account = _account(external_ref="158040062")
    bindings = _Bindings(
        {"158040062": {account.organization_id}, "200000001": {account.organization_id}}
    )

    await _reconciler(_Service(), _Cache(), bindings=bindings).outcome(
        account, force=True
    )

    assert calls == ["gho_token"]
    assert account.external_ref == "200000001"


async def test_repeated_reads_of_an_unbound_account_ask_once(answers):
    """A page listing several accounts, or somebody clicking about, must not
    spend one GitHub call per render."""
    setter, calls = answers
    setter(InstallationOutcome(InstallState.INSTALL_REQUIRED))
    reconciler = _reconciler(_Service(), _Cache())
    account = _account()

    first = await reconciler.outcome(account)
    second = await reconciler.outcome(account)

    assert first.state is second.state is InstallState.INSTALL_REQUIRED
    assert calls == ["gho_token"]


async def test_invalidating_makes_the_next_read_ask(answers):
    setter, calls = answers
    setter(InstallationOutcome(InstallState.INSTALL_REQUIRED))
    cache = _Cache()
    reconciler = _reconciler(_Service(), cache)
    account = _account()

    await reconciler.outcome(account)
    await reconciler.invalidate(account.id)
    await reconciler.outcome(account)

    assert len(calls) == 2


async def test_several_installations_survive_the_cache(answers):
    """The picker needs the choices, so they have to round-trip."""
    setter, _ = answers
    setter(
        InstallationOutcome(
            InstallState.CHOOSE_INSTALL,
            choices=(
                InstallationChoice("1", "octo", "User", "all"),
                InstallationChoice("2", "acme", "Organization", "selected"),
            ),
        )
    )
    reconciler = _reconciler(_Service(), _Cache())
    account = _account()

    await reconciler.outcome(account)
    cached = await reconciler.outcome(account)

    assert cached.state is InstallState.CHOOSE_INSTALL
    assert [choice.account_login for choice in cached.choices] == ["octo", "acme"]
    assert cached.choices[1].manage_url.endswith(
        "/organizations/acme/settings/installations/2"
    )


async def test_a_wait_survives_the_cache(answers):
    setter, _ = answers
    setter(_one())

    async def _cannot_tell(_token, _installation_id):
        return AdministrationCheck(Administration.MISSING_MEMBERS_PERMISSION)

    reconciler = _reconciler(_Service(), _Cache(), prove=_cannot_tell)
    account = _account()

    await reconciler.outcome(account)
    cached = await reconciler.outcome(account)

    assert cached.waiting_on is WaitingOn.GITHUB_PERMISSION


async def test_a_credential_with_no_token_is_not_a_missing_installation(answers):
    """Sending somebody to install an App they may already have is worse than
    saying nothing."""
    setter, calls = answers
    setter(_one("1"))
    account = _account(credentials={})

    outcome = await _reconciler(_Service(), _Cache()).outcome(account)

    assert outcome.state is InstallState.INSTALL_REQUIRED
    assert calls == []


async def test_other_connectors_are_never_asked_about_installations(answers):
    setter, calls = answers
    setter(InstallationOutcome(InstallState.INSTALL_REQUIRED))
    account = _account(connector_id="slack")

    outcome = await _reconciler(_Service(), _Cache()).outcome(account)

    assert outcome.state is InstallState.READY
    assert calls == []


class TestTheCacheCannotBreakAnything:
    """One boundary covers the cache read, write and invalidation.

    That consolidation is only safe if a failing cache stays survivable in all
    three directions, so each is pinned here: a read that fails is a miss and
    the answer is fetched, a write that fails is silent, and an invalidation
    that fails does not surface -- `bind_account_installation` commits before
    it invalidates, so an escaping error would report failure for work that
    already succeeded.
    """

    class _BrokenCache(_Cache):
        def __init__(self, *, failing: str) -> None:
            super().__init__()
            self.failing = failing

        async def get_json(self, key: str):
            if self.failing == "get":
                raise ConnectionError("redis is gone")
            return await super().get_json(key)

        async def set_json(self, key: str, value: object, **kwargs) -> None:
            if self.failing == "set":
                raise ConnectionError("redis is gone")
            await super().set_json(key, value, **kwargs)

        async def delete(self, key: str) -> None:
            if self.failing == "delete":
                raise ConnectionError("redis is gone")
            await super().delete(key)

    async def test_a_failing_read_is_a_miss_and_github_is_asked(self, answers, caplog):
        setter, calls = answers
        setter(InstallationOutcome(InstallState.INSTALL_REQUIRED))
        reconciler = _reconciler(_Service(), self._BrokenCache(failing="get"))

        with caplog.at_level("WARNING"):
            outcome = await reconciler.outcome(_account())

        assert outcome.state is InstallState.INSTALL_REQUIRED
        assert calls == ["gho_token"], "a broken cache stopped the lookup"
        assert "connectors.github_reconciler.cache_unavailable.degraded" in caplog.text

    async def test_a_failing_write_does_not_surface(self, answers, caplog):
        setter, _ = answers
        setter(InstallationOutcome(InstallState.INSTALL_REQUIRED))
        reconciler = _reconciler(_Service(), self._BrokenCache(failing="set"))

        with caplog.at_level("WARNING"):
            outcome = await reconciler.outcome(_account())

        assert outcome.state is InstallState.INSTALL_REQUIRED
        assert "connectors.github_reconciler.cache_unavailable.degraded" in caplog.text

    async def test_a_failing_invalidation_does_not_surface(self, answers, caplog):
        """The one with a committed write behind it."""
        reconciler = _reconciler(_Service(), self._BrokenCache(failing="delete"))

        with caplog.at_level("WARNING"):
            await reconciler.invalidate("some-account")

        assert "connectors.github_reconciler.cache_unavailable.degraded" in caplog.text
