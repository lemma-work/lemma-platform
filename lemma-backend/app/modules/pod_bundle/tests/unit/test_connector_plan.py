"""Planning a bundle's pod connectors, and checking the importer's choices.

The plan builder runs over a fake :class:`ConnectorLookup` -- the importing
pod's declared connectors, the org's installations, the importer's accounts
and authority -- so what is tested is the plan's own decisions: which
installation is the default, what blocks, what only warns, and that no account
is ever shared by default.
"""

from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from app.modules.pod_bundle.domain.connector_plan import (
    AccountOption,
    ConnectorChoice,
    ConnectorPlanStatus,
    DeclaredConnector,
    InstallationOption,
    resolve_connector_choices,
)
from app.modules.pod_bundle.domain.errors import BundleInvalidError
from app.modules.pod_bundle.domain.state import StepKind, StepStatus
from app.modules.pod_bundle.infrastructure.plan_builder import PlanBuilder


class _Lookup:
    def __init__(
        self,
        *,
        declared: dict[str, DeclaredConnector] | None = None,
        installations: dict[str, list[InstallationOption]] | None = None,
        accounts: list[AccountOption] | None = None,
        may_install: bool = False,
        installable: set[str] | None = None,
    ):
        self._declared = declared or {}
        self._installations = installations or {}
        self._accounts = accounts or []
        self._may_install = may_install
        self._installable = installable or set()
        self.asked_accounts_for: list[list[UUID]] = []

    async def declared(self):
        return dict(self._declared)

    async def installations(self, connector_ids):
        return {
            c: self._installations[c] for c in connector_ids if c in self._installations
        }

    async def own_accounts(self, auth_config_ids):
        self.asked_accounts_for.append(list(auth_config_ids))
        return [a for a in self._accounts if a.auth_config_id in set(auth_config_ids)]

    async def may_install(self):
        return self._may_install

    async def installable(self, connector_id):
        return connector_id in self._installable


class _NoResources:
    async def table_names(self):
        return set()

    async def table_manifest(self, name):
        return None

    async def function_names(self):
        return set()

    async def agent_names(self):
        return set()

    async def workflow_names(self):
        return set()

    async def schedule_names(self):
        return set()

    async def app_names(self):
        return set()

    async def surface_names(self):
        return set()

    async def machine_names(self):
        return set()

    async def machine_refusals(self, machines):
        return []


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _bundle(tmp_path: Path) -> Path:
    root = tmp_path / "bundle"
    _write(root / "pod.json", {"name": "support", "format_version": 3})
    _write(
        root / "connectors" / "support-inbox" / "support-inbox.json",
        {"connector": "gmail", "mode": "SHARED", "purpose": "Team mailbox"},
    )
    _write(
        root / "connectors" / "crm" / "crm.json",
        {"connector": "hubspot", "mode": "PER_MEMBER", "required": True},
    )
    _write(
        root / "schedules" / "on_mail" / "on_mail.json",
        {
            "name": "on_mail",
            "schedule_type": "WEBHOOK",
            "pod_connector": "support-inbox",
        },
    )
    _write(
        root / "agents" / "triage" / "triage.json",
        {
            "name": "triage",
            "instruction": "Triage.",
            "permissions": {
                "grants": [
                    {
                        "resource_type": "connector",
                        "resource_name": "support-inbox",
                        "permission_ids": ["connector.use"],
                    }
                ]
            },
        },
    )
    return root


def _install(name: str, *, default: bool = False) -> InstallationOption:
    return InstallationOption(auth_config_id=uuid4(), name=name, is_default=default)


async def _plan(root: Path, lookup: _Lookup):
    return await PlanBuilder(_NoResources(), connectors=lookup).build_plan(
        bundle_root=root
    )


