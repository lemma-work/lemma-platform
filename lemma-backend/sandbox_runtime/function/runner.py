from __future__ import annotations

import argparse
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
from urllib.parse import urljoin
from uuid import UUID
import zipfile

import httpx

from .runtime_models import TerminalReport
from .trace_context import inject_trace_context


def _default_cache_root() -> Path:
    configured = os.environ.get("LEMMA_FUNCTION_CACHE_ROOT")
    if configured:
        return Path(configured)
    # Not under /tmp. The E2B template boots systemd, whose tmpfiles cleaner
    # deletes anything in /tmp unread for ten days. A function served by a
    # warm worker reads its source once, so the source aged out while the
    # entry's markers -- read on every run -- did not.
    return Path.home() / ".cache" / "lemma-function-cache"


_CACHE_ROOT = _default_cache_root()
_MAX_ARTIFACT_BYTES = 256 * 1024 * 1024
#: What the artifact cache may hold before the least recently used revisions
#: go. A paused-and-resumed sandbox kept every revision it ever ran.
_CACHE_MAX_BYTES = int(
    os.environ.get("LEMMA_FUNCTION_CACHE_MAX_BYTES", str(2 * 1024 * 1024 * 1024))
)
#: Evict past this share of the disk in use, whatever the byte budget says.
_CACHE_DISK_HIGH_WATER = 0.8
#: A revision used this recently is never evicted, so one resolved by a run
#: that has not yet started its worker is not deleted under it.
_CACHE_MIN_IDLE_SECONDS = 300.0
#: How stale an entry's last-used stamp may get before a hit refreshes it.
_CACHE_TOUCH_INTERVAL_SECONDS = 60.0
_CACHE_SIZE_FILE = ".bytes"
#: Every file the artifact unpacked to, so an entry missing one is refetched
#: instead of failing each new worker that tries to load it.
_CACHE_FILES_FILE = ".files"
_CALLBACK_GRACE_SECONDS = 60
# Per attempt, and long on purpose. The backend redacts up to megabytes of logs
# and writes the run before it answers, which takes seconds under load. The
# handler is not cancelled when the caller gives up, so a short timeout never
# lost a result -- it re-sent the same payload, and every re-send queued another
# redaction on a backend that was already behind.
_CALLBACK_ATTEMPT_TIMEOUT_SECONDS = 30.0


