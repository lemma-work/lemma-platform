"""Function domain entities."""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import ClassVar, Literal
from uuid import UUID

from pydantic import BaseModel, Field, PrivateAttr

from app.core.authorization.context import ResourceType
from app.core.domain.events import DomainEvent
from app.modules.function.domain.types import JsonObject


class FunctionStatus(str, Enum):
    """Status of a function."""

    DRAFT = "DRAFT"
    CODE_GENERATION = "CODE_GENERATION"
    READY = "READY"
    ERROR = "ERROR"


class FunctionRunStatus(str, Enum):
    """Status of a function run."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class FunctionType(str, Enum):
    """Execution mode for a function."""

    API = "API"
    JOB = "JOB"


class FunctionDispatchMode(str, Enum):
    """How the backend waits for one already-persisted function run."""

    SYNCHRONOUS = "SYNCHRONOUS"
    ASYNCHRONOUS = "ASYNCHRONOUS"


class FunctionArtifact(BaseModel):
    revision_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    generation: UUID | None = None

    #: Every generation-scoped artifact lives under this one prefix, so a
    #: reader that knows the digest but not the generation can still find it.
    STAGED_PREFIX: ClassVar[str] = "artifact-uploads"

    @property
    def artifact_filename(self) -> str:
        return f"{self.revision_hash.removeprefix('sha256:')}.zip"

    @property
    def artifact_path(self) -> str:
        digest = self.revision_hash.removeprefix("sha256:")
        return (
            f"{self.STAGED_PREFIX}/{self.generation}/{digest}.zip"
            if self.generation
            else f"artifacts/{digest}.zip"
        )

    def matches_staged_path(self, path: str) -> bool:
        """Whether ``path`` is some generation's copy of exactly this artifact.

        Only the filename is compared, and the filename is the content digest --
        so a match cannot be the wrong bytes, and the caller verifies the hash
        after reading anyway.
        """
        return path.rsplit("/", 1)[-1] == self.artifact_filename

    @property
    def code_path(self) -> str:
        digest = self.revision_hash.removeprefix("sha256:")
        root = f"revisions/{digest}"
        return (
            f"revision-uploads/{self.generation}/function.py"
            if self.generation
            else f"{root}/function.py"
        )

    model_config = {"frozen": True}


class FunctionArtifactManifest(BaseModel):
    """Typed, hashed metadata embedded in every immutable function artifact."""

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

    model_config = {"extra": "forbid", "frozen": True}


class FunctionSchemaSet(BaseModel):
    """Schemas extracted from one compiled function source."""

    input: JsonObject
    output: JsonObject
    config: JsonObject | None = None

    model_config = {"extra": "forbid", "frozen": True}


class FunctionExecutionDispatch(BaseModel):
    run_id: UUID
    pod_id: UUID
    function_id: UUID
    function_name: str
    #: ``None`` on a run started for a contact, which acts for no member.
    user_id: UUID | None
    user_email: str | None
    contact_id: UUID | None = None
    config: JsonObject | None
    mode: FunctionDispatchMode
    # While the run is PENDING this is the latest it may *start*; starting
    # replaces it with the execution deadline, ``execution_seconds`` later.
    deadline_at: datetime
    execution_seconds: int = Field(gt=0)
    revision_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    input_data: JsonObject

    model_config = {"from_attributes": True}


class FunctionSessionPrincipal(BaseModel):
    """Authenticated function identity on a runtime request.

    One of two shapes. A member's run carries a delegated session: ``user_id``
    and the ``session_id`` its token was minted under. A person-less run
    carries a function-run token, which names the one run and revision it was
    minted for (``run_id``, ``revision_hash``) and no user.
    """

    user_id: UUID | None = None
    pod_id: UUID
    function_id: UUID
    session_id: str | None = None
    actor_name: str | None = None
    scope: tuple[str, ...] = ()
    run_id: UUID | None = None
    revision_hash: str | None = None

    model_config = {"frozen": True}


class FunctionRunRuntimeContext(BaseModel):
    run_id: UUID
    deadline_at: datetime
    revision_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    artifact_path: str
    input_data: JsonObject
    config: JsonObject | None
    user_id: UUID | None
    user_email: str | None
    #: The person's name as Lemma shows it, read when the run starts. ``None``
    #: for a run with no member behind it, or a member who gave no name.
    user_name: str | None = None
    contact_id: UUID | None = None
    pod_id: UUID
    function_id: UUID
    function_name: str
    model_config = {"from_attributes": True}


class FunctionEntity(BaseModel):
    """Function entity representing a programmatic task."""

    resource_type: ClassVar[ResourceType] = ResourceType.FUNCTION

    id: UUID | None = None
    pod_id: UUID
    user_id: UUID
    name: str
    description: str | None = None
    icon_url: str | None = None
    input_schema: JsonObject = Field(default_factory=dict)
    output_schema: JsonObject = Field(default_factory=dict)
    config_schema: JsonObject | None = None
    code_path: str | None = None
    revision_hash: str | None = Field(default=None, pattern=r"^sha256:[0-9a-f]{64}$")
    code: str | None = None
    config: JsonObject | None = None
    type: FunctionType = FunctionType.API
    status: FunctionStatus = FunctionStatus.DRAFT
    visibility: str = "POD"
    contacts_invoke: bool = False
    assistant_invoke: bool = True
    pending_artifact: FunctionArtifact | None = Field(
        default=None, exclude=True, repr=False
    )
    allowed_actions: list[str] = Field(default_factory=list)
    # Timestamps
    created_at: datetime | None = None
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}


class FunctionRevisionEntity(BaseModel):
    """One built revision of a function, with the contract its code implements."""

    id: UUID | None = None
    function_id: UUID
    revision_number: int
    revision_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    code_path: str
    input_schema: JsonObject = Field(default_factory=dict)
    output_schema: JsonObject = Field(default_factory=dict)
    config_schema: JsonObject | None = None
    created_by: UUID | None = None
    label: str | None = None
    pruned_at: datetime | None = None
    purged_at: datetime | None = None
    generation: UUID | None = None
    created_at: datetime | None = None
    # Populated only when a caller asked for the code; reading it is a storage
    # round trip, so listing revisions never pays for it.
    code: str | None = None

    model_config = {"from_attributes": True}

    @property
    def is_pruned(self) -> bool:
        return self.pruned_at is not None

    @property
    def artifact_path(self) -> str:
        return FunctionArtifact(
            revision_hash=self.revision_hash, generation=self.generation
        ).artifact_path


class FunctionUpdateEntity(BaseModel):
    """Entity for updating function fields."""

    description: str | None = None
    icon_url: str | None = None
    code: str | None = None
    config: JsonObject | None = None
    type: FunctionType | None = None
    visibility: str | None = None
    assistant_invoke: bool | None = None
    #: The revision the caller last read; a save made against an older one is
    #: refused, so two editors cannot silently overwrite each other's code.
    expected_revision_hash: str | None = None
    model_config = {"from_attributes": True}


class RunAsWorkload(BaseModel):
    """Identifies the calling workload so its cached token is reused for execution."""

    workload_type: str
    workload_id: UUID
    workload_name: str | None = None


class FunctionRunEntity(BaseModel):
    """Function run entity representing an execution."""

    # `default=[]`, not `default_factory=list` -- pydantic copies the default
    # into each instance, so the list is still per-run, and the factory form
    # costs an uncached `inspect.signature(list)` on every instantiation. See
    # `app/core/domain/aggregate.py` for the measurement.
    _domain_events: list[DomainEvent] = PrivateAttr(default=[])

    id: UUID | None = None
    function_id: UUID
    revision_hash: str | None = Field(default=None, pattern=r"^sha256:[0-9a-f]{64}$")
    #: The member the run acts for; ``None`` on a run started for a contact,
    #: which runs as the function's own workload (``contact_functions``).
    #: Required all the same, so a run can't lose its member by omission.
    user_id: UUID | None
    #: The contact a person-less run serves; ``None`` for a member's run and
    #: for an anonymous form submission's.
    contact_id: UUID | None = None
    input_data: JsonObject | None = None
    output_data: JsonObject | None = None
    status: FunctionRunStatus = FunctionRunStatus.PENDING
    user_email: str | None = None
    job_id: str | None = None
    deadline_at: datetime | None = None
    #: A delayed run's requested start; ``None`` for a run started at once.
    scheduled_for: datetime | None = None
    error: str | None = None
    logs: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}

    @property
    def actor(self) -> str:
        """Who the run acted for, the way listings and logs name them."""
        if self.user_id is not None:
            return f"user:{self.user_id}"
        if self.contact_id is not None:
            return f"contact:{self.contact_id}"
        return "anonymous"

    def add_event(self, event: DomainEvent) -> None:
        self._domain_events.append(event)

    def collect_events(self) -> list[DomainEvent]:
        events = self._domain_events.copy()
        self._domain_events.clear()
        return events


@dataclass(frozen=True, slots=True)
class ResolvedExecution:
    """A resolved + authorized function and its freshly-created PENDING run,
    handed from the DB resolve phase to the sandbox execution phase."""

    function: FunctionEntity
    run: FunctionRunEntity