async def test_connectors_are_planned_first_with_the_orgs_default_installation(
    tmp_path,
):
    gmail_default, gmail_other = _install("gmail", default=True), _install("gmail-2")
    hubspot = _install("hubspot", default=True)
    plan = await _plan(
        _bundle(tmp_path),
        _Lookup(
            installations={"gmail": [gmail_default, gmail_other], "hubspot": [hubspot]}
        ),
    )

    kinds = [step.kind for step in plan.steps]
    assert kinds[:2] == [StepKind.CONNECTOR, StepKind.CONNECTOR]
    assert StepKind.CONNECTOR not in kinds[2:]
    by_slug = {c.slug: c for c in plan.connectors}
    inbox = by_slug["support-inbox"]
    # Several installations: the plan shows the choice, the default chosen.
    assert [o.name for o in inbox.installations] == ["gmail", "gmail-2"]
    assert inbox.auth_config_id == gmail_default.auth_config_id
    assert inbox.used_by == ["schedules/on_mail", "agents/triage"]
    assert by_slug["crm"].status is ConnectorPlanStatus.READY
    assert any("members will be asked to connect" in w for w in plan.warnings)


async def test_a_shared_connector_offers_only_the_importers_own_accounts_and_shares_none(
    tmp_path,
):
    gmail = _install("gmail", default=True)
    mine = AccountOption(
        account_id=uuid4(), auth_config_id=gmail.auth_config_id, label="me@x"
    )
    plan = await _plan(
        _bundle(tmp_path),
        _Lookup(
            installations={"gmail": [gmail], "hubspot": [_install("hubspot")]},
            accounts=[mine],
        ),
    )

    inbox = next(c for c in plan.connectors if c.slug == "support-inbox")
    assert inbox.status is ConnectorPlanStatus.NEEDS_ACCOUNT
    assert inbox.account_options == [mine]
    assert any("imports needing an account" in w for w in plan.warnings)
    # Taking the defaults shares nothing: a credential is shared on purpose.
    resolved, blocking = resolve_connector_choices(plan.connectors, {})
    assert blocking == []
    assert resolved["support-inbox"].share_account_id is None
    assert resolved["support-inbox"].auth_config_id == gmail.auth_config_id


async def test_a_connector_with_no_installation_blocks_unless_one_may_be_created(
    tmp_path,
):
    lookup = _Lookup(installations={"gmail": [_install("gmail")]})
    plan = await _plan(_bundle(tmp_path), lookup)

    crm = next(c for c in plan.connectors if c.slug == "crm")
    assert crm.status is ConnectorPlanStatus.NEEDS_INSTALLATION
    assert crm.can_create_installation is False
    assert "Ask an admin" in (crm.message or "")
    _, blocking = resolve_connector_choices(plan.connectors, {})
    assert [b.slug for b in blocking] == ["crm"]
    _, refused = resolve_connector_choices(
        plan.connectors, {"crm": ConnectorChoice(create_installation=True)}
    )
    assert [b.slug for b in refused] == ["crm"]


async def test_an_installer_may_choose_to_create_the_missing_installation(tmp_path):
    plan = await _plan(
        _bundle(tmp_path),
        _Lookup(
            installations={"gmail": [_install("gmail")]},
            may_install=True,
            installable={"hubspot"},
        ),
    )

    crm = next(c for c in plan.connectors if c.slug == "crm")
    assert crm.status is ConnectorPlanStatus.NEEDS_INSTALLATION
    assert crm.can_create_installation is True
    resolved, blocking = resolve_connector_choices(
        plan.connectors, {"crm": ConnectorChoice(create_installation=True)}
    )
    assert blocking == []
    assert resolved["crm"].create_installation is True


def _with_optional_meet(root: Path, *, runs_through: bool = False) -> Path:
    """The bundle, plus an optional connector only a grant names -- or, with
    ``runs_through``, one a schedule runs through as well."""
    _write(
        root / "connectors" / "meet" / "meet.json",
        {"connector": "googlemeet", "mode": "PER_MEMBER", "required": False},
    )
    _write(
        root / "functions" / "due" / "due.json",
        {
            "name": "due",
            "code": "def run(ctx):\n    return {}\n",
            "permissions": {
                "grants": [
                    {
                        "resource_type": "connector",
                        "resource_name": "meet",
                        "permission_ids": ["connector.use"],
                    }
                ]
            },
        },
    )
    if runs_through:
        _write(
            root / "schedules" / "on_meet" / "on_meet.json",
            {"name": "on_meet", "schedule_type": "WEBHOOK", "pod_connector": "meet"},
        )
    return root