class GatewayClient:
    def __init__(
        self,
        base_url: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/") + "/"
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(20, read=60),
            follow_redirects=False,
            transport=transport,
            limits=httpx.Limits(
                max_connections=32,
                max_keepalive_connections=16,
                keepalive_expiry=300,
            ),
        )

    async def artifact(
        self,
        function_token: str,
        *,
        function_id: UUID,
        revision_hash: str,
        generation: UUID | None = None,
    ) -> bytes:
        response = await self._client.get(
            urljoin(
                self._base_url,
                (
                    "internal/function-runtime/functions/"
                    f"{function_id}/artifacts/{revision_hash}"
                ),
            ),
            params={"generation": str(generation)} if generation else None,
            headers=self._headers(f"Bearer {function_token}"),
        )
        response.raise_for_status()
        if len(response.content) > _MAX_ARTIFACT_BYTES:
            raise ValueError("function artifact exceeds the runtime limit")
        return response.content

    async def terminal(
        self,
        function_token: str,
        *,
        run_id: UUID,
        deadline_at: datetime,
        report: TerminalReport,
    ) -> None:
        url = urljoin(
            self._base_url,
            f"internal/function-runtime/runs/{run_id}:terminal",
        )
        headers = self._headers(f"Bearer {function_token}")
        retry_deadline = deadline_at.astimezone(timezone.utc) + timedelta(
            seconds=_CALLBACK_GRACE_SECONDS
        )
        delay_seconds = 0.1
        payload = report.model_dump(mode="json")
        while True:
            remaining = (retry_deadline - datetime.now(timezone.utc)).total_seconds()
            if remaining <= 0:
                raise TimeoutError("terminal callback retry deadline elapsed")
            request_timeout = min(_CALLBACK_ATTEMPT_TIMEOUT_SECONDS, remaining)
            retry_after_seconds: float | None = None
            try:
                response = await self._client.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=request_timeout,
                )
            except httpx.TransportError:
                if datetime.now(timezone.utc) >= retry_deadline:
                    raise
            else:
                if 200 <= response.status_code < 300:
                    return
                if not self._retryable_event_status(response.status_code):
                    response.raise_for_status()
                retry_after_seconds = self._retry_after_seconds(response)
                if datetime.now(timezone.utc) >= retry_deadline:
                    response.raise_for_status()
            sleep_seconds = retry_after_seconds or delay_seconds
            remaining = (retry_deadline - datetime.now(timezone.utc)).total_seconds()
            if remaining <= 0:
                raise TimeoutError("terminal callback retry deadline elapsed")
            await asyncio.sleep(min(sleep_seconds, remaining))
            delay_seconds = min(delay_seconds * 2, 1.0)

    @staticmethod
    def _retryable_event_status(status_code: int) -> bool:
        return status_code in {408, 425, 429} or status_code >= 500

    @staticmethod
    def _retry_after_seconds(response: httpx.Response) -> float | None:
        configured = response.headers.get("Retry-After")
        if configured is None:
            return None
        try:
            return max(0.05, min(float(configured), 1.0))
        except ValueError:
            return None

    async def close(self) -> None:
        await self._client.aclose()

    @staticmethod
    def _headers(authorization: str) -> dict[str, str]:
        headers = {"Authorization": authorization}
        inject_trace_context(headers)
        return headers


def _verify_artifact(data: bytes, expected: str) -> str:
    actual = f"sha256:{hashlib.sha256(data).hexdigest()}"
    if actual != expected:
        raise ValueError("function artifact digest mismatch")
    return actual.removeprefix("sha256:")


def _cached_artifact_root(digest: str) -> Path | None:
    target = _CACHE_ROOT / digest
    ready = target / ".ready"
    manifest = target / "manifest.json"
    try:
        valid = (
            target.is_dir()
            and manifest.is_file()
            and ready.read_text(encoding="utf-8") == digest
            and _entry_is_complete(target)
        )
    except OSError, ValueError:
        return None
    if not valid:
        return None
    _touch(ready)
    return target


def _entry_is_complete(entry: Path) -> bool:
    """Whether every file the artifact unpacked is still on disk.

    An entry without the list predates it and cannot be proven whole, so it
    is unpacked again once.
    """

    names = json.loads((entry / _CACHE_FILES_FILE).read_text(encoding="utf-8"))
    if not isinstance(names, list):
        return False
    return all(isinstance(name, str) and (entry / name).is_file() for name in names)


def _touch(ready: Path) -> None:
    """Record a use, at most once a minute: eviction is least recently used."""

    try:
        if time.time() - ready.stat().st_mtime >= _CACHE_TOUCH_INTERVAL_SECONDS:
            os.utime(ready)
    except OSError:
        pass


def _entry_bytes(entry: Path) -> int:
    recorded = entry / _CACHE_SIZE_FILE
    try:
        return int(recorded.read_text(encoding="utf-8"))
    except OSError, ValueError:
        pass
    total = 0
    for path in entry.rglob("*"):
        try:
            if path.is_file() and not path.is_symlink():
                total += path.stat().st_size
        except OSError:
            continue
    try:
        recorded.write_text(str(total), encoding="utf-8")
    except OSError:
        pass
    return total


def _disk_used_fraction(path: Path) -> float:
    usage = shutil.disk_usage(path)
    return usage.used / usage.total if usage.total else 0.0


