"""What names an installed bundle, and which of its parts are recorded.

The server's import and the CLI's client-side import both record what a bundle
put into a pod, under the same key, so an upgrade or uninstall finds the same
install whichever path made it. The key is derived here, once, for both.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

#: The part kinds an install records, spelled as the import plan's step kinds.
#: Files, folders, connectors and machines are left out: a bundle may carry
#: thousands of files, and a connector or machine is shared by what else the
#: pod runs, so neither is a bundle's to remove.
OWNED_PART_KINDS: tuple[str, ...] = (
    "TABLE",
    "FUNCTION",
    "AGENT",
    "WORKFLOW",
    "SCHEDULE",
    "APP",
    "SURFACE",
)

#: ``created``: this import made the part or wrote its content.
#: ``adopted``: the part was already there and the import left it as it was.
PART_ORIGINS: tuple[str, ...] = ("created", "adopted")

BUNDLE_KEY_MAX_LENGTH = 100
_NOT_SLUG = re.compile(r"[^a-z0-9]+")


def bundle_key(pod_manifest: Mapping[str, object]) -> str | None:
    """The key an install of this bundle is recorded under: its ``pod.json``
    name as a slug, or ``None`` when it has no usable name."""
    name = pod_manifest.get("name")
    if not isinstance(name, str):
        return None
    slug = _NOT_SLUG.sub("-", name.strip().lower()).strip("-")
    slug = slug[:BUNDLE_KEY_MAX_LENGTH].rstrip("-")
    return slug or None


def bundle_version(pod_manifest: Mapping[str, object]) -> str | None:
    """The bundle's own ``pod.json`` version, when it states one as text."""
    version = pod_manifest.get("version")
    if isinstance(version, str) and version.strip():
        return version.strip()[:64]
    return None


__all__ = [
    "BUNDLE_KEY_MAX_LENGTH",
    "OWNED_PART_KINDS",
    "PART_ORIGINS",
    "bundle_key",
    "bundle_version",
]
