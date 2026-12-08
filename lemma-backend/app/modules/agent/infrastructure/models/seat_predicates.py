"""What ``uq_agent_conversations_channel_person`` holds to one per person.

A person's live conversation with an agent on a platform of a channel
(``LIVE_SEAT``) -- except a member's email, which is one conversation per
thread (``MEMBER_EMAIL``, migration 0082). Spelled with their constants, never
parameters: a query the index is to answer repeats them verbatim
(``infrastructure/db/channel_conversations``), or the planner cannot prove
them and skips the index.
"""

LIVE_SEAT = "channel_id IS NOT NULL AND parent_id IS NULL AND NOT is_archived"

#: The platform a member's email is kept on.
EMAIL_PLATFORM = "RESEND"

MEMBER_EMAIL = f"COALESCE(platform, '') = '{EMAIL_PLATFORM}' AND contact_id IS NULL"

#: The index's whole predicate.
HELD_TO_ONE = f"{LIVE_SEAT} AND NOT ({MEMBER_EMAIL})"

__all__ = ["EMAIL_PLATFORM", "HELD_TO_ONE", "LIVE_SEAT", "MEMBER_EMAIL"]