def evict_artifact_cache(
    *,
    keep: frozenset[Path],
    root: Path | None = None,
    max_bytes: int | None = None,
    disk_high_water: float = _CACHE_DISK_HIGH_WATER,
    min_idle_seconds: float = _CACHE_MIN_IDLE_SECONDS,
) -> tuple[str, ...]:
    """Remove least recently used revisions until the cache fits.

    ``keep`` are revisions a live worker pool can still start from; they and
    anything used within ``min_idle_seconds`` stay whatever the budget. Returns
    the digests removed.
    """

    cache = root or _CACHE_ROOT
    budget = _CACHE_MAX_BYTES if max_bytes is None else max_bytes
    if not cache.is_dir():
        return ()
    entries: list[tuple[float, Path, int]] = []
    for entry in cache.iterdir():
        ready = entry / ".ready"
        try:
            if entry.name.startswith(".") or not ready.is_file():
                continue
            used_at = ready.stat().st_mtime
        except OSError:
            continue
        entries.append((used_at, entry, _entry_bytes(entry)))
    total = sum(size for _, _, size in entries)
    protected = {path.resolve() for path in keep}
    now = time.time()
    removed: list[str] = []
    for used_at, entry, size in sorted(entries, key=lambda item: item[0]):
        if total <= budget and _disk_used_fraction(cache) <= disk_high_water:
            break
        if entry.resolve() in protected or now - used_at < min_idle_seconds:
            continue
        shutil.rmtree(entry, ignore_errors=True)
        if entry.exists():
            continue
        total -= size
        removed.append(entry.name)
    return tuple(removed)


@asynccontextmanager
async def _artifact_cache_lock(digest: str, *, deadline_at: datetime):
    """Serialize the first download of one immutable revision across processes."""

    _CACHE_ROOT.mkdir(parents=True, exist_ok=True)
    lock_path = _CACHE_ROOT / f".{digest}.lock"
    handle = lock_path.open("a+b")
    acquired = False
    try:
        while True:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except BlockingIOError:
                remaining = deadline_at.timestamp() - time.time()
                if remaining <= 0:
                    raise TimeoutError("artifact cache lock deadline elapsed")
                await asyncio.sleep(min(0.05, remaining))
        yield
    finally:
        if acquired:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def _artifact_root(data: bytes, digest: str) -> Path:
    target = _CACHE_ROOT / digest
    cached = _cached_artifact_root(digest)
    if cached is not None:
        return cached
    if target.exists():
        shutil.rmtree(target)
    _CACHE_ROOT.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=f"{digest}.", dir=_CACHE_ROOT))
    try:
        archive_path = temporary / "artifact.zip"
        archive_path.write_bytes(data)
        with zipfile.ZipFile(archive_path) as archive:
            for member in archive.infolist():
                destination = (temporary / member.filename).resolve()
                if temporary.resolve() not in destination.parents:
                    raise ValueError("function artifact contains an unsafe path")
                if member.file_size > _MAX_ARTIFACT_BYTES:
                    raise ValueError("function artifact member exceeds the limit")
            archive.extractall(temporary)
            unpacked_bytes = sum(member.file_size for member in archive.infolist())
            unpacked_files = [
                member.filename for member in archive.infolist() if not member.is_dir()
            ]
        archive_path.unlink()
        (temporary / _CACHE_SIZE_FILE).write_text(str(unpacked_bytes), encoding="utf-8")
        (temporary / _CACHE_FILES_FILE).write_text(
            json.dumps(unpacked_files), encoding="utf-8"
        )
        (temporary / ".ready").write_text(digest, encoding="utf-8")
        try:
            os.replace(temporary, target)
        except OSError:
            cached = _cached_artifact_root(digest)
            if cached is None:
                raise
            return cached
        return target
    finally:
        if temporary.exists():
            shutil.rmtree(temporary, ignore_errors=True)


