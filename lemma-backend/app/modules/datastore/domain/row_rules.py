"""Which rows of a table each role sees and changes: one rule set, read twice.

A table's ``access`` names, per role, a scope to **see** and a scope to
**change** (add, edit, delete) its rows:

- ``NONE``: no rows.
- ``OWN``: rows whose ``user_id`` is them, or that name them in a *people
  column* (a USER column listed in ``people_columns``).
- ``ALL``: every row.

two abilities:

- ``unassigned``: also sees and edits rows nobody owns (``user_id IS
  NULL``), and may claim one -- make it their own.
- ``reassign``: may hand a row they may change to another member.

and which columns stay out of their reach:

- ``hidden_columns``: never read, filtered, sorted on or written.
- ``read_only_columns``: read, never written.

A person holding several roles gets the union: every row any of their roles
sees, every column any of them sees (a role that sees no rows lends no
columns). A column is present or absent for a person -- never blanked per row. Roles not named fall back to
``everyone``. A table's owner keeps ``ALL`` unless ``owner_sees_all`` is off.

The vocabulary is closed -- no expressions -- so a rule reads as a sentence
("Reps see and edit their own deals; Leads see all deals and can reassign
them") and compiles to two engines that must agree: Postgres policies
(``infrastructure/row_policies.py``) for every read and write the database
serves, and ``RowRuleSet.sees`` here for the platform readers that read every
row and decide per person (the live feed, table triggers).

**Read mode.** Rules are a ceiling. A call reads in ``OWN`` mode unless it
asks for ``VISIBLE``: only the caller's own and people-column rows, whatever
their role, so an app built on "my rows" stays that way when an admin opens
it. ``VISIBLE`` returns everything the caller's rules allow.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from app.modules.datastore.domain.errors import DatastoreValidationError

#: The role whose holders see every row of a per-user table by default.
ADMIN_ROLE = "POD_ADMIN"

#: How a role is named in a rule: a system role's name or a custom role's.
RoleKey = str


class RowScope(StrEnum):
    NONE = "NONE"
    OWN = "OWN"
    ALL = "ALL"

    def __or__(self, other: object) -> "RowScope":  # type: ignore[override]
        if not isinstance(other, RowScope):
            return NotImplemented
        order = (RowScope.NONE, RowScope.OWN, RowScope.ALL)
        return order[max(order.index(self), order.index(other))]


class ReadMode(StrEnum):
    #: Own and people-column rows only, whatever the rules allow.
    OWN = "own"
    #: Everything the caller's rules allow.
    VISIBLE = "visible"
    #: A platform reader that decides per row itself. Never a person's call.
    PLATFORM = "platform"


class RowAccess(StrEnum):
    """What a record or query call asked to see, as the API spells it."""

    #: Own and people-column rows (``mode=USER``, the default).
    OWN = "OWN"
    #: Everything the caller's rules allow; never refused.
    VISIBLE = "VISIBLE"
    #: Deprecated: VISIBLE, refused on a table without rules to anyone whose
    #: rules stop short of every row, as it always was.
    ADMIN = "ADMIN"
    #: How an agent reads for a person: everything the rules allow on a table
    #: that has rules, and own rows on one that has none. Not offered by the
    #: API: an admin's assistant asked for "my tasks" must not answer with
    #: everybody's because nobody ever said who sees what.
    RULES = "RULES"


@dataclass(frozen=True, slots=True)
class RoleRule:
    see: RowScope = RowScope.OWN
    change: RowScope = RowScope.OWN
    unassigned: bool = False
    reassign: bool = False
    hidden_columns: frozenset[str] = frozenset()
    read_only_columns: frozenset[str] = frozenset()

    @property
    def unwritable_columns(self) -> frozenset[str]:
        return self.hidden_columns | self.read_only_columns

    def __or__(self, other: "RoleRule") -> "RoleRule":
        # A role that sees no rows lends no columns; otherwise a column is
        # out of reach only if it is out of reach for every role.
        if self.see is RowScope.NONE and other.see is not RowScope.NONE:
            hidden, unwritable = other.hidden_columns, other.unwritable_columns
        elif other.see is RowScope.NONE and self.see is not RowScope.NONE:
            hidden, unwritable = self.hidden_columns, self.unwritable_columns
        else:
            hidden = self.hidden_columns & other.hidden_columns
            unwritable = self.unwritable_columns & other.unwritable_columns
        return RoleRule(
            see=self.see | other.see,
            change=self.change | other.change,
            unassigned=self.unassigned or other.unassigned,
            reassign=self.reassign or other.reassign,
            hidden_columns=hidden,
            read_only_columns=unwritable - hidden,
        )

    def as_json(self) -> dict[str, object]:
        out: dict[str, object] = {
            "see": self.see.value,
            "change": self.change.value,
            "unassigned": self.unassigned,
            "reassign": self.reassign,
        }
        if self.hidden_columns:
            out["hidden_columns"] = sorted(self.hidden_columns)
        if self.read_only_columns:
            out["read_only_columns"] = sorted(self.read_only_columns)
        return out


NOTHING = RoleRule(see=RowScope.NONE, change=RowScope.NONE)
EVERYTHING = RoleRule(see=RowScope.ALL, change=RowScope.ALL, reassign=True)


@dataclass(frozen=True, slots=True)
class Viewer:
    """Who is reading, as the rules ask: a person, their roles, whether the
    table is theirs."""

    user_id: UUID | None
    role_keys: frozenset[RoleKey]
    owns_table: bool = False


@dataclass(frozen=True, slots=True)
class RowRuleSet:
    roles: Mapping[RoleKey, RoleRule] = field(default_factory=dict)
    everyone: RoleRule = field(default_factory=RoleRule)
    people_columns: tuple[str, ...] = ()
    owner_sees_all: bool = True

    # ── what a viewer may do ─────────────────────────────────────────

    def rule_for(self, viewer: Viewer) -> RoleRule:
        """The union of the viewer's roles' rules; ``everyone`` if none is named."""
        named = [self.roles[key] for key in viewer.role_keys if key in self.roles]
        rule = NOTHING
        for each in named or [self.everyone]:
            rule = rule | each
        if viewer.owns_table and self.owner_sees_all:
            rule = rule | EVERYTHING
        return rule

    def sees(
        self,
        viewer: Viewer,
        *,
        owner_id: UUID | None,
        people: Iterable[UUID | None] = (),
        mode: ReadMode = ReadMode.VISIBLE,
    ) -> bool:
        """Whether ``viewer`` sees a row owned by ``owner_id`` that names
        ``people`` in its people columns -- exactly what the policies decide."""
        if mode is ReadMode.PLATFORM:
            return True
        if viewer.user_id is None:
            return False  # a contact or outsider: never a member's rows
        rule = self.rule_for(viewer)
        named = viewer.user_id is not None and (
            owner_id == viewer.user_id or viewer.user_id in set(people)
        )
        if named and rule.see is not RowScope.NONE:
            return True
        if mode is not ReadMode.VISIBLE:
            return False
        if rule.see is RowScope.ALL:
            return True
        return owner_id is None and rule.unassigned

    def sees_all(self, viewer: Viewer) -> bool:
        return self.rule_for(viewer).see is RowScope.ALL

    def column_rule(self, viewer: Viewer) -> RoleRule:
        """The columns out of ``viewer``'s reach. Someone who is not a member
        -- a contact, an outsider -- gets ``everyone``'s."""
        if viewer.user_id is None:
            return self.everyone
        return self.rule_for(viewer)

    def named_columns(self) -> frozenset[str]:
        """Every column some rule hides or keeps read-only."""
        rules = [self.everyone, *self.roles.values()]
        return frozenset().union(*(rule.unwritable_columns for rule in rules))

    def is_narrow(self) -> bool:
        """Whether anyone sees less than every row: the table needs policies."""
        rules = [self.everyone, *self.roles.values()]
        return any(rule.see is not RowScope.ALL for rule in rules)

    # ── stored form ──────────────────────────────────────────────────

    def as_json(self) -> dict[str, object]:
        return {
            "roles": {key: rule.as_json() for key, rule in sorted(self.roles.items())},
            "everyone": self.everyone.as_json(),
            "people_columns": list(self.people_columns),
            "owner_sees_all": self.owner_sees_all,
        }

    @classmethod
    def from_json(cls, raw: Mapping[str, object]) -> "RowRuleSet":
        """Parse and validate. Refuses rather than guesses: a typo in a rule
        set would show rows to people it was written to keep them from."""
        if not isinstance(raw, Mapping):
            raise DatastoreValidationError("access must be an object")
        unknown = set(raw) - {"roles", "everyone", "people_columns", "owner_sees_all"}
        if unknown:
            raise DatastoreValidationError(
                f"Unknown access fields: {', '.join(sorted(unknown))}"
            )
        roles_raw = raw.get("roles") or {}
        if not isinstance(roles_raw, Mapping):
            raise DatastoreValidationError("access.roles must map role names to rules")
        roles = {
            _role_key(key): _rule(value, where=f"roles.{key}")
            for key, value in roles_raw.items()
        }
        people = raw.get("people_columns") or []
        if not isinstance(people, list) or not all(isinstance(p, str) for p in people):
            raise DatastoreValidationError(
                "access.people_columns must list column names"
            )
        return cls(
            roles=roles,
            everyone=_rule(raw.get("everyone") or {}, where="everyone"),
            people_columns=tuple(dict.fromkeys(people)),
            owner_sees_all=raw.get("owner_sees_all", True) is not False,
        )

    # ── the rules every table had before rules existed ───────────────

    @classmethod
    def default(cls, *, enable_rls: bool) -> "RowRuleSet":
        """Today's behaviour, exactly: a shared table shows every row to
        everyone; a per-user one shows each member their own, and every row
        to administrators and to the table's owner."""
        if not enable_rls:
            return cls(everyone=RoleRule(see=RowScope.ALL, change=RowScope.ALL))
        return cls(roles={ADMIN_ROLE: EVERYTHING})


