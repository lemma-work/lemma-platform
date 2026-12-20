"""Row rules: the stored form, the union a person is owed, and the defaults."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.modules.datastore.domain.errors import DatastoreValidationError
from app.modules.datastore.domain.row_rules import (
    EVERYTHING,
    ReadMode,
    RoleRule,
    RowRuleSet,
    RowScope,
    Viewer,
)
from app.modules.datastore.infrastructure.row_policies import policy_statements

ME = uuid4()
SOMEONE = uuid4()


def _viewer(*roles: str, owns: bool = False) -> Viewer:
    return Viewer(user_id=ME, role_keys=frozenset(roles), owns_table=owns)


def test_the_defaults_keep_what_each_table_kind_did():
    shared = RowRuleSet.default(enable_rls=False)
    per_user = RowRuleSet.default(enable_rls=True)
    assert shared.sees_all(_viewer())
    assert not shared.is_narrow()
    assert per_user.sees_all(_viewer("POD_ADMIN"))
    assert not per_user.sees_all(_viewer("POD_EDITOR"))
    # An editor holding table.delete used to read every row in admin mode (F1).
    assert not per_user.sees(_viewer("POD_EDITOR"), owner_id=SOMEONE)
    assert per_user.sees(_viewer("POD_EDITOR"), owner_id=ME)


def test_a_person_with_several_roles_gets_the_union():
    rules = RowRuleSet.from_json(
        {
            "roles": {
                "REP": {"see": "OWN", "change": "OWN", "unassigned": True},
                "LEAD": {"see": "ALL", "change": "NONE"},
            },
            "everyone": {"see": "NONE", "change": "NONE"},
        }
    )
    both = rules.rule_for(_viewer("REP", "LEAD"))
    assert both.see is RowScope.ALL
    assert both.change is RowScope.OWN
    assert both.unassigned
    assert rules.rule_for(_viewer("SOMETHING_ELSE")).see is RowScope.NONE


def test_the_table_owner_keeps_every_row_unless_turned_off():
    raw = {"everyone": {"see": "OWN", "change": "OWN"}}
    assert RowRuleSet.from_json(raw).rule_for(_viewer(owns=True)) == EVERYTHING
    off = RowRuleSet.from_json({**raw, "owner_sees_all": False})
    assert off.rule_for(_viewer(owns=True)).see is RowScope.OWN


def test_own_mode_is_a_ceiling_on_what_the_rules_allow():
    rules = RowRuleSet.from_json({"everyone": {"see": "ALL", "change": "ALL"}})
    assert rules.sees(_viewer(), owner_id=SOMEONE, mode=ReadMode.VISIBLE)
    assert not rules.sees(_viewer(), owner_id=SOMEONE, mode=ReadMode.OWN)
    assert rules.sees(_viewer(), owner_id=SOMEONE, people=[ME], mode=ReadMode.OWN)
    assert rules.sees(_viewer(), owner_id=SOMEONE, mode=ReadMode.PLATFORM)


def test_unassigned_rows_are_only_for_roles_that_take_them():
    rules = RowRuleSet.from_json(
        {
            "roles": {"TRIAGE": {"see": "OWN", "change": "OWN", "unassigned": True}},
            "everyone": {"see": "OWN", "change": "OWN"},
        }
    )
    assert rules.sees(_viewer("TRIAGE"), owner_id=None)
    assert not rules.sees(_viewer(), owner_id=None)


def test_nobody_reads_member_rows_without_a_user():
    rules = RowRuleSet.default(enable_rls=False)
    assert not rules.sees(
        Viewer(user_id=None, role_keys=frozenset(), owns_table=False), owner_id=None
    )


@pytest.mark.parametrize(
    "raw",
    [
        {"everyone": {"see": "OWN", "change": "ALL"}},  # changes what it can't see
        {"everyone": {"see": "MOST", "change": "NONE"}},
        {"roles": {"": {"see": "ALL", "change": "ALL"}}},
        {"rows": {}},
    ],
)
def test_a_malformed_rule_is_refused(raw):
    with pytest.raises(DatastoreValidationError):
        RowRuleSet.from_json(raw)


def test_the_stored_form_round_trips():
    rules = RowRuleSet.from_json(
        {
            "roles": {"LEAD": {"see": "ALL", "change": "ALL", "reassign": True}},
            "everyone": {"see": "OWN", "change": "OWN"},
            "people_columns": ["assignee"],
        }
    )
    assert RowRuleSet.from_json(rules.as_json()) == rules


def test_a_branch_nobody_holds_writes_no_policy():
    rules = RowRuleSet.from_json({"everyone": {"see": "OWN", "change": "NONE"}})
    names = {
        statement.split('"')[1]
        for statement in policy_statements("s", "t", rules, owner_user_id=None)
    }
    assert names == {"rr_platform", "rr_sel_own"}


def test_role_names_reach_sql_as_literals_only():
    rules = RowRuleSet(
        roles={
            "x'); DROP TABLE t; --": RoleRule(see=RowScope.ALL, change=RowScope.NONE)
        },
        everyone=RoleRule(see=RowScope.NONE, change=RowScope.NONE),
    )
    sql = " ".join(policy_statements("s", "t", rules, owner_user_id=None))
    assert "'x''); DROP TABLE t; --'" in sql
