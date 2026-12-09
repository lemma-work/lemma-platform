"""E2B's sandbox listings, read as this module's provider vocabulary.

A listing entry is the SDK's own record; what makes one ours, which sandbox it
holds and whether it is serving is read off its metadata here, so the provider
asks the SDK and this decides what the answer means.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol
from uuid import UUID

from app.modules.workspace.providers.base import ProviderInstance, ProviderObject
from app.modules.workspace.providers.e2b_common import (
    meta_epoch,
    meta_profile_digest,
    meta_sandbox_id,
    meta_template,
    superseded,
)


class ListedSandbox(Protocol):
    """One entry of an E2B ``Sandbox.list`` page, as far as this reads it."""

    sandbox_id: str
    state: object
    metadata: dict[str, str] | None


def _running(info: ListedSandbox) -> bool:
    return str(info.state).lower().endswith("running")


def listed_object(info: ListedSandbox, namespace: str) -> ProviderObject | None:
    """The sandbox object for orphan reclamation; None when it is not ours."""
    metadata = info.metadata or {}
    raw_id = metadata.get(meta_sandbox_id(namespace))
    if not raw_id:
        return None
    try:
        sandbox_id = UUID(raw_id)
    except ValueError:
        return None
    epoch = None
    raw_epoch = metadata.get(meta_epoch(namespace))
    if raw_epoch:
        try:
            epoch = int(raw_epoch)
        except ValueError:
            epoch = None
    return ProviderObject(
        provider_id=info.sandbox_id,
        name=info.sandbox_id,
        sandbox_id=sandbox_id,
        epoch=epoch,
        running=_running(info),
        legacy=False,
    )


def first_instance(
    matches: Iterable[ListedSandbox],
    namespace: str,
    *,
    generation: int | None = None,
) -> ProviderInstance | None:
    """The instance a metadata query found, of ``generation`` when asked."""
    # Prefer a running sandbox when several match, so a duplicate left by
    # an earlier failure does not shadow the one actually serving.
    ordered = sorted(matches, key=_running, reverse=True)
    for info in ordered:
        metadata = getattr(info, "metadata", None) or {}
        if superseded(metadata, namespace, generation):
            continue
        return ProviderInstance(
            provider_id=info.sandbox_id,
            name=info.sandbox_id,
            volume_name=None,
            running=_running(info),
            profile_digest=metadata.get(meta_profile_digest(namespace)),
            template=metadata.get(meta_template(namespace)),
        )
    return None
