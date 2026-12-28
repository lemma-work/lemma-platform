"""Which processes a machine is running, as this backend recorded starting them.

One Redis hash per machine keyed by process id: what the runtime cannot say
about a process -- the command a person typed, the run that started it, that
it is a service. ``machine_processes`` joins it with what the runtime reports.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from uuid import UUID

from app.core.config import settings
from app.core.infrastructure.redis.client import get_redis
from sandbox_runtime.protocol import ProcessState

_KEY = "machine:processes:v1:{machine_id}"
#: Held while one start of a named service checks that none is running and
#: records itself: without it two concurrent starts both found none and both
#: ran. Expires on its own, so a start that died holding it blocks the name
#: for no longer than this.
_START_CLAIM_KEY = "machine:service-start:v1:{machine_id}:{name}"
_START_CLAIM_SECONDS = 120
_RELEASE_IF_OURS = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "return redis.call('del', KEYS[1]) else return 0 end"
)
#: Entries outlive their process by this much, so a finished process's exit
#: code can still be read by whoever was watching it.
_ENTRY_TTL_SECONDS = 7 * 24 * 3600


@dataclass(frozen=True, slots=True)
class ProcessRecord:
    process_id: str
    command: str
    cwd: str
    started_at: str
    started_by: str | None = None
    #: The pod app whose page started it, as ``started_by``.
    app_id: str | None = None
    tty: bool = False
    run_id: str | None = None
    service: str | None = None
    restart_on_resume: bool = False
    #: Whether a credential directory of its own may still be on the machine.
    git_credentials: bool = False
    #: A host sandbox's process: the Mac it was started on, and that run's
    #: root. Its later operations go there, not to the conversation's latest.
    host_id: str | None = None
    host_root: str | None = None


_RECORD_FIELDS = frozenset(f.name for f in fields(ProcessRecord))


@dataclass(frozen=True, slots=True)
class ProcessView:
    record: ProcessRecord
    state: ProcessState
    exit_code: int | None


def _encoded(record: ProcessRecord) -> str:
    """One process's record, a few hundred bytes; `_record` reads it back."""
    return json.dumps(asdict(record))


class MachineProcessRegistry:
    def __init__(self, *, redis_url: str | None = None) -> None:
        self._redis = get_redis(url=redis_url or settings.redis_url)

    def _key(self, machine_id: UUID) -> str:
        return _KEY.format(machine_id=machine_id)

    async def put(self, machine_id: UUID, record: ProcessRecord) -> None:
        key = self._key(machine_id)
        await self._redis.hset(key, record.process_id, _encoded(record))
        await self._redis.expire(key, _ENTRY_TTL_SECONDS)

    async def get(self, machine_id: UUID, process_id: str) -> ProcessRecord | None:
        raw = await self._redis.hget(self._key(machine_id), process_id)
        return _record(raw) if raw else None

    async def all(self, machine_id: UUID) -> list[ProcessRecord]:
        raw = await self._redis.hgetall(self._key(machine_id))
        records = [_record(value) for value in (raw or {}).values()]
        return [record for record in records if record is not None]

    async def drop(self, machine_id: UUID, process_ids: list[str]) -> None:
        if process_ids:
            await self._redis.hdel(self._key(machine_id), *process_ids)

    async def claim_start(self, machine_id: UUID, name: str, token: str) -> bool:
        """Whether this start of service ``name`` holds the name now; False
        while another start of it is in flight."""
        key = _START_CLAIM_KEY.format(machine_id=machine_id, name=name)
        return bool(await self._redis.set(key, token, nx=True, ex=_START_CLAIM_SECONDS))

    async def release_start(self, machine_id: UUID, name: str, token: str) -> None:
        key = _START_CLAIM_KEY.format(machine_id=machine_id, name=name)
        await self._redis.eval(_RELEASE_IF_OURS, 1, key, token)


def _record(raw: object) -> ProcessRecord | None:
    try:
        data = json.loads(raw if isinstance(raw, str) else bytes(raw).decode())  # type: ignore[arg-type]
        # Only the known fields: an entry written before `env` left the
        # registry still names it, and must still read.
        return ProcessRecord(**{k: v for k, v in data.items() if k in _RECORD_FIELDS})
    except TypeError, ValueError:
        return None
