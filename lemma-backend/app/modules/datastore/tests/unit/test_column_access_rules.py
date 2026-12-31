"""Column rules: the union a person is owed, the projection, the SQL guard."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.modules.datastore.domain.errors import (
    DatastoreAccessDeniedError,
    DatastoreQueryError,
    DatastoreValidationError,
)
from app.modules.datastore.domain.row_rules import RowRuleSet, Viewer
from app.modules.datastore.services.column_rules import (
    ColumnView,
    column_view_for,
    validate_column_rules,
)
from app.modules.datastore.services.query_columns import guard_query_columns
from app.modules.schedule.services.trigger_delivery import (
    TriggerChange,
    without_columns,
)

pytestmark = pytest.mark.unit

ME = uuid4()

RULES = RowRuleSet.from_json(
    {
        "roles": {
            "FINANCE": {"see": "ALL", "change": "ALL"},
            "REP": {
                "see": "OWN",
                "change": "OWN",
                "hidden_columns": ["margin"],
                "read_only_columns": ["stage"],
            },
            "AUDITOR": {"see": "NONE", "change": "NONE"},
        },
        "everyone": {"see": "OWN", "change": "OWN", "hidden_columns": ["margin"]},
    }
)


def _view(*roles: str, owns: bool = False, user=ME) -> ColumnView:
    viewer = Viewer(user_id=user, role_keys=frozenset(roles), owns_table=owns)
    return column_view_for(RULES, viewer, table_name="deals")


def test_the_stored_form_round_trips():
    again = RowRuleSet.from_json(RULES.as_json())
    assert again == RULES
    assert RULES.roles["REP"].read_only_columns == frozenset({"stage"})


def test_a_column_is_read_if_any_role_reads_it():
    assert _view("REP").hidden == {"margin"}
    assert _view("REP").read_only == {"stage"}
    assert _view("REP", "FINANCE").is_open
    # A role that sees no rows lends no columns.
    assert _view("REP", "AUDITOR").hidden == {"margin"}
    # The table's owner reads everything.
    assert _view("REP", owns=True).is_open
    # Somebody outside the pod gets ``everyone``'s.
    assert _view("FINANCE", user=None).hidden == {"margin"}


def test_projection_and_refusals():
    view = _view("REP")
    assert view.project({"name": "a", "margin": 3}) == {"name": "a"}
    with pytest.raises(DatastoreValidationError, match="no column 'margin'"):
        view.refuse_write({"margin": 1})
    with pytest.raises(DatastoreAccessDeniedError, match="cannot change 'stage'"):
        view.refuse_write({"stage": "won"})
    view.refuse_write({"name": "b"})
    with pytest.raises(DatastoreValidationError):
        view.refuse_reference(["margin"])


def test_rules_must_name_real_columns_a_rule_may_keep():
    cols = ["id", "user_id", "created_at", "updated_at", "name", "margin", "stage"]
    validate_column_rules(RULES, columns=cols, primary_key="id")
    with pytest.raises(DatastoreValidationError, match="lacks"):
        validate_column_rules(RULES, columns=["id", "name"], primary_key="id")
    keep_id = RowRuleSet.from_json({"everyone": {"read_only_columns": ["user_id"]}})
    with pytest.raises(DatastoreValidationError, match="cannot be hidden"):
        validate_column_rules(keep_id, columns=cols, primary_key="id")
    hide_person = RowRuleSet.from_json(
        {"everyone": {"hidden_columns": ["owner"]}, "people_columns": ["owner"]}
    )
    with pytest.raises(DatastoreValidationError, match="people column"):
        validate_column_rules(hide_person, columns=[*cols, "owner"], primary_key="id")


TABLES = {
    "deals": SimpleNamespace(
        columns=[SimpleNamespace(name=n) for n in ("id", "name", "margin", "user_id")]
    ),
    "notes": SimpleNamespace(
        columns=[SimpleNamespace(name=n) for n in ("id", "deal_id", "body")]
    ),
}
HIDDEN = {"deals": frozenset({"margin"})}


def _guard(sql: str) -> str:
    return guard_query_columns(sql, TABLES, HIDDEN)  # type: ignore[arg-type]


def test_a_query_without_hidden_columns_runs_as_written():
    sql = "select count(*) from deals"
    assert guard_query_columns(sql, TABLES, {}) == sql  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        (
            "select * from deals",
            'SELECT "deals"."id", "deals"."name", "deals"."user_id"',
        ),
        ("select d.* from deals d", 'SELECT "d"."id", "d"."name", "d"."user_id"'),
        (
            "select * from deals d join notes n on n.deal_id = d.id",
            'SELECT "d"."id", "d"."name", "d"."user_id", n.*',
        ),
        ("select count(*) from deals", "SELECT COUNT(*) FROM deals"),
    ],
)
def test_stars_expand_to_the_visible_columns(sql: str, expected: str):
    assert _guard(sql).startswith(expected)


@pytest.mark.parametrize(
    "sql",
    [
        "select margin from deals",
        "select name from deals where margin > 3",
        "select name from deals order by margin",
        "select to_jsonb(d) from deals d",
        "select d::text from deals d",
        "select row_to_json(deals) from deals",
        "with c as (select margin from deals) select * from c",
        "select (select max(margin) from deals) from notes",
    ],
)
def test_hidden_columns_and_whole_rows_are_refused(sql: str):
    with pytest.raises(DatastoreQueryError, match="Columns you can read: deals"):
        _guard(sql)


def test_a_trigger_is_handed_only_the_columns_its_owner_reads():
    change = TriggerChange(
        position=1,  # type: ignore[arg-type]
        operation="update",  # type: ignore[arg-type]
        record_id="r",
        row={"name": "a", "margin": 3},
        changed=["name", "margin"],
        previous={"name": "b", "margin": 2},
    )
    only_margin = TriggerChange(
        position=2,  # type: ignore[arg-type]
        operation="update",  # type: ignore[arg-type]
        record_id="r",
        row={"name": "a", "margin": 4},
        changed=["margin"],
    )
    [kept] = without_columns([change, only_margin], frozenset({"margin"}))
    assert kept.row == {"name": "a"}
    assert kept.changed == ["name"]
    assert kept.previous == {"name": "b"}