def rules_of(access: Mapping[str, object] | None, *, enable_rls: bool) -> RowRuleSet:
    """A table's rules: what it stores, or the defaults it always had."""
    if access is None:
        return RowRuleSet.default(enable_rls=enable_rls)
    return RowRuleSet.from_json(access)


class RuledTable(Protocol):
    access: Mapping[str, object] | None
    enable_rls: bool


def table_rules(table: RuledTable) -> RowRuleSet:
    """The rules of a table entity: what it stores, or its defaults."""
    return rules_of(table.access, enable_rls=table.enable_rls)


def _role_key(key: object) -> RoleKey:
    if not isinstance(key, str) or not key.strip():
        raise DatastoreValidationError("A rule must name a role")
    return key.strip()


def _rule(raw: object, *, where: str) -> RoleRule:
    if not isinstance(raw, Mapping):
        raise DatastoreValidationError(f"access.{where} must be an object")
    unknown = set(raw) - {
        "see",
        "change",
        "unassigned",
        "reassign",
        "hidden_columns",
        "read_only_columns",
    }
    if unknown:
        raise DatastoreValidationError(
            f"Unknown fields in access.{where}: {', '.join(sorted(unknown))}"
        )
    see = _scope(raw.get("see", "OWN"), where=f"{where}.see")
    change = _scope(raw.get("change", "OWN"), where=f"{where}.change")
    if change is RowScope.ALL and see is not RowScope.ALL:
        raise DatastoreValidationError(
            f"access.{where}: a role cannot change rows it cannot see"
        )
    if change is RowScope.OWN and see is RowScope.NONE:
        raise DatastoreValidationError(
            f"access.{where}: a role cannot change rows it cannot see"
        )
    hidden = _columns(raw.get("hidden_columns"), where=f"{where}.hidden_columns")
    read_only = _columns(
        raw.get("read_only_columns"), where=f"{where}.read_only_columns"
    )
    return RoleRule(
        see=see,
        change=change,
        unassigned=raw.get("unassigned") is True,
        reassign=raw.get("reassign") is True,
        hidden_columns=hidden,
        read_only_columns=read_only - hidden,
    )


def _columns(raw: object, *, where: str) -> frozenset[str]:
    if raw is None:
        return frozenset()
    if not isinstance(raw, list) or not all(isinstance(c, str) and c for c in raw):
        raise DatastoreValidationError(f"access.{where} must list column names")
    return frozenset(raw)


def _scope(value: object, *, where: str) -> RowScope:
    try:
        return RowScope(str(value).upper())
    except ValueError as exc:
        raise DatastoreValidationError(
            f"access.{where} must be NONE, OWN or ALL, not {value!r}"
        ) from exc


__all__ = [
    "ADMIN_ROLE",
    "EVERYTHING",
    "NOTHING",
    "ReadMode",
    "RoleKey",
    "RowAccess",
    "RoleRule",
    "RowRuleSet",
    "RowScope",
    "Viewer",
    "rules_of",
    "table_rules",
]
