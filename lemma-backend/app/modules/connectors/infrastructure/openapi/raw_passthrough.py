"""The raw passthrough's input fields that are not the request itself."""

from __future__ import annotations

#: Opt-in to follow redirects. Off, a 3xx comes back as
#: ``{status, location, headers}`` (``OpenApiHttpExecutor``).
RAW_FOLLOW_REDIRECTS_SCHEMA: dict[str, object] = {
    "type": "boolean",
    "default": False,
    "description": (
        "Follow redirects (each hop is checked, and credentials are dropped "
        "when a hop leaves the API's origin). Off, a redirect is returned as "
        "{status, location, headers}."
    ),
}

__all__ = ["RAW_FOLLOW_REDIRECTS_SCHEMA"]