def _everything_but_meet() -> _Lookup:
    return _Lookup(
        installations={"gmail": [_install("gmail")], "hubspot": [_install("hubspot")]}
    )


async def test_an_optional_connector_nobody_installed_is_left_out(tmp_path):
    plan = await _plan(_with_optional_meet(_bundle(tmp_path)), _everything_but_meet())

    meet = next(c for c in plan.connectors if c.slug == "meet")
    assert meet.status is ConnectorPlanStatus.SKIPPED
    assert "left out" in (meet.message or "")
    assert any("Connector 'meet'" in w and "left out" in w for w in plan.warnings)
    step = next(s for s in plan.steps if s.name == "meet")
    # Still run at apply: it is declared after all if an installation is chosen.
    assert step.status is StepStatus.PENDING
    resolved, blocking = resolve_connector_choices(plan.connectors, {})
    assert blocking == []
    assert resolved["meet"].skip is True


async def test_a_left_out_connector_comes_in_when_its_installation_is_created(
    tmp_path,
):
    lookup = _everything_but_meet()
    lookup._may_install, lookup._installable = True, {"googlemeet"}
    plan = await _plan(_with_optional_meet(_bundle(tmp_path)), lookup)

    meet = next(c for c in plan.connectors if c.slug == "meet")
    assert meet.status is ConnectorPlanStatus.SKIPPED
    assert meet.can_create_installation is True
    resolved, blocking = resolve_connector_choices(
        plan.connectors, {"meet": ConnectorChoice(create_installation=True)}
    )
    assert blocking == []
    assert resolved["meet"].create_installation is True
    assert resolved["meet"].skip is False


async def test_an_optional_connector_something_runs_through_still_blocks(tmp_path):
    """A schedule cannot be made without the connector it listens through, so
    being optional does not let it go."""
    plan = await _plan(
        _with_optional_meet(_bundle(tmp_path), runs_through=True),
        _everything_but_meet(),
    )

    meet = next(c for c in plan.connectors if c.slug == "meet")
    assert meet.status is ConnectorPlanStatus.NEEDS_INSTALLATION
    _, blocking = resolve_connector_choices(plan.connectors, {})
    assert [b.slug for b in blocking] == ["meet"]


async def test_an_importer_may_leave_out_an_optional_connector_but_not_a_required_one(
    tmp_path,
):
    hubspot = _install("hubspot")
    plan = await _plan(
        _with_optional_meet(_bundle(tmp_path)),
        _Lookup(
            installations={
                "gmail": [_install("gmail")],
                "hubspot": [hubspot],
                "googlemeet": [_install("googlemeet")],
            }
        ),
    )
    assert next(c for c in plan.connectors if c.slug == "meet").status is (
        ConnectorPlanStatus.READY
    )

    resolved, blocking = resolve_connector_choices(
        plan.connectors, {"meet": ConnectorChoice(skip=True)}
    )
    assert blocking == [] and resolved["meet"].skip is True

    _, required = resolve_connector_choices(
        plan.connectors, {"crm": ConnectorChoice(skip=True)}
    )
    assert [b.slug for b in required] == ["crm"]
    _, both = resolve_connector_choices(
        plan.connectors,
        {"meet": ConnectorChoice(skip=True, auth_config_id=hubspot.auth_config_id)},
    )
    assert [b.slug for b in both] == ["meet"]


async def test_a_slug_the_pod_already_declares_is_kept_or_conflicts(tmp_path):
    plan = await _plan(
        _bundle(tmp_path),
        _Lookup(
            declared={
                "support-inbox": DeclaredConnector(connector="gmail", mode="SHARED"),
                "crm": DeclaredConnector(connector="salesforce", mode="PER_MEMBER"),
            },
            installations={"gmail": [_install("gmail")], "hubspot": [_install("h")]},
        ),
    )

    by_slug = {c.slug: c for c in plan.connectors}
    assert by_slug["support-inbox"].status is ConnectorPlanStatus.EXISTS
    assert by_slug["crm"].status is ConnectorPlanStatus.CONFLICT
    steps = {s.name: s for s in plan.steps if s.kind is StepKind.CONNECTOR}
    # Still run on apply, which checks the pod's declaration again.
    assert steps["support-inbox"].status is StepStatus.PENDING
    assert steps["crm"].status is StepStatus.SKIPPED
    _, blocking = resolve_connector_choices(plan.connectors, {})
    assert [b.slug for b in blocking] == ["crm"]


