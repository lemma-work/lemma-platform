"""Which tables a function's code reads or writes, as far as the code says.

A function holds no access of its own: every table it touches needs a
``datastore_table`` grant, and a missing one is a 403 at run time
(``MISSING_WORKLOAD_RESOURCE_GRANT``) -- easy to swallow in a helper and never
see. This reads the code instead of running it, so ``pods doctor`` and an
import plan can name the grant before anything fails.

Static on purpose, and conservative about it: a table named by a string
literal is a finding; a table named by anything else (a variable, an f-string,
a parameter) is reported as unverifiable rather than guessed at. SQL is read
with a regex for the identifiers after ``FROM``/``JOIN``/``INTO``/``UPDATE``,
not a parser -- the CLI does not carry one -- so a name it cannot pick out is
missed, never invented.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

#: Record methods that change rows; anything else on ``records`` or a table
#: handle reads.
_WRITE_METHODS = frozenset(
    {"create", "update", "delete", "bulk_create", "bulk_update", "bulk_delete"}
)
#: The record-level permission each access needs, and the shorthand
#: ``lemma functions permissions add`` takes for it.
_NEEDED_PERMISSION = {
    "read": "datastore.record.read",
    "write": "datastore.record.write",
}

_SQL_TABLE = re.compile(
    r"\b(FROM|JOIN|INTO|UPDATE)\s+(\"[^\"]+\"|[A-Za-z_][A-Za-z0-9_]*\b)"
    r"(?!\s*\.)(\s*\()?",
    re.IGNORECASE,
)
_SQL_CTE = re.compile(
    r"(?:\bWITH(?:\s+RECURSIVE)?|,)\s+([A-Za-z_][A-Za-z0-9_]*)\s+AS\s*\(",
    re.IGNORECASE,
)
_SQL_WRITE = re.compile(r"^\s*(?:INSERT|UPDATE|DELETE|MERGE)\b", re.IGNORECASE)


@dataclass(frozen=True)
class TableUse:
    """One table the code names literally, and how it uses it."""

    table: str
    access: str  # "read" or "write"
    line: int


@dataclass
class CodeScan:
    uses: list[TableUse] = field(default_factory=list)
    #: ``line N: <call>`` for every table access whose name is not a literal.
    dynamic: list[str] = field(default_factory=list)
    #: Set when the code does not parse; nothing else is then known.
    error: str | None = None


def sql_tables(sql: str) -> list[tuple[str, str]]:
    """``(table, access)`` for each table a SQL string names after
    FROM/JOIN/INTO/UPDATE, CTE names left out."""
    ctes = {name.lower() for name in _SQL_CTE.findall(sql)}
    access = "write" if _SQL_WRITE.match(sql) else "read"
    found: list[tuple[str, str]] = []
    for keyword, raw, paren in _SQL_TABLE.findall(sql):
        # `FROM generate_series(...)` is a function, not a table; `INTO t (a, b)`
        # is a table with its column list.
        if paren and keyword.upper() in {"FROM", "JOIN"}:
            continue
        name = raw.strip('"')
        if name.lower() in ctes or name.lower() in {"select", "lateral"}:
            continue
        found.append((name, access))
    return found


def _literal(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _first_argument(call: ast.Call, *keywords: str) -> ast.AST | None:
    if call.args:
        return call.args[0]
    for keyword in call.keywords:
        if keyword.arg in keywords:
            return keyword.value
    return None


def _shown(call: ast.Call, limit: int = 80) -> str:
    """The call as written, cut short: enough to find it in the file."""
    text = ast.unparse(call)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _attribute_chain(node: ast.AST) -> list[str]:
    """``a.b.c`` -> ``["a", "b", "c"]``; calls in between are kept as ``()``."""
    chain: list[str] = []
    while True:
        if isinstance(node, ast.Attribute):
            chain.append(node.attr)
            node = node.value
        elif isinstance(node, ast.Call):
            chain.append("()")
            node = node.func
        elif isinstance(node, ast.Name):
            chain.append(node.id)
            break
        else:
            break
    return list(reversed(chain))


def scan_function_code(code: str) -> CodeScan:
    """Every table ``code`` reads or writes through the SDK, by name."""
    scan = CodeScan()
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        scan.error = f"does not parse: {exc.msg} (line {exc.lineno})"
        return scan

    # (line, call) for each access by a computed name; ast.walk is breadth
    # first, so these are put back in line order at the end.
    dynamic: list[tuple[int, str]] = []
    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

    def method_called_on(call: ast.Call) -> str | None:
        """For ``x.table("t").create(...)``: ``create``, given the inner call."""
        attribute = parents.get(call)
        if isinstance(attribute, ast.Attribute) and isinstance(
            parents.get(attribute), ast.Call
        ):
            return attribute.attr
        return None

    def note(call: ast.Call, name_node: ast.AST | None, access: str) -> None:
        name = _literal(name_node)
        if name is not None:
            scan.uses.append(TableUse(name, access, call.lineno))
        else:
            dynamic.append((call.lineno, _shown(call)))

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        method = node.func.attr
        receiver = _attribute_chain(node.func.value)
        owner = receiver[-1] if receiver else ""
        if method == "table":
            used_as = method_called_on(node)
            note(
                node,
                _first_argument(node, "name"),
                "write" if used_as in _WRITE_METHODS else "read",
            )
        elif owner == "records":
            note(
                node,
                _first_argument(node, "table", "table_name"),
                "write" if method in _WRITE_METHODS else "read",
            )
        elif owner == "tables" and method == "get":
            note(node, _first_argument(node, "name"), "read")
        elif method == "query" or (owner == "queries" and method == "run"):
            sql_node = _first_argument(node, "sql", "query")
            sql = _literal(sql_node)
            if sql is None:
                dynamic.append(
                    (
                        node.lineno,
                        f"{ast.unparse(node.func)}(...) with SQL that is not a literal",
                    )
                )
                continue
            for table, access in sql_tables(sql):
                scan.uses.append(TableUse(table, access, node.lineno))
    scan.dynamic = [f"line {line}: {call}" for line, call in sorted(dynamic)]
    scan.uses.sort(key=lambda use: use.line)
    return scan


def granted_table_permissions(
    grants: Iterable[Mapping[str, object]],
) -> dict[str, set[str]]:
    """Table name -> permission ids, from a function's grants."""
    held: dict[str, set[str]] = {}
    for grant in grants:
        if grant.get("resource_type") != "datastore_table":
            continue
        ids = grant.get("permission_ids")
        permissions = held.setdefault(str(grant.get("resource_name") or ""), set())
        if isinstance(ids, list):
            permissions.update(item for item in ids if isinstance(item, str))
    return held


