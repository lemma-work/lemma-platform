"""What `/machines/{ref}/processes` takes and answers."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.workspace.api.controllers.machine_process_git import (
    GitCredentialsRequest,
)
from app.modules.workspace.services.machine_process_registry import ProcessView


class TerminalSizeModel(BaseModel):
    cols: int = Field(ge=1, le=1000)
    rows: int = Field(ge=1, le=1000)


class StartProcessRequest(BaseModel):
    command: str = Field(min_length=1, max_length=64 * 1024)
    cwd: str | None = Field(
        default=None,
        description=(
            "Inside the machine's home: absolute, `~/...`, or relative to "
            "~/lemma. Defaults to ~/lemma."
        ),
    )
    env: dict[str, str] = Field(default_factory=dict)
    tty: TerminalSizeModel | None = Field(
        default=None, description="Run in a terminal of this size (for a shell)."
    )
    timeout_seconds: int | None = Field(
        default=None,
        ge=1,
        description="How long it may run. Capped at the machine's process lifetime.",
    )
    service: str | None = Field(
        default=None,
        max_length=64,
        description=(
            "Run as a named service: not stopped when the run that started it "
            "ends, listed under Processes as a service. It keeps the machine "
            "awake only while it produces output (MACHINE_SERVICE_IDLE_SECONDS)."
        ),
    )
    restart_on_resume: bool = Field(
        default=False, description="With `service`: start it again after a pause."
    )
    run_id: str | None = Field(
        default=None,
        max_length=64,
        description="Stop it when this run ends (pod machines tag agent work this way).",
    )
    pod_id: UUID | None = Field(
        default=None,
        description=(
            "On a person's own machine, the pod their process works in: its "
            "`LEMMA_TOKEN` reaches what they may do in that pod and nothing "
            "else. Without one the process gets no Lemma token. Ignored on a "
            "pod's machine, and from an agent, a function or an app: theirs is "
            "always their own pod's."
        ),
    )
    git_credentials: GitCredentialsRequest | None = Field(
        default=None,
        description=(
            "Let `git` and `gh` in this process use a pod connector's GitHub "
            "credential, as the caller. Held in a directory of the process's "
            "own and removed when it ends; a service restarted after a pause "
            "gets a fresh one."
        ),
    )


class ProcessResponse(BaseModel):
    id: str
    command: str
    cwd: str
    state: Literal[
        "reserved",
        "starting",
        "unknown",
        "running",
        "succeeded",
        "failed",
        "cancelled",
        "timed_out",
    ]
    exit_code: int | None = None
    started_at: str | None = None
    started_by: UUID | None = None
    app_id: UUID | None = Field(
        default=None,
        description="The pod app whose page started it, as `started_by`.",
    )
    tty: bool = False
    service: str | None = None
    run_id: str | None = None


class ProcessListResponse(BaseModel):
    processes: list[ProcessResponse]


class OutputChunkModel(BaseModel):
    sequence: int
    channel: Literal["stdout", "stderr", "pty"]
    data: str = Field(description="UTF-8, with undecodable bytes replaced.")


class ProcessOutputResponse(BaseModel):
    chunks: list[OutputChunkModel]
    next_sequence: int
    state: str
    exit_code: int | None = None
    truncated_before_sequence: int | None = None


class ProcessInputRequest(BaseModel):
    data: str | None = Field(default=None, description="Text to type.")
    data_base64: str | None = Field(default=None, description="Raw bytes, base64.")


def process_response(view: ProcessView) -> ProcessResponse:
    record = view.record
    return ProcessResponse(
        id=record.process_id,
        command=record.command,
        cwd=record.cwd,
        state=str(getattr(view.state, "value", view.state)),  # type: ignore[arg-type]
        exit_code=view.exit_code,
        started_at=record.started_at or None,
        started_by=UUID(record.started_by) if record.started_by else None,
        app_id=UUID(record.app_id) if record.app_id else None,
        tty=record.tty,
        service=record.service,
        run_id=record.run_id,
    )