async def test_a_slug_the_pod_declares_in_the_other_mode_is_a_conflict(tmp_path):
    """Same catalog connector, other mode: keeping the pod's would run the
    bundle's resources as one shared mailbox where each person's own was
    meant, or the reverse -- so it blocks, typed, instead of being kept."""
    plan = await _plan(
        _bundle(tmp_path),
        _Lookup(
            declared={
                "support-inbox": DeclaredConnector(
                    connector="gmail", mode="PER_MEMBER"
                ),
            },
            installations={"gmail": [_install("gmail")], "hubspot": [_install("h")]},
        ),
    )

    inbox = next(c for c in plan.connectors if c.slug == "support-inbox")
    assert inbox.status is ConnectorPlanStatus.CONFLICT
    assert "per member" in (inbox.message or "")
    _, blocking = resolve_connector_choices(plan.connectors, {})
    assert [b.slug for b in blocking] == ["support-inbox"]


async def test_a_bundle_of_a_newer_format_is_refused_up_front(tmp_path):
    from lemma_pod_bundle import FORMAT_VERSION

    root = _bundle(tmp_path)
    _write(root / "pod.json", {"name": "x", "format_version": FORMAT_VERSION + 1})

    with pytest.raises(BundleInvalidError, match="Update the Lemma CLI"):
        await _plan(root, _Lookup())


@pytest.mark.parametrize(
    "choice",
    [
        ConnectorChoice(auth_config_id=uuid4()),
        ConnectorChoice(share_account_id=uuid4()),
    ],
)
async def test_a_choice_outside_what_the_plan_offered_is_refused(tmp_path, choice):
    plan = await _plan(
        _bundle(tmp_path),
        _Lookup(
            installations={"gmail": [_install("gmail")], "hubspot": [_install("h")]}
        ),
    )

    _, blocking = resolve_connector_choices(plan.connectors, {"support-inbox": choice})
    assert [b.slug for b in blocking] == ["support-inbox"]


async def test_a_choice_for_an_undeclared_slug_is_refused(tmp_path):
    plan = await _plan(
        _bundle(tmp_path),
        _Lookup(
            installations={"gmail": [_install("gmail")], "hubspot": [_install("h")]}
        ),
    )
    _, blocking = resolve_connector_choices(
        plan.connectors, {"typo": ConnectorChoice()}
    )
    assert [b.slug for b in blocking] == ["typo"]


async def test_a_resource_naming_an_undeclared_slug_is_warned_about(tmp_path):
    root = tmp_path / "bundle"
    _write(root / "pod.json", {"name": "x", "format_version": 3})
    _write(
        root / "surfaces" / "slack" / "slack.json",
        {"platform": "SLACK", "pod_connector": "slack-bot"},
    )

    plan = await _plan(root, _Lookup())

    assert plan.connectors == []
    assert any("slack-bot" in w and "neither" in w for w in plan.warnings)


async def test_a_malformed_connector_fails_planning(tmp_path):
    root = tmp_path / "bundle"
    _write(root / "pod.json", {"name": "x", "format_version": 3})
    _write(
        root / "connectors" / "gmail" / "gmail.json",
        {"connector": "gmail", "mode": "SHARED", "auth_config_id": str(uuid4())},
    )

    with pytest.raises(BundleInvalidError, match="auth_config_id"):
        await _plan(root, _Lookup())


