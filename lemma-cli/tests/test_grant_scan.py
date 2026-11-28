"""The static read of a function's code for the tables it touches."""

from __future__ import annotations

import pytest

from lemma_cli.cli_core.grant_scan import (
    TableUse,
    missing_table_grants,
    scan_function_code,
    sql_tables,
)


def _uses(code: str) -> set[tuple[str, str]]:
    return {(use.table, use.access) for use in scan_function_code(code).uses}


def test_literal_table_names_are_found_with_their_access() -> None:
    code = (
        "pod.table('a').list()\n"
        "pod.table('b').create({})\n"
        "pod.records.get('c', '1')\n"
        "pod.records.bulk_update(table='d', records=[])\n"
        "pod.tables.get('e')\n"
    )
    assert _uses(code) == {
        ("a", "read"),
        ("b", "write"),
        ("c", "read"),
        ("d", "write"),
        ("e", "read"),
    }


def test_a_computed_name_is_unverifiable_not_guessed() -> None:
    scan = scan_function_code(
        "name = 'x'\npod.table(name).list()\npod.query(f'SELECT * FROM {t}')\n"
    )
    assert scan.uses == []
    assert len(scan.dynamic) == 2
    assert scan.dynamic[0].startswith("line 2:")


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        (
            "SELECT * FROM tickets t JOIN owners o ON t.o = o.id",
            [("tickets", "read"), ("owners", "read")],
        ),
        ('select * from "Mixed Case"', [("Mixed Case", "read")]),
        ("INSERT INTO audit (n) VALUES (1)", [("audit", "write")]),
        ("UPDATE tickets SET x = 1", [("tickets", "write")]),
        (
            "WITH recent AS (SELECT * FROM tickets) SELECT * FROM recent",
            [("tickets", "read")],
        ),
        ("SELECT * FROM (SELECT 1) sub", []),
    ],
)
def test_sql_tables(sql: str, expected: list[tuple[str, str]]) -> None:
    assert sql_tables(sql) == expected


def test_code_that_does_not_parse_says_so() -> None:
    assert scan_function_code("def (:\n").error is not None


def test_a_read_grant_does_not_cover_a_write() -> None:
    grants = [
        {
            "resource_type": "datastore_table",
            "resource_name": "t",
            "permission_ids": ["datastore.table.read", "datastore.record.read"],
        }
    ]
    uses = [
        TableUse("t", "read", 1),
        TableUse("t", "write", 4),
        TableUse("t", "write", 2),
    ]

    missing = missing_table_grants("fn", uses, grants)

    assert [(m.table, m.access, m.lines) for m in missing] == [("t", "write", (2, 4))]
    assert missing[0].command == "lemma functions permissions add fn t:read,write"
