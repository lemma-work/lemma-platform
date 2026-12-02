"""Is this environment's GitHub App subscribed to every trigger event?

GitHub reads the manifest's ``default_events`` only when the App is created,
so an event a release adds reaches no existing App until somebody ticks it
under the App's **Permissions & events**. Until then a schedule on it is
accepted and never fires. Run this in each environment after such a release,
with that environment's ``CONNECTOR_GITHUB_*`` settings loaded:

    uv run python scripts/check_github_app_events.py

It asks ``GET /app`` once, as the App, prints what is missing, and exits 1 if
anything is (2 if it could not ask).
"""

from __future__ import annotations

import asyncio
import sys

import httpx

from app.modules.connectors.services.auth.github_app import GitHubAppUnavailable
from app.modules.connectors.services.auth.github_app_events import (
    app_events,
    missing_events,
)


async def _check() -> int:
    try:
        subscribed = await app_events()
    except (GitHubAppUnavailable, httpx.HTTPError) as exc:
        print(f"Could not ask GitHub about the App: {exc}", file=sys.stderr)
        return 2
    missing = missing_events(subscribed)
    if not missing:
        print("The GitHub App is subscribed to every trigger event.")
        return 0
    print(
        "The GitHub App is not subscribed to: "
        + ", ".join(missing)
        + ". Tick them under the App's Permissions & events, then save."
    )
    return 1


def main() -> None:
    sys.exit(asyncio.run(_check()))


if __name__ == "__main__":
    main()
