from __future__ import annotations

import os
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from .types import JsonObject


#: The largest JSON result a function may return.
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
#: The log a run carries back: stdout and stderr together, not each. The
#: backend keeps 4 MiB of the two combined (``runtime_logs.LOG_LIMIT_BYTES``)
#: plus a redaction margin of 64 KiB, so anything past that was carried, parsed
#: and sent only to be thrown away.
MAX_LOG_BYTES = 4 * 1024 * 1024 + 64 * 1024
#: The largest reply frame a revision worker may send: a result at its cap,
#: the logs at theirs, and room for the JSON around them. Each frame is told by
#: its length before it is read (see ``worker_pool.read_frame``), so a reader
#: holds no buffer this size until it reads a frame this size.
WORKER_FRAME_LIMIT_BYTES = MAX_OUTPUT_BYTES + MAX_LOG_BYTES + 256 * 1024
#: The error a run stopped at its deadline fails with, whether the worker
#: stopped it (soft) or the server killed the worker (hard).
DEADLINE_MESSAGE = "function was stopped at its deadline; partial output is in its logs"


class RuntimeModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RuntimeIdentity(RuntimeModel):
    #: ``None`` on a run started for a contact, which acts for no member.
    user_id: UUID | None
    user_email: str | None = None
    #: The member's name. The backend sends it only when set.
    user_name: str | None = None
    #: The contact such a run serves. The backend sends it only when set.
    contact_id: UUID | None = None
    pod_id: UUID
    function_id: UUID
    function_name: str
    organization_id: UUID | None = None


class RuntimeInvocation(RuntimeModel):
    protocol_version: Literal[2] = 2
    input: JsonObject
    config: JsonObject | None = None
    identity: RuntimeIdentity
    lemma_base_url: str
    deadline_at: datetime


class RunAccepted(RuntimeModel):
    accepted: Literal[True] = True
    run_id: UUID


class FunctionSchemaSet(RuntimeModel):
    input: JsonObject
    output: JsonObject
    config: JsonObject | None = None


#: The ABI of the runtime in a Linux function sandbox (the image's own).
LINUX_RUNTIME_ABI = "lemma-function-python-3.14-linux-x86_64-1"
#: The ABI of a host function runtime on an Apple Silicon Mac.
MACOS_ARM64_RUNTIME_ABI = "lemma-function-python-3.14-macos-arm64-1"
#: Where the host function provider tells a runtime which ABI it is; a
#: sandbox image sets none and is the Linux one.
RUNTIME_ABI_ENV = "LEMMA_FUNCTION_RUNTIME_ABI"


def runtime_abi() -> str:
    """The ABI this runtime runs: what an artifact must have been built for."""
    return os.environ.get(RUNTIME_ABI_ENV) or LINUX_RUNTIME_ABI


class FunctionArtifactManifest(RuntimeModel):
    format_version: Literal[1] = 1
    runtime_abi: str
    builder_digest: str
    dependency_lock: tuple[str, ...] = ()
    source_path: str = "function.py"
    input_model: str
    output_model: str
    entrypoint: str
    config_model: str | None = None
    dependency_path: str | None = None


class WorkerRequest(RuntimeModel):
    artifact_root: str
    manifest: FunctionArtifactManifest
    run_id: UUID
    input_data: JsonObject
    config: JsonObject | None
    identity: RuntimeIdentity
    lemma_token: str
    lemma_base_url: str
    #: When the run is stopped. Optional so a server and worker from different
    #: builds still understand each other; without it there is no soft cancel.
    deadline_at: datetime | None = None


class RuntimeActivity(RuntimeModel):
    """What a runtime has in flight: the idle sweep releases one with none.

    A run accepted asynchronously runs with no request open, so only the
    runtime can say it is still running.
    """

    runs: tuple[UUID, ...] = ()
    inspections: int = 0


class RuntimeFailure(RuntimeModel):
    name: str
    message: str
    traceback: tuple[str, ...] = ()


class SchemaInspection(RuntimeModel):
    ok: bool
    schemas: FunctionSchemaSet | None = None
    error: RuntimeFailure | None = None

    def model_post_init(self, _context: Any) -> None:
        if self.ok != (self.schemas is not None) or self.ok == (self.error is not None):
            raise ValueError("schema inspection result is inconsistent")


class WorkerResult(RuntimeModel):
    ok: bool
    output_data: JsonObject | None = None
    error: RuntimeFailure | None = None

    def model_post_init(self, _context: Any) -> None:
        if self.ok == (self.error is not None):
            raise ValueError("successful results cannot contain an error")


class WorkerResponse(WorkerResult):
    stdout: str = ""
    stderr: str = ""
    output_truncated: bool = False


class WorkerReady(RuntimeModel):
    ready: bool
    schemas: FunctionSchemaSet | None = None
    error: RuntimeFailure | None = None

    def model_post_init(self, _context: Any) -> None:
        if self.ready == (self.error is not None):
            raise ValueError("ready workers cannot contain an error")
        if not self.ready and self.schemas is not None:
            raise ValueError("failed workers cannot return schemas")


class TerminalReport(RuntimeModel):
    status: Literal["completed", "failed"]
    output_data: JsonObject | None = None
    error: RuntimeFailure | None = None
    stdout: str
    stderr: str
    output_truncated: bool = False
