from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from .types import JsonObject


#: The ``StreamReader`` limit a revision worker's stdout is read with. A worker
#: answers each request with one JSON line, and asyncio's default limit of
#: 64 KiB made any larger result -- or a run with that much log -- a
#: ``LimitOverrunError`` instead of an answer.
WORKER_FRAME_LIMIT_BYTES = 16 * 1024 * 1024
#: The largest JSON result a function may return. Below the frame limit so a
#: result at the cap still leaves room for the run's logs in the same line.
MAX_OUTPUT_BYTES = 8 * 1024 * 1024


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
