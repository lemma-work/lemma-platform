"""Is the GitHub App subscribed to every event the catalog offers triggers on?

An App created before an event was added to the manifest never receives it,
and a schedule on it is accepted and never fires. The operator script asks
``GET /app``; an installation delivery that lists its events is checked for
free.
"""

from __future__ import annotations

import logging

import httpx
import pytest

from app.modules.connectors.infrastructure.webhook_sources.github import (
    APP_EVENTS,
    SUPPORTED_EVENTS,
)
from app.modules.connectors.services.auth.github_app_events import (
    app_events,
    missing_events,
    warn_on_missing_events,
)


_EVENT = "connectors.github_app.events_missing.degraded"


def _warnings(caplog: pytest.LogCaptureFixture) -> list[dict[str, object]]:
    """The structured warnings logged under this module's event name."""
    return [
        record.msg
        for record in caplog.records
        if record.levelno >= logging.WARNING
        and isinstance(record.msg, dict)
        and record.msg.get("event") == _EVENT
    ]


def _sign() -> str:
    return "signed"


def test_what_is_missing_is_named_in_order():
    subscribed = sorted(
        (SUPPORTED_EVENTS | APP_EVENTS) - {"check_run", "pull_request_review"}
    )
    assert missing_events([*subscribed, "star"]) == [
        "check_run",
        "pull_request_review",
    ]
    assert missing_events(SUPPORTED_EVENTS | APP_EVENTS) == []
    # The App's own events count: without ``organization`` nobody hears that
    # a GitHub admin backing a binding left.
    assert missing_events(SUPPORTED_EVENTS) == ["organization"]


def test_an_installation_delivery_missing_events_is_warned_about(caplog):
    payload = {
        "action": "created",
        "installation": {"id": 42, "events": ["push", "pull_request"]},
    }

    with caplog.at_level("WARNING"):
        missing = warn_on_missing_events(payload)

    assert "check_run" in missing and "push" not in missing
    [fields] = _warnings(caplog)
    assert fields["installation_id"] == "42"
    assert "check_run" in str(fields["missing_events"]).split(",")


@pytest.mark.parametrize(
    "payload",
    [
        {"installation": {"id": 42, "events": sorted(SUPPORTED_EVENTS | APP_EVENTS)}},
        # A trigger delivery names its installation without the event list:
        # that says nothing, not "everything is missing".
        {"installation": {"id": 42}},
        {"action": "opened"},
    ],
)
def test_nothing_is_warned_without_a_gap(caplog, payload):
    with caplog.at_level("WARNING"):
        assert warn_on_missing_events(payload) == []
    assert _warnings(caplog) == []


@pytest.mark.asyncio
async def test_the_apps_own_events_are_read_as_the_app():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"slug": "lemma", "events": ["push"]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        events = await app_events(client, sign=_sign)

    assert events == ["push"]
    assert seen[0].url.path == "/app"
    assert seen[0].headers["authorization"] == "Bearer signed"


@pytest.mark.asyncio
async def test_a_refusal_is_raised_not_read_as_no_events():
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(401))
    ) as client:
        with pytest.raises(httpx.HTTPStatusError):
            await app_events(client, sign=_sign)


@pytest.mark.asyncio
async def test_an_installation_delivery_is_checked_as_it_is_observed(caplog):
    from app.modules.connectors.infrastructure.webhook_sources.github import (
        GitHubWebhookSource,
    )
    from app.modules.schedule.contracts import VerifiedDelivery, WebhookDelivery

    payload = {"action": "created", "installation": {"id": 7, "events": ["push"]}}
    with caplog.at_level("WARNING"):
        for event in ("installation", "installation_repositories", "push"):
            delivery = WebhookDelivery(
                source="github", raw_body=b"{}", headers={"X-GitHub-Event": event}
            )
            await GitHubWebhookSource().observe(
                VerifiedDelivery(
                    delivery=delivery, payload=payload, organization_ids=None
                )
            )

    # The two lifecycle events, and not a trigger delivery.
    warned = _warnings(caplog)
    assert [fields["installation_id"] for fields in warned] == ["7", "7"]