@dataclass(frozen=True)
class MissingGrant:
    table: str
    access: str
    lines: tuple[int, ...]
    command: str


def missing_table_grants(
    function: str,
    uses: Sequence[TableUse],
    grants: Iterable[Mapping[str, object]],
    *,
    command: str = "lemma functions permissions add",
) -> list[MissingGrant]:
    """The table grants ``uses`` need that ``grants`` do not give, each with
    the command that adds it: ``permissions add`` for a live function, or
    ``lemma functions grant`` for one in a bundle."""
    held = granted_table_permissions(grants)
    needed: dict[tuple[str, str], list[int]] = {}
    for use in uses:
        needed.setdefault((use.table, use.access), []).append(use.line)
    missing: list[MissingGrant] = []
    for (table, access), lines in sorted(needed.items()):
        if _NEEDED_PERMISSION[access] in held.get(table, set()):
            continue
        # Writing a row means reading the table too; ask for both at once.
        shorthand = "read,write" if access == "write" else "read"
        missing.append(
            MissingGrant(
                table=table,
                access=access,
                lines=tuple(sorted(set(lines))),
                command=f"{command} {function} {table}:{shorthand}",
            )
        )
    return missing


__all__ = [
    "CodeScan",
    "MissingGrant",
    "TableUse",
    "granted_table_permissions",
    "missing_table_grants",
    "scan_function_code",
    "sql_tables",
]
