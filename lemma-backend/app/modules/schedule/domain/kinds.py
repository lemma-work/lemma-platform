"""Who a schedule belongs to, who it runs for, and why the platform stopped it.

Three kinds (``ScheduleKind``):

- ``PERSONAL`` -- one member's. It runs as them; only they change what it does.
- ``TEAM`` -- the pod's. It runs as its *steward* (``schedule.user_id``).
  Whoever changes what it does becomes the steward: the edit is held to what
  creating it would ask of them, and the previous steward is told. When the
  steward leaves the pod it stops, and the people who can take it over are told.
- ``PER_MEMBER`` -- one definition that each member turns on for themselves
  (an *enrolment*). A time runs it once per enrolled member; an event on one
  member's account runs it once, for them. Each run is as that member, with
  their own accounts; the rows it writes are theirs. ``user_id`` is only
  who last changed the definition, and lends it no authority.

``PauseReason`` is every value the platform writes to ``paused_reason`` --
on a schedule, or on one member's enrolment. A person pausing writes none
(``paused_by_user_id`` says who). Clients say why in one line per reason.
"""

from __future__ import annotations

from enum import StrEnum


class ScheduleKind(StrEnum):
    PERSONAL = "PERSONAL"
    TEAM = "TEAM"
    PER_MEMBER = "PER_MEMBER"


class PauseReason(StrEnum):
    #: Five terminal failures in a row (the breaker).
    CONSECUTIVE_FAILURES = "consecutive_failures"
    #: More fires in a day than its daily ceiling.
    FIRE_CAP = "fire_cap"
    #: A TIME fire item ran out of tries.
    FIRE_FAILED = "fire_failed"
    #: A cron that can no longer produce a fire.
    NO_FUTURE_FIRE = "SCHEDULE_VALIDATION_ERROR"
    #: A one-shot whose moment passed before it was armed.
    ONE_TIME_MISSED = "SCHEDULE_ONE_TIME_MISSED"
    #: The person it ran as left the pod (a PERSONAL schedule).
    OWNER_LEFT_POD = "SCHEDULE_OWNER_LEFT_POD"
    #: The account it runs as was deactivated or deleted (PERSONAL or TEAM).
    OWNER_INACTIVE = "SCHEDULE_OWNER_INACTIVE"
    #: A TEAM schedule's steward left the pod; anyone who may edit it can take over.
    STEWARD_LEFT = "STEWARD_LEFT"
    #: It would run as somebody who has not agreed yet: a TEAM schedule handed
    #: to them, or a PER_MEMBER definition that changed under them.
    NEEDS_YOUR_SETUP = "NEEDS_YOUR_SETUP"
    #: Connected-server listening: the listening account's person left.
    MCP_AUTHOR_LEFT_POD = "MCP_AUTHOR_LEFT_POD"
    #: Connected-server listening: the connector no longer means that account.
    MCP_CONNECTOR_UNRESOLVED = "MCP_CONNECTOR_UNRESOLVED"
    #: Connected-server listening: the server stopped taking the subscription.
    MCP_SUBSCRIPTION_LAPSED = "MCP_SUBSCRIPTION_LAPSED"
    #: What a webhook schedule listened to stopped existing (an app uninstalled).
    SOURCE_GONE = "SOURCE_GONE"
    #: The organization gave up what it listened through; others still hold it.
    ORG_STOOD_DOWN = "ORG_STOOD_DOWN"


#: The schedule types a PER_MEMBER definition may have. A WEBHOOK one listens on
#: each member's own account, with a subscription of its own per member
#: (``services/member_triggers.py``). A table change already runs as the row's
#: owner (``run_as: ROW_OWNER``).
PER_MEMBER_TYPES = frozenset({"TIME", "WEBHOOK"})

__all__ = ["PER_MEMBER_TYPES", "PauseReason", "ScheduleKind"]
