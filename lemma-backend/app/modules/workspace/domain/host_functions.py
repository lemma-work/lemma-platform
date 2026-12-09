"""Host function sandboxes: a pod's function runtime as a process on this Mac.

See docs/architecture/desktop-host-functions.md. Like a host workspace
(``domain/host_execution``), the fabric is read from the id: a host function
sandbox's id is a UUIDv8 carrying its own tag, derived from the pod. A pod's
sandbox-fabric function runtime keeps the pod id itself, so the two are
different rows and different ids, and switching where functions run never
hands one fabric's sandbox to the other.
"""

from __future__ import annotations

import hashlib
from uuid import UUID

#: The provider name recorded on a host function sandbox's instances.
HOST_FUNCTION_PROVIDER = "host_function"

#: The row's slug, beside the sandbox fabric's ``default`` for the same pod.
HOST_FUNCTION_SLUG = "host-functions"

#: The first six bytes of every host function sandbox id.
_TAG = b"lmhfn1"


def host_function_sandbox_id(pod_id: UUID) -> UUID:
    """The host function sandbox a pod runs its functions in. Deterministic."""
    digest = hashlib.sha256(b"lemma-host-functions:" + pod_id.bytes)
    raw = bytearray(_TAG + digest.digest()[: 16 - len(_TAG)])
    raw[6] = (raw[6] & 0x0F) | 0x80  # version 8
    raw[8] = (raw[8] & 0x3F) | 0x80  # RFC 9562 variant
    return UUID(bytes=bytes(raw))


def is_host_function_sandbox_id(sandbox_id: UUID) -> bool:
    return sandbox_id.version == 8 and sandbox_id.bytes[: len(_TAG)] == _TAG
