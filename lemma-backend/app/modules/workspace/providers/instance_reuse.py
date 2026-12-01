"""What becomes of an instance a provider still holds when its sandbox is ensured.

Reused as it is, started where it stopped, or replaced -- rebuilt against the
same volume because the fabric cannot start it in place, or provisioned afresh
because the provider has its own reason not to hand it back. Read structurally
off the provider, so one that declares none of this reuses and resumes, which
is what every provider did before these existed.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from app.modules.workspace.domain.sandbox import SandboxKind
from app.modules.workspace.providers.base import ProviderInstance

#: ``replace`` and ``rebuild`` both provision; they are told apart on the span.
InstanceOutcome = Literal["replace", "rebuild", "start", "reuse"]


def resumes_stopped_instances(provider: object) -> bool:
    """Can this provider bring a stopped instance back where it is?

    Read structurally rather than off the Protocol: a provider that does not
    declare it resumes, which is what every provider did before the capability
    existed.
    """
    return bool(getattr(provider, "resumes_stopped_instances", True))


async def needs_replacement(
    provider: object,
    instance: ProviderInstance,
    *,
    sandbox_id: UUID,
    kind: SandboxKind,
    deadline_at: datetime,
) -> bool:
    """Should this sandbox be replaced rather than resumed or reused?

    Optional, read structurally like ``resumes_stopped_instances``: a provider
    without the check never replaces on this path. E2B answers for a function
    sandbox whose disk has filled (``e2b_disk``).
    """
    check = getattr(provider, "needs_replacement", None)
    if check is None:
        return False
    return bool(
        await check(instance, sandbox_id=sandbox_id, kind=kind, deadline_at=deadline_at)
    )


async def instance_outcome(
    provider: object,
    existing: ProviderInstance,
    *,
    sandbox_id: UUID,
    kind: SandboxKind,
    deadline_at: datetime,
) -> InstanceOutcome:
    """What ensuring a sandbox does with the instance the provider still has."""
    if await needs_replacement(
        provider,
        existing,
        sandbox_id=sandbox_id,
        kind=kind,
        deadline_at=deadline_at,
    ):
        # The provider's own reason to replace what it would otherwise hand
        # back -- on E2B, a function sandbox whose disk filled. Reuse never
        # reaches `create`, where that is otherwise read; provisioning does,
        # and replaces it there.
        return "replace"
    if existing.running:
        return "reuse"
    # Rebuilt against the same volume rather than waited for: new compute, the
    # same files. See `resumes_stopped_instances`.
    if not resumes_stopped_instances(provider):
        return "rebuild"
    return "start"