@pytest.mark.parametrize(
    ("declared", "refused"),
    [
        (DeclaredConnector(connector="hubspot", mode="PER_MEMBER"), False),
        (DeclaredConnector(connector="hubspot", mode="SHARED"), True),
        (DeclaredConnector(connector="salesforce", mode="PER_MEMBER"), True),
    ],
)
async def test_apply_is_as_strict_as_the_plan_about_a_slug_the_pod_has(
    tmp_path, monkeypatch, declared, refused
):
    """Declared since the plan, or replayed: the step keeps the pod's own only
    when the plan would have, and refuses it, typed, for the plan's reason."""
    from app.modules.pod_bundle.domain.errors import PodBundleDomainError
    from app.modules.pod_bundle.domain.state import PlanStep, StepAction
    from app.modules.pod_bundle.infrastructure.connector_apply import apply_connector

    async def _declared(uow, *, pod_id):
        del uow, pod_id
        return {"crm": declared}

    monkeypatch.setattr(
        "app.modules.pod_bundle.infrastructure.connector_planning.declared_in_pod",
        _declared,
    )
    step = PlanStep(
        index=0, kind=StepKind.CONNECTOR, name="crm", action=StepAction.CREATE
    )
    run = apply_connector(
        step,
        uow=object(),
        ctx=object(),
        pod_id=uuid4(),
        user_id=uuid4(),
        bundle_root=_bundle(tmp_path),
        choices={},
        warnings=[],
    )
    if not refused:
        assert await run is None
        return
    with pytest.raises(PodBundleDomainError) as raised:
        await run
    assert raised.value.code == "POD_BUNDLE_CONNECTOR_CONFLICT"


def _github_bundle(tmp_path: Path, mode: str) -> Path:
    root = tmp_path / f"github-{mode.lower()}"
    _write(root / "pod.json", {"name": "review", "format_version": 3})
    declared: dict[str, object] = {"connector": "github", "mode": mode}
    if mode == "APP":
        declared["visibility"] = "POD"
    _write(root / "connectors" / "github" / "github.json", declared)
    return root


@pytest.mark.parametrize(
    ("bundle_mode", "pod_mode"),
    [
        ("APP", "SHARED"),
        ("APP", "PER_MEMBER"),
        ("SHARED", "APP"),
        ("PER_MEMBER", "APP"),
    ],
)
async def test_the_github_app_stands_beside_an_accounts_github(
    tmp_path, bundle_mode, pod_mode
):
    """A plugin on the organization's GitHub App and one on an account both run
    on whichever `github` the Lemma has: the App acts where GitHub lets it and
    an account where only a person may. So neither blocks the other's install,
    and the Lemma's own declaration is kept, said as such."""
    plan = await _plan(
        _github_bundle(tmp_path, bundle_mode),
        _Lookup(
            declared={"github": DeclaredConnector(connector="github", mode=pod_mode)},
            installations={"github": [_install("github")]},
        ),
    )

    [github] = plan.connectors
    assert github.status is ConnectorPlanStatus.EXISTS, github.message
    assert "this plugin runs on it too" in (github.message or "")
    _, blocking = resolve_connector_choices(plan.connectors, {})
    assert blocking == []


async def test_an_accounts_github_still_conflicts_with_the_other_account_mode(
    tmp_path,
):
    """Only the App is let stand beside an account: one shared account where
    each person's own was meant is still the conflict it was."""
    plan = await _plan(
        _github_bundle(tmp_path, "SHARED"),
        _Lookup(
            declared={
                "github": DeclaredConnector(connector="github", mode="PER_MEMBER")
            },
            installations={"github": [_install("github")]},
        ),
    )

    [github] = plan.connectors
    assert github.status is ConnectorPlanStatus.CONFLICT


@pytest.mark.parametrize("pod_mode", ["SHARED", "PER_MEMBER"])
async def test_apply_keeps_an_accounts_github_for_an_app_plugin(
    tmp_path, monkeypatch, pod_mode
):
    from app.modules.pod_bundle.domain.state import PlanStep, StepAction
    from app.modules.pod_bundle.infrastructure.connector_apply import apply_connector

    async def _declared(uow, *, pod_id):
        del uow, pod_id
        return {"github": DeclaredConnector(connector="github", mode=pod_mode)}

    monkeypatch.setattr(
        "app.modules.pod_bundle.infrastructure.connector_planning.declared_in_pod",
        _declared,
    )
    step = PlanStep(
        index=0, kind=StepKind.CONNECTOR, name="github", action=StepAction.CREATE
    )

    assert (
        await apply_connector(
            step,
            uow=object(),
            ctx=object(),
            pod_id=uuid4(),
            user_id=uuid4(),
            bundle_root=_github_bundle(tmp_path, "APP"),
            choices={},
            warnings=[],
        )
        is None
    )
