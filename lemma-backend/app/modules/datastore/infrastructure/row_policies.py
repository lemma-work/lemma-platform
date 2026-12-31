"""A table's row rules as Postgres policies: the database's half of ``row_rules``.

Every branch is its own permissive policy, so Postgres ORs them -- the union a
person with several roles is owed -- and each can use its own index. Policies
read the session the way ``rls_context.apply_row_principal`` names it:

- ``app.current_user_id``: who is reading;
- ``app.role_keys``: their role names, a JSON array;
- ``app.read_mode``: ``own``, ``visible`` or ``platform``.

Each setting is read inside ``(select ...)``, so it is evaluated once per
statement rather than once per row.

"A role's rule holds" compiles the way ``RowRuleSet.rule_for`` decides it: a
person whose roles are named gets the union of those; anyone else gets
``everyone``; the table's owner gets everything when ``owner_sees_all``. The
parity test (``tests/e2e/test_row_rules_parity_e2e.py``) holds the two to the
same answers.
"""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from app.modules.datastore.domain.row_rules import RoleRule, RowRuleSet, RowScope

#: Every policy this module writes starts with it, so a change drops exactly
#: these and nothing a person or another feature made.
PREFIX = "rr_"
#: The policy per-user tables had before rules; replaced when rules are set.
LEGACY_SUFFIX = "_user_isolation"

_ME = "(select nullif(current_setting('app.current_user_id', true), '')::uuid)"
_MODE = "(select coalesce(current_setting('app.read_mode', true), ''))"
#: Only a member's session reaches member rows: a contact or an outsider, who
#: holds no role, would otherwise fall to ``everyone``.
_MEMBER = "(select current_setting('app.rls_audience', true)) = 'member'"
_ROLES = (
    "(select coalesce(nullif(current_setting('app.role_keys', true), ''), '[]')::jsonb)"
)


def _literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _array(keys: list[str]) -> str:
    return "array[" + ", ".join(_literal(key) for key in keys) + "]::text[]"


class _Compiler:
    def __init__(self, rules: RowRuleSet, owner_user_id: UUID | None) -> None:
        self.rules = rules
        self.owner = owner_user_id if rules.owner_sees_all else None
        self.named = sorted(rules.roles)

    def holds(self, test: Callable[[RoleRule], bool]) -> str | None:
        """SQL true for a viewer whose rule passes ``test``; ``None``: nobody's."""
        keys = sorted(key for key, rule in self.rules.roles.items() if test(rule))
        parts: list[str] = []
        if keys:
            parts.append(f"{_ROLES} ?| {_array(keys)}")
        if test(self.rules.everyone):
            parts.append(
                "true" if not self.named else f"not ({_ROLES} ?| {_array(self.named)})"
            )
        if self.owner is not None:
            parts.append(f"{_ME} = {_literal(str(self.owner))}::uuid")
        if not parts:
            return None
        if "true" in parts:
            return "true"
        return "(" + " or ".join(parts) + ")"

    def own_rows(self) -> str:
        names = ["user_id", *self.rules.people_columns]
        return "(" + " or ".join(f"{quote_ident(n)} = {_ME}" for n in names) + ")"


def _both(*parts: str | None) -> str | None:
    if any(part is None for part in parts):
        return None
    kept = [part for part in parts if part != "true"]
    return " and ".join(kept) if kept else "true"


def policy_statements(
    schema: str, table: str, rules: RowRuleSet, *, owner_user_id: UUID | None
) -> list[str]:
    """``CREATE POLICY`` statements for ``rules``, policies dropped separately."""
    c = _Compiler(rules, owner_user_id)
    relation = f"{quote_ident(schema)}.{quote_ident(table)}"
    visible = f"{_MODE} = 'visible'"
    own = c.own_rows()
    sees = c.holds(lambda r: r.see is not RowScope.NONE)
    sees_all = c.holds(lambda r: r.see is RowScope.ALL)
    unassigned = c.holds(lambda r: r.unassigned)
    changes = c.holds(lambda r: r.change is not RowScope.NONE)
    changes_all = c.holds(lambda r: r.change is RowScope.ALL)
    reassigns = c.holds(lambda r: r.reassign and r.change is not RowScope.NONE)

    branches: list[tuple[str, str, str | None, str | None]] = [
        # name, command, USING, WITH CHECK
        ("platform", "ALL", f"{_MODE} = 'platform'", f"{_MODE} = 'platform'"),
        ("sel_own", "SELECT", _both(own, sees), None),
        ("sel_all", "SELECT", _both(visible, sees_all), None),
        (
            "sel_unassigned",
            "SELECT",
            _both("user_id is null", visible, unassigned),
            None,
        ),
        ("ins_own", "INSERT", None, _both(f"user_id = {_ME}", changes)),
        ("ins_all", "INSERT", None, _both(visible, changes_all)),
        ("upd_own", "UPDATE", _both(own, changes), _both(own, changes)),
        ("upd_all", "UPDATE", _both(visible, changes_all), _both(visible, changes_all)),
        # Handing a row on: the row before is theirs to change; after, anyone's.
        ("upd_reassign", "UPDATE", _both(own, reassigns), reassigns),
        (
            "upd_claim",
            "UPDATE",
            _both("user_id is null", visible, unassigned),
            # Left unowned (an edit) or made theirs (a claim); never someone else's.
            _both(f"(user_id is null or user_id = {_ME})", unassigned),
        ),
        ("del_own", "DELETE", _both(own, changes), None),
        ("del_all", "DELETE", _both(visible, changes_all), None),
    ]
    statements: list[str] = []
    for name, command, using, check in branches:
        needs_using = command in {"ALL", "SELECT", "UPDATE", "DELETE"}
        needs_check = command in {"ALL", "INSERT", "UPDATE"}
        if (needs_using and using is None) or (needs_check and check is None):
            continue  # nobody holds this branch
        if name != "platform":
            using = _both(_MEMBER, using) if using is not None else None
            check = _both(_MEMBER, check) if check is not None else None
        sql = f"CREATE POLICY {quote_ident(PREFIX + name)} ON {relation} FOR {command}"
        if needs_using:
            sql += f" USING ({using})"
        if needs_check:
            sql += f" WITH CHECK ({check})"
        statements.append(sql)
    return statements


__all__ = ["LEGACY_SUFFIX", "PREFIX", "policy_statements", "quote_ident"]
