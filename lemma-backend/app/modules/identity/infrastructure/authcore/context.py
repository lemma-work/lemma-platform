"""What every embedded-core handler needs: keys, lifetimes, a database and a clock."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.identity.infrastructure.authcore.crypto import CoreKeys

#: A request or response body of the core API: JSON from the SDK's querier,
#: shaped by CDI 5.4 and checked on the SDK's side. Named once so the handlers
#: say what they carry rather than repeating ``dict[str, Any]``.
CoreJson = dict[str, Any]

#: Every handler answers a JSON object, as the core does.
CoreResponse = CoreJson


class CoreRequestError(Exception):
    """A request the embedded core refuses outright: answered 400, never OK.

    For inputs Lemma's SDK configuration never sends (anti-CSRF tokens, phone
    numbers, other tenants). Refusing is the fail-closed answer: an empty
    success would let a caller believe something happened that did not.
    """


@dataclass(frozen=True)
class CoreContext:
    keys: CoreKeys
    session_maker: async_sessionmaker[AsyncSession]
    access_token_validity_ms: int
    refresh_token_validity_ms: int
    password_reset_token_validity_ms: int = 3_600_000
    passwordless_code_lifetime_ms: int = 900_000
    passwordless_max_attempts: int = 5
    clock: Callable[[], float] = field(default=time.time)

    def now_ms(self) -> int:
        return int(self.clock() * 1000)


def reject_unsupported_tenant(tenant_id: str) -> None:
    if tenant_id != "public":
        raise CoreRequestError("The embedded auth core serves the public tenant only")
