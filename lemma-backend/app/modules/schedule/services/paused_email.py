"""The email that tells an owner the platform paused their schedule."""

from __future__ import annotations

from uuid import UUID

from app.core.email.transactional import (
    EmailAction,
    EmailDetail,
    RenderedEmail,
    render_transactional_email,
)
from app.core.helpers.humanize import humanize_name


def render_schedule_paused_email(
    *,
    schedule_name: str | None,
    schedule_id: UUID,
    consecutive_failures: int,
    review_url: str,
    reason: str = "consecutive_failures",
    to_administrator: bool = False,
    withheld: bool = False,
) -> tuple[str, RenderedEmail]:
    """``withheld``: the reader may not see this schedule, so name nothing.

    Set for administrators told about a departed member's schedule they
    cannot open (PERSONAL, or RESTRICTED without a grant):
    no name, no id, no link to it -- only that one of their automations
    stopped and why.
    """
    display_name = humanize_name(schedule_name) if schedule_name else None
    display_name = display_name or f"Schedule {schedule_id}"
    if withheld:
        display_name = "One of their automations"
    copy = {
        "SCHEDULE_TOO_FREQUENT": (
            "was paused because it runs too frequently",
            "Lemma paused this scheduled automation because its recurring frequency exceeds the configured minimum interval.",
        ),
        "SCHEDULE_ONE_TIME_MISSED": (
            "was paused because its one-time execution was missed",
            "Lemma paused this one-time automation because its scheduled timestamp has already passed.",
        ),
        "SCHEDULE_REJECTED": (
            "was paused because the scheduler rejected it",
            "Lemma paused this scheduled automation because the scheduler could not accept its configuration.",
        ),
        "SCHEDULE_OWNER_LEFT_POD": (
            "was turned off because the person who set it up left the space",
            (
                "Lemma turned off this automation because it runs as someone "
                "who is no longer in the space, so every run would have done "
                "nothing. Someone still in the space can set it up again as "
                "themselves, or delete it."
            ),
        ),
        "STEWARD_LEFT": (
            "was paused because the person it runs as left the space",
            (
                "Lemma paused this team automation because the person it ran "
                "as is no longer in the space. Anyone who can edit it can take "
                "it over: it then runs as them, and picks up where it stopped."
            ),
        ),
        "NEEDS_YOUR_SETUP": (
            "needs you to confirm it again",
            (
                "This automation runs for you, and it changed in a way that "
                "needs your say: a new input, a new account to connect, or a "
                "different thing to run. Turn it back on once you have looked."
            ),
        ),
        "SOURCE_GONE": (
            "was turned off because what it listened to is gone",
            (
                "Lemma turned off this automation because the app or "
                "installation it listened to was removed. Reconnect it, then "
                "turn the automation back on."
            ),
        ),
        "ORG_STOOD_DOWN": (
            "was turned off because your organization gave up its connection",
            (
                "Lemma turned off this automation because your organization no "
                "longer holds the connection it listened through. It comes back "
                "on by itself if the connection is restored."
            ),
        ),
        "SCHEDULE_OWNER_INACTIVE": (
            "was turned off because the account it runs as is no longer active",
            (
                "Lemma turned off this automation because it runs as someone "
                "whose account is no longer active, so every run would have "
                "done nothing. Someone else in the space can set it up again "
                "as themselves, or delete it."
            ),
        ),
        "MCP_AUTHOR_LEFT_POD": (
            "was turned off because the person who set it up left the space",
            (
                "Lemma turned off this automation because it listened to a connected "
                "server through the account of someone who is no longer in the "
                "space. Someone still in the space can set it up again on their own "
                "account."
            ),
        ),
        "MCP_CONNECTOR_UNRESOLVED": (
            "was turned off because its connector no longer reaches its account",
            (
                "Lemma turned off this automation because the pod connector it "
                "listened through no longer means the account it was listening "
                "on: a shared account was withdrawn, or the connector changed. "
                "Turn it back on to listen through what the connector means now."
            ),
        ),
        "MCP_SUBSCRIPTION_LAPSED": (
            "was turned off because its server stopped telling us about events",
            (
                "Lemma turned off this automation because the connected server "
                "stopped accepting its subscription, so it could never start again. "
                "Reconnect the account if it needs signing in again, then turn the "
                "automation back on."
            ),
        ),
        "fire_cap": (
            "was paused because it fired more times in a day than allowed",
            (
                "Lemma paused this automation because it started more runs in "
                "one day than its daily limit. That usually means it is "
                "triggering itself -- a workflow writing to the table it "
                "watches, or a webhook sending in a loop. What it would have "
                "fired since is listed as skipped on the schedule."
            ),
        ),
        "fire_failed": (
            "was paused because Lemma could not start its scheduled run",
            (
                "Lemma paused this scheduled automation because starting one of "
                "its scheduled runs kept failing, and it would otherwise have "
                "stopped without a word. Turning it back on schedules its next "
                "run."
            ),
        ),
        "SCHEDULE_VALIDATION_ERROR": (
            "was paused because its configuration is invalid",
            "Lemma paused this scheduled automation because its time configuration is invalid.",
        ),
    }.get(
        reason,
        (
            "was paused after repeated failures",
            "Lemma automatically paused this scheduled automation after repeated failed runs.",
        ),
    )
    summary, explanation = copy
    details = [
        EmailDetail("Schedule", display_name),
        EmailDetail("Schedule ID", str(schedule_id)),
    ]
    follow_up = (
        "Review the underlying error, then re-enable the schedule when the "
        "cause has been addressed."
    )
    if withheld:
        details = []
        if reason == "SCHEDULE_OWNER_LEFT_POD":
            # Nobody else can open it, so nobody else can delete it.
            explanation = (
                "Lemma turned off this automation because it runs as someone "
                "who is no longer in the space, so every run would have done "
                "nothing."
            )
        elif reason == "SCHEDULE_OWNER_INACTIVE":
            explanation = (
                "Lemma turned off this automation because it runs as someone "
                "whose account is no longer active, so every run would have "
                "done nothing."
            )
        follow_up = "It was not shared with you, so it is not named here. It stays off."
    if reason == "consecutive_failures":
        details.insert(
            1, EmailDetail("Consecutive failures", str(consecutive_failures))
        )
    rendered = render_transactional_email(
        preheader=f"{display_name} {summary}.",
        eyebrow="Automation paused",
        heading=f"{display_name} needs attention.",
        body=(explanation, follow_up),
        action=None if withheld else EmailAction("Review schedule", review_url),
        details=tuple(details),
        footer=(
            (
                "You are receiving this because you administer the space, and "
                "the person who created this automation "
                + (
                    "no longer has an active account."
                    if reason == "SCHEDULE_OWNER_INACTIVE"
                    else "is no longer in it."
                )
            )
            if to_administrator
            else "You are receiving this because you created this scheduled automation.",
        ),
    )
    return f"{display_name} {summary}", rendered
