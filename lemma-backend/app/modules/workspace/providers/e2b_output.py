"""Turning E2B's streaming output into a resumable, sequenced cursor.

This is the one genuine impedance mismatch in the E2B provider, and it is worth
naming precisely. E2B delivers process output by *pushing* it to a callback
while a connection is held open. Every caller above this module *pulls* it:
"give me everything after sequence N, and wait up to M seconds for more". That
pull model is not an accident -- it is what lets a workspace session be rebuilt
on every tool call, survive a backend restart mid-command, and let two pollers
read the same long-running process without stealing bytes from each other.

So the provider owns the buffer that E2B does not have. Callbacks append into a
sequenced Redis list; reads serve from it. On the Docker path this same buffer
lives inside the sandbox, maintained by the workspace runtime. On E2B there is
nowhere in the sandbox to put it, so it lives here instead.

Redis rather than process memory, deliberately: an in-process dict would tie a
running command to the one backend process that happened to start it, so a
rolling restart -- or simply a second replica handling the next poll -- would
lose output the agent had not read yet.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field

from redis.asyncio import Redis

from sandbox_runtime.errors import SandboxProcessNotFound
from sandbox_runtime.protocol import (
    ProcessOutputChannel,
    ProcessOutputChunk,
    ProcessOutputSnapshot,
    ProcessState,
)

from app.core.config import settings
from app.core.infrastructure.redis.client import get_redis

# Long enough that an agent which parks a build and comes back still sees it,
# short enough that abandoned output does not accumulate forever.
_RETENTION_SECONDS = 60 * 60
# A runaway `yes` must not fill Redis. Past this the oldest chunks are dropped
# and the reader is told, so an agent sees "output was truncated" rather than
# silently believing it read everything.
_MAX_CHUNKS = 4096
#: Characters per stored chunk before its size is checked.
_MAX_CHUNK_CHARS = 16_384
#: Serialized bytes per stored chunk. Characters alone are not a size: JSON
#: escapes control characters to six bytes each, and UTF-8 spends up to four on
#: one character. With `_MAX_CHUNKS` this bounds a process's buffered output at
#: about 80MB whatever it prints.
_MAX_CHUNK_BYTES = 20_000


def _encode_chunk(channel: str, text: str, sequence: int) -> str:
    return json.dumps({"c": channel, "d": text, "n": sequence}, ensure_ascii=False)


def _bounded_pieces(text: str) -> list[str]:
    """``text`` split into pieces whose encoded chunk stays under the byte cap."""
    pieces: list[str] = []
    pending = [
        text[start : start + _MAX_CHUNK_CHARS]
        for start in range(0, len(text), _MAX_CHUNK_CHARS)
    ]
    pending.reverse()
    while pending:
        piece = pending.pop()
        # Sequence 0 stands in for the real one: it is at most a few digits
        # shorter, which the cap's slack above a full ASCII chunk absorbs.
        oversized = len(_encode_chunk("stdout", piece, 0).encode()) > _MAX_CHUNK_BYTES
        if oversized and len(piece) > 1:
            middle = len(piece) // 2
            pending.extend((piece[middle:], piece[:middle]))
        else:
            pieces.append(piece)
    return pieces


def _decode_state(raw_state: bytes | str) -> tuple[ProcessState, int | None]:
    try:
        decoded = json.loads(raw_state)
        return ProcessState(decoded["s"]), decoded["e"]
    except KeyError, TypeError, ValueError:
        # A malformed or half-written state key means the process is simply
        # not known to have finished.
        return ProcessState.RUNNING, None


@dataclass(frozen=True, slots=True)
class E2BOutputBuffer:
    """Sequenced output for one process, shared across pollers and replicas."""

    key_prefix: str = "workspace:e2b:output:v1"
    #: Reserving a sequence range and pushing its chunks are two round trips.
    #: Two callbacks interleaving between them would push higher sequences
    #: before lower ones, and a reader's cursor would step past the late ones.
    #: Every callback for a process runs in the process holding its SDK
    #: connection, through this buffer, so an in-process lock is enough.
    _append_lock: asyncio.Lock = field(
        default_factory=asyncio.Lock, compare=False, repr=False
    )
    #: The client to use; the shared one for the configured Redis when None.
    redis: Redis | None = field(default=None, compare=False, repr=False)

    @property
    def _redis(self) -> Redis:
        if self.redis is not None:
            return self.redis
        return get_redis(url=settings.redis_url)

    def _chunks_key(self, process_id: str) -> str:
        return f"{self.key_prefix}:{process_id}:chunks"

    def _state_key(self, process_id: str) -> str:
        return f"{self.key_prefix}:{process_id}:state"

    def _sequence_key(self, process_id: str) -> str:
        return f"{self.key_prefix}:{process_id}:seq"

    async def append(
        self, process_id: str, *, channel: ProcessOutputChannel, data: bytes
    ) -> None:
        if not data:
            return
        redis = self._redis
        key = self._chunks_key(process_id)
        # The absolute sequence is stamped into the chunk rather than derived
        # from its position, because position is not stable: `ltrim` below
        # shifts every surviving index left. A reader whose cursor was a list
        # index therefore skipped exactly as many chunks as were dropped, and
        # once its cursor reached the cap it matched nothing at all and the
        # process went silent to that reader for the rest of its life.
        #
        # Split to a bounded size first. `_MAX_CHUNKS` bounds the list's length,
        # and a length is only a memory bound if each entry is bounded too: the
        # SDK hands over whatever it received, so one noisy process could hold
        # 4,096 arbitrarily large chunks for as long as it kept being polled.
        pieces = _bounded_pieces(data.decode("utf-8", errors="replace"))
        async with self._append_lock:
            last = int(await redis.incrby(self._sequence_key(process_id), len(pieces)))
            # Sequences are reserved for everything, but only what the list can
            # keep is sent: pushing more than `_MAX_CHUNKS` only for `ltrim` to
            # drop it would make one huge callback a huge Redis write. A reader
            # sees the dropped ones as truncation, exactly as if `ltrim` had.
            kept = pieces[-_MAX_CHUNKS:]
            first_kept = last - len(kept) + 1
            payloads = [
                _encode_chunk(channel.value, piece, first_kept + offset)
                for offset, piece in enumerate(kept)
            ]
            pipe = redis.pipeline()
            pipe.rpush(key, *payloads)
            # Trimming here rather than on read keeps the memory bound honest
            # even if nobody ever reads this process's output.
            pipe.ltrim(key, -_MAX_CHUNKS, -1)
            pipe.expire(key, _RETENTION_SECONDS)
            pipe.expire(self._sequence_key(process_id), _RETENTION_SECONDS)
            await pipe.execute()

    async def record_start(self, process_id: str) -> None:
        await self._write_state(process_id, state=ProcessState.RUNNING, exit_code=None)

    async def record_exit(self, process_id: str, *, exit_code: int | None) -> None:
        await self._write_state(
            process_id,
            state=(ProcessState.SUCCEEDED if exit_code == 0 else ProcessState.FAILED),
            exit_code=exit_code,
        )

    async def record_unknown(self, process_id: str) -> None:
        """We stopped being able to watch. That is not the process ending.

        `record_exit(exit_code=None)` maps to FAILED, because the only test is
        `exit_code == 0`. So a dropped SDK stream -- which is what a long,
        silent command provokes, since nothing keeps the HTTP/2 stream warm --
        was written as a terminal failure of a command that was still running.
        The agent was told its build had failed, and the idle sweeper was told
        the sandbox was free to release, both while the work was live.
        """
        await self._write_state(process_id, state=ProcessState.UNKNOWN, exit_code=None)

    async def record_cancelled(self, process_id: str) -> None:
        await self._write_state(
            process_id, state=ProcessState.CANCELLED, exit_code=None
        )

    async def _write_state(
        self, process_id: str, *, state: ProcessState, exit_code: int | None
    ) -> None:
        await self._redis.set(
            self._state_key(process_id),
            json.dumps({"s": state.value, "e": exit_code}),
            ex=_RETENTION_SECONDS,
        )

    async def read_state(
        self, process_id: str
    ) -> tuple[ProcessState, int | None] | None:
        """The process's state and exit code, or None when nothing is recorded.

        For listings, which need only the state. `read` fetches the whole
        output buffer and renews its retention, so a listing that used it pulled
        every process's output just to learn whether it had ended, and kept
        every abandoned buffer alive for as long as anything listed the sandbox.
        Returns None rather than raising: one process aging out is a fact about
        that process, not a reason the whole listing cannot be answered.
        """
        redis = self._redis
        raw_state = await redis.get(self._state_key(process_id))
        if raw_state is None:
            # `append` renews the chunks, not the state written at start, so a
            # command that has printed for longer than the retention window
            # still exists -- and has not recorded an exit, which would have
            # rewritten the state.
            if await redis.exists(self._chunks_key(process_id)):
                return ProcessState.RUNNING, None
            return None
        return _decode_state(raw_state)

    async def read(
        self, process_id: str, *, after_sequence: int
    ) -> ProcessOutputSnapshot:
        """Everything *strictly after* ``after_sequence``.

        Both halves of that sentence are load-bearing, and getting either wrong
        is not a subtle failure. Sequences are 1-based and the bound is
        exclusive, because a reader advances its cursor to the sequence of the
        last chunk it consumed and asks again from there. Treating the bound as
        an inclusive list index re-delivers that chunk on every poll, so a
        command that printed one line appears to have printed it twenty times.
        """
        redis = self._redis
        key = self._chunks_key(process_id)
        state_key = self._state_key(process_id)
        total = await redis.llen(key)
        raw_state = await redis.get(state_key)

        if total == 0 and raw_state is None:
            # Nothing was ever recorded under this id. The default below is
            # `RUNNING`, which is right for a process that has started and not
            # yet written anything -- and wrong for one that does not exist,
            # which it reported as running, with no output, forever. A caller
            # polling a bad id never learned anything was wrong.
            raise SandboxProcessNotFound(f"no process {process_id} in this sandbox")

        # Being read is being wanted. The retention window is otherwise renewed
        # only when output arrives or the state changes, so a process that ran
        # for over an hour without printing lost both keys and read as never
        # having existed -- a live background server reported as unknown.
        # Renewed here, a polled process stays known for as long as someone is
        # still asking about it.
        pipe = redis.pipeline()
        pipe.expire(state_key, _RETENTION_SECONDS)
        pipe.expire(key, _RETENTION_SECONDS)
        pipe.expire(self._sequence_key(process_id), _RETENTION_SECONDS)
        await pipe.execute()

        # The list is trimmed from the left, so the absolute sequence of the
        # oldest retained chunk is however many were dropped. Tracking total
        # appends separately would be more precise; this errs toward telling
        # the reader that truncation happened.
        state, exit_code = (
            _decode_state(raw_state) if raw_state else (ProcessState.RUNNING, None)
        )

        # Where the retained window starts in absolute terms. Trimming drops
        # from the left, so index 0 is not sequence 1 once anything has been
        # dropped -- and the difference is what a positional cursor got wrong.
        oldest_sequence = await self._oldest_sequence(process_id, total=total)
        start_index = (
            0
            if oldest_sequence is None
            else max(0, after_sequence - (oldest_sequence - 1))
        )
        raw_chunks = (
            await redis.lrange(key, start_index, -1) if start_index < total else []
        )

        chunks: list[ProcessOutputChunk] = []
        for offset, raw in enumerate(raw_chunks):
            try:
                decoded = json.loads(raw)
                # Older chunks were written before sequences were stamped;
                # position is the best available answer for those.
                sequence = int(
                    decoded.get("n", (oldest_sequence or 1) + start_index + offset)
                )
                chunks.append(
                    ProcessOutputChunk(
                        sequence=sequence,
                        channel=ProcessOutputChannel(decoded["c"]),
                        data=decoded["d"].encode(),
                    )
                )
            except KeyError, TypeError, ValueError:
                continue

        # What the module docstring has always promised the reader, and never
        # delivered: this was hard-coded to 0, so output dropped to stay inside
        # the memory bound was indistinguishable from output that never existed.
        dropped_before = (
            oldest_sequence - 1
            if oldest_sequence is not None and after_sequence < oldest_sequence - 1
            else 0
        )
        next_sequence = (
            chunks[-1].sequence if chunks else max(after_sequence, dropped_before)
        )

        return ProcessOutputSnapshot(
            chunks=tuple(chunks),
            next_sequence=next_sequence,
            truncated_before_sequence=dropped_before,
            state=state,
            exit_code=exit_code,
        )

    async def _oldest_sequence(self, process_id: str, *, total: int) -> int | None:
        """Absolute sequence of the oldest chunk still retained."""
        if total <= 0:
            return None
        raw = await self._redis.lindex(self._chunks_key(process_id), 0)
        if not raw:
            return None
        try:
            return int(json.loads(raw)["n"])
        except KeyError, TypeError, ValueError:
            # Written before sequences were stamped: treat the window as
            # starting at 1, which is what the old positional scheme assumed.
            return 1

    async def forget(self, process_id: str) -> None:
        await self._redis.delete(
            self._chunks_key(process_id), self._state_key(process_id)
        )