async def _resolve_artifact_root(
    gateway: GatewayClient,
    function_token: str,
    *,
    function_id: UUID,
    revision_hash: str,
    deadline_at: datetime,
    generation: UUID | None = None,
) -> Path:
    """Resolve an immutable revision without re-fetching a warm artifact."""

    digest = revision_hash.removeprefix("sha256:")
    cached = _cached_artifact_root(digest)
    if cached is not None:
        return cached
    async with _artifact_cache_lock(digest, deadline_at=deadline_at):
        # Another invocation may have populated the cache while this process
        # waited for the revision lock.
        cached = _cached_artifact_root(digest)
        if cached is not None:
            return cached
        artifact = await gateway.artifact(
            function_token,
            function_id=function_id,
            revision_hash=revision_hash,
            **({"generation": generation} if generation else {}),
        )
        return _artifact_root(
            artifact,
            _verify_artifact(artifact, revision_hash),
        )


#: How long a host runtime waits for open requests once told to stop.
HOST_GRACEFUL_SHUTDOWN_SECONDS = 3


def apply_resource_limits() -> None:
    """Bound this process and every worker it starts, when the host asks.

    Set by the host function provider (`LEMMA_FUNCTION_RLIMIT_*`); a container
    or E2B sandbox sets none and is bounded by its own fabric. Lowered only:
    a limit already below the one asked for is kept.
    """
    import resource

    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    for name, limit in (
        ("LEMMA_FUNCTION_RLIMIT_NOFILE", resource.RLIMIT_NOFILE),
        ("LEMMA_FUNCTION_RLIMIT_FSIZE", resource.RLIMIT_FSIZE),
    ):
        configured = os.environ.get(name)
        if not configured:
            continue
        soft, hard = resource.getrlimit(limit)
        wanted = int(configured)
        ceiling = wanted if hard == resource.RLIM_INFINITY else min(wanted, hard)
        current = soft if soft != resource.RLIM_INFINITY else ceiling
        resource.setrlimit(limit, (min(current, ceiling), ceiling))


def _exit_when_stdin_closes() -> None:
    """Stop when whoever started this process goes away.

    The host function provider holds this process's stdin and never writes to
    it; its end closes when the backend exits, however it exits. SIGTERM lets
    uvicorn run the lifespan, which stops every worker.
    """
    import signal
    import threading

    def watch() -> None:
        while os.read(0, 4096):
            pass
        os.kill(os.getpid(), signal.SIGTERM)

    threading.Thread(target=watch, name="stdin-watch", daemon=True).start()


def main() -> None:
    parser = argparse.ArgumentParser(prog="lemma-function-runtime")
    parser.add_argument("command", choices=("serve",))
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument(
        "--fd",
        type=int,
        default=None,
        help="serve on this already-listening socket instead of --host/--port",
    )
    parser.add_argument("--exit-with-stdin", action="store_true")
    parser.add_argument("--max-workers", type=int, default=32)
    parser.add_argument("--max-cached-revisions", type=int, default=16)
    args = parser.parse_args()
    import uvicorn

    from .server import create_app

    if os.environ.get("LEMMA_FUNCTION_RLIMIT_NOFILE") or os.environ.get(
        "LEMMA_FUNCTION_RLIMIT_FSIZE"
    ):
        apply_resource_limits()
    if args.exit_with_stdin:
        _exit_when_stdin_closes()
    app = create_app(
        max_workers=args.max_workers,
        max_cached_revisions=args.max_cached_revisions,
    )
    if args.fd is not None:
        # Bounded: uvicorn otherwise waits on every open request before the
        # lifespan stops the workers, and a synchronous run's request lasts as
        # long as the run. Shorter than the provider's grace before it signals
        # the group (`host_function._STOP_GRACE_SECONDS`), which a backend that
        # has died is not there to send.
        uvicorn.run(
            app,
            fd=args.fd,
            log_level="warning",
            access_log=False,
            timeout_graceful_shutdown=HOST_GRACEFUL_SHUTDOWN_SECONDS,
        )
        return
    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level="warning",
        access_log=False,
    )


if __name__ == "__main__":
    main()
