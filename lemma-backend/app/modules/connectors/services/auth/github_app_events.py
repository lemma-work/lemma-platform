"""Whether the GitHub App is subscribed to every event the catalog offers.

GitHub reads the manifest's ``default_events`` once, when the App is created.
An event added to the manifest later reaches no App that already exists until
somebody ticks it under **Permissions & events** -- and until then a schedule
on it is accepted and never fires, with nothing anywhere saying why.

Two ways to find out, neither at boot (a call to GitHub there would put its
availability on the boot path, for a fact that changes only when a person
edits the App):

- ``scripts/check_github_app_events.py`` asks ``GET /app`` once, as the App,
  and names what is missing: what an operator runs per environment after a
  release that adds a trigger;
- an ``installation`` or ``installation_repositories`` delivery carries the
  installation's own event list, and ``warn_on_missing_events`` logs a warning
  naming what that installation does not receive -- free, and it fires in an
  environment nobody remembered to check.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping

import httpx

from app.core.log.log import get_logger
from app.modules.connectors.infrastructure.webhook_sources.github import (
    APP_EVENTS,
    SUPPORTED_EVENTS,
)
from app.modules.connectors.services.auth.github_app import app_jwt

logger = get_logger(__name__)

_GITHUB_API = "https://api.github.com"
_TIMEOUT_SECONDS = 15.0


def missing_events(subscribed: Iterable[str]) -> list[str]:
    """The catalog's events, and the App's own, ``subscribed`` leaves out."""
    return sorted(
        (SUPPORTED_EVENTS | APP_EVENTS) - {str(event) for event in subscribed}
    )


async def app_events(
    client: httpx.AsyncClient | None = None,
    *,
    sign: Callable[[], str] = app_jwt,
) -> list[str]:
    """The events the App itself is subscribed to (``GET /app``, as the App).

    ``sign`` mints the App's JWT; a test passes its own rather than a private
    key. Raises ``GitHubAppUnavailable`` with no private key configured, and
    ``httpx.HTTPStatusError`` when GitHub refuses.
    """
    if client is None:
        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as owned:
            return await app_events(owned, sign=sign)
    response = await client.get(
        f"{_GITHUB_API}/app",
        headers={
            "Authorization": f"Bearer {sign()}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    response.raise_for_status()
    events = response.json().get("events")
    return [str(event) for event in events] if isinstance(events, list) else []


def warn_on_missing_events(payload: Mapping[str, object]) -> list[str]:
    """Log what an installation named in ``payload`` is not subscribed to.

    Only a payload that carries the installation's event list says anything
    (installation lifecycle deliveries do; trigger deliveries do not), so
    anything else is no answer rather than "all missing". Returns what was
    missing, for the caller's tests.
    """
    installation = payload.get("installation")
    if not isinstance(installation, Mapping):
        return []
    events = installation.get("events")
    if not isinstance(events, list):
        return []
    missing = missing_events(str(event) for event in events)
    if missing:
        logger.warning(
            "connectors.github_app.events_missing.degraded",
            installation_id=str(installation.get("id")),
            missing_events=",".join(missing),
        )
    return missing


__all__ = ["app_events", "missing_events", "warn_on_missing_events"]
