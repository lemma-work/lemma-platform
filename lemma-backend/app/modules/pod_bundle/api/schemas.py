"""Request/response models for the pod bundle API."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.pod_bundle.api.plan_install_fields import PlanInstallFields
from app.modules.pod_bundle.domain.connector_plan import (
    ConnectorChoice,
    ConnectorPlan,
)
from app.modules.pod_bundle.domain.state import (
    BUNDLE_PATH_MAX_LENGTH,
    BUNDLE_PATH_PATTERN,
    TEMPLATE_NAME_PATTERN,
    BundleSourceKind,
    ExportState,
    ExportStatus,
    ImportPlan,
    ImportState,
    ImportStatus,
    OutcomePlanAction,
    PlannedOutcome,
    Progress,
    PublishState,
    PublishMode,
    PublishStatus,
    StepStatus,
)


class ExportStartRequest(BaseModel):
    """Body for starting a pod export."""

    # The removed `with_data`/`with_files` switches meant "every table" and
    # "every folder". Ignoring them would answer a request for everything with
    # nothing, silently -- the worst of both readings -- so an unknown field is
    # an error here rather than something quietly dropped.
    model_config = ConfigDict(extra="forbid")

    data_tables: list[str] | None = Field(
        default=None,
        description=(
            "Tables whose rows to seed into the bundle, named one by one. There "
            "is deliberately no 'every table' switch: row data is the part of a "
            "pod most likely to be private, so it leaves the pod only for tables "
            "the caller actually asked for. Omit for a bundle with no row data. "
            "A name that is not a table in this pod is skipped with a warning. "
            "Row data is capped (per-table and in total) regardless."
        ),
    )
    file_folders: list[str] | None = Field(
        default=None,
        description=(
            "Folder paths whose contents to include, named one by one (e.g. "
            "['/reports', '/config']). Each is exported with everything beneath "
            "it. As with `data_tables` there is no 'every folder' switch. Omit "
            "for a bundle with no files. A path that is not a folder in this pod "
            "is skipped with a warning. File bytes share a conservative size "
            "budget with table row data."
        ),
    )
    include: list[str] | None = Field(
        default=None,
        description=(
            "Optional list of resource types to include (e.g. ['tables', "
            "'agents']). Omit to export every supported resource type."
        ),
    )
    ttl_seconds: int | None = Field(
        default=None,
        description=(
            "Requested lifetime (seconds) of the signed download URL + archive "
            "retention. Clamped to the configured maximum; omit for the default."
        ),
    )


class ExportProgressResponse(BaseModel):
    done: int = 0
    total: int = 0

    @classmethod
    def from_domain(cls, progress: Progress) -> "ExportProgressResponse":
        return cls(done=progress.done, total=progress.total)


class ExportStatusResponse(BaseModel):
    """Status of a pod export job (pure Redis read)."""

    export_id: UUID
    status: ExportStatus
    progress: ExportProgressResponse = Field(default_factory=ExportProgressResponse)
    bundle_filename: str | None = None
    download_url: str | None = Field(
        default=None,
        description=(
            "Signed, authenticated download URL; present once the export is "
            "READY. Requires a logged-in lemma user to fetch."
        ),
    )
    expires_at: datetime | None = Field(
        default=None, description="When the download URL (and archive) expires."
    )
    warnings: list[str] = Field(
        default_factory=list,
        description="Data/asset-cap notices (e.g. truncated seed rows, skipped files).",
    )
    error: str | None = None

    @classmethod
    def from_state(cls, state: ExportState) -> "ExportStatusResponse":
        return cls(
            export_id=state.export_id,
            status=state.status,
            progress=ExportProgressResponse.from_domain(state.progress),
            bundle_filename=state.bundle_filename,
            download_url=state.download_url,
            expires_at=state.expires_at,
            warnings=state.warnings,
            error=state.error,
        )


# --- import ------------------------------------------------------------------


class PlanStepResponse(BaseModel):
    index: int
    kind: str
    name: str
    action: str
    destructive: bool = False
    detail: dict = Field(default_factory=dict)
    status: str = "PENDING"
    error: str | None = None


class VariableSpecResponse(BaseModel):
    name: str
    kind: str
    description: str | None = None
    required: bool = False
    default: str | None = None


class ImportPlanOutcome(BaseModel):
    """What the bundle's pod owned, and what the import does with it."""

    sentence: str = Field(description="What it owns, as one sentence.")
    kind: Literal["week", "date"] = Field(
        description="week: a bar held every week. date: a finish line by `due`."
    )
    target: float | None = Field(
        default=None, description="The number its measure is held to, if set."
    )
    unit: str | None = Field(
        default=None, description="'%' for a share; otherwise what it counts."
    )
    due: date | None = Field(default=None, description="The finish line's date.")
    has_measure: bool = Field(
        default=False,
        description=(
            "Whether the bundle carries a measure. It is read as the person "
            "importing when the import applies; one they cannot read is left "
            "off, with a warning, and the rest is still set."
        ),
    )
    action: OutcomePlanAction = Field(
        description=(
            "SET: the pod owns nothing yet, and the import sets this. KEEP: the "
            "pod already owns something else and keeps it; this is not set. "
            "SAME: the pod already owns this (same sentence, kind, target, unit "
            "and due)."
        )
    )

    @classmethod
    def from_domain(cls, outcome: PlannedOutcome) -> "ImportPlanOutcome":
        return cls.model_validate(outcome.model_dump())


class ImportPlanResponse(PlanInstallFields):
    format_version: int
    bundle_name: str | None = None
    steps: list[PlanStepResponse] = Field(default_factory=list)
    variables: list[VariableSpecResponse] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    has_destructive_steps: bool = False
    connectors: list[ConnectorPlan] = Field(
        default_factory=list,
        description=(
            "The bundle's pod connectors, each with the importing org's "
            "installations of its catalog connector, whether one can be "
            "created, and (SHARED) your own accounts you could share. "
            "NEEDS_INSTALLATION and CONFLICT block the apply until resolved; "
            "NEEDS_ACCOUNT imports, waiting for an account."
        ),
    )
    outcome: ImportPlanOutcome | None = Field(
        default=None,
        description=(
            "What the bundle's pod owned (`pod.json -> outcome`) and whether "
            "the import sets it on this pod, which it does only when the pod "
            "owns nothing yet. Null when the bundle's pod owned nothing, when "
            "its block is invalid (said in `warnings`), or for a template "
            "import, whose start sets it."
        ),
    )

    @classmethod
    def from_domain(cls, plan: ImportPlan) -> "ImportPlanResponse":
        return cls(
            format_version=plan.format_version,
            bundle_name=plan.bundle_name,
            **PlanInstallFields.of(plan),
            steps=[
                PlanStepResponse(
                    index=s.index,
                    kind=s.kind.value,
                    name=s.name,
                    action=s.action.value,
                    destructive=s.destructive,
                    detail=s.detail,
                    status=s.status.value,
                    error=s.error,
                )
                for s in plan.steps
            ],
            variables=[
                VariableSpecResponse(
                    name=v.name,
                    kind=v.kind,
                    description=v.description,
                    required=v.required,
                    default=v.default,
                )
                for v in plan.variables
            ],
            warnings=plan.warnings,
            has_destructive_steps=plan.has_destructive_steps,
            connectors=plan.connectors,
            outcome=(
                ImportPlanOutcome.from_domain(plan.outcome)
                if plan.outcome is not None
                else None
            ),
        )


class ImportStartRequest(BaseModel):
    """Body for starting an import."""

    # Unknown fields are refused; the deprecated `account_id` is accepted, and
    # its response says it was ignored, so a stale client is told rather than
    # left believing it chose an account.
    model_config = ConfigDict(extra="forbid")

    kind: BundleSourceKind = Field(
        ...,
        description=(
            "URL (a lemma signed download URL), GITHUB (a public repo), or "
            "TEMPLATE (a template that ships with Lemma, by name)."
        ),
    )
    url: str | None = Field(
        default=None,
        description=(
            "For URL: a lemma bundle download URL (from an export or an upload). "
            "For GITHUB: the repo URL (alternative to owner+repo)."
        ),
    )
    owner: str | None = Field(default=None, description="GITHUB repo owner.")
    repo: str | None = Field(default=None, description="GITHUB repo name.")
    ref: str | None = Field(
        default=None, description="GITHUB branch/tag/sha (optional)."
    )
    path: str | None = Field(
        default=None,
        max_length=BUNDLE_PATH_MAX_LENGTH,
        pattern=BUNDLE_PATH_PATTERN,
        description=(
            "For GITHUB: the folder inside the repository that holds the bundle "
            "(its `pod.json`), e.g. 'install/mail', for a repository that holds "
            "several. Relative, with no leading '/' and no '.' or '..'. The job "
            "fails before planning when the folder is not there "
            "(GITHUB_PATH_NOT_FOUND) or holds no `pod.json` "
            "(GITHUB_PATH_NOT_A_BUNDLE). Omit for the repository itself. Refused "
            "with any other kind."
        ),
    )
    account_id: UUID | None = Field(
        default=None,
        deprecated=True,
        description=(
            "Deprecated and ignored: a private repo is fetched through the "
            "pod's `github` connector, as you."
        ),
    )
    template: str | None = Field(
        default=None,
        pattern=TEMPLATE_NAME_PATTERN,
        description=(
            "For TEMPLATE: the template's name, e.g. 'support'. Required with "
            "TEMPLATE and refused with any other kind."
        ),
    )

    @model_validator(mode="after")
    def _source_fields_match_kind(self) -> "ImportStartRequest":
        """A template is named, never located, so the fields that locate a
        bundle are refused beside it rather than ignored. A folder is a place
        in a repository, so only a GITHUB import takes one."""
        if self.path is not None and self.kind is not BundleSourceKind.GITHUB:
            raise ValueError("path is only accepted with kind=GITHUB.")
        if self.kind is not BundleSourceKind.TEMPLATE:
            if self.template is not None:
                raise ValueError("template is only accepted with kind=TEMPLATE.")
            return self
        if not self.template:
            raise ValueError("template is required with kind=TEMPLATE.")
        if any(
            value is not None
            for value in (self.url, self.owner, self.repo, self.ref, self.account_id)
        ):
            raise ValueError(
                "kind=TEMPLATE takes only template; url, owner, repo, ref and "
                "account_id locate other kinds of bundle."
            )
        return self


class UploadResponse(BaseModel):
    """Result of staging a local .zip: a signed URL to feed the URL-based import."""

    url: str = Field(..., description="Signed lemma download URL (pass as kind=URL).")
    expires_at: datetime


class ApplyImportRequest(BaseModel):
    """Body for applying a planned import."""

    variables: dict[str, str] = Field(
        default_factory=dict,
        description="Resolved values for the plan's ${var} placeholders.",
    )
    confirm_destructive: bool = Field(
        default=False,
        description="Required to proceed when the plan has destructive steps.",
    )
    connectors: dict[str, ConnectorChoice] = Field(
        default_factory=dict,
        description=(
            "Choices for the plan's `connectors`, by slug: which installation "
            "(default: the plan's `auth_config_id`), or to create one, and for a "
            "SHARED connector which of your own accounts to share. Account ids "
            "are never in a bundle; they are chosen here, in your own org."
        ),
    )


class PartialApplyResponse(BaseModel):
    """What a stopped import already wrote to the pod, and how to continue it.

    Apply is not transactional: each step commits in its own unit of work, so an
    import that fails or is cancelled part-way leaves the pod changed and there
    is no rollback. `committed_steps` says which steps landed, but a bare list
    of integers does not tell anyone that the pod was modified at all, nor that
    re-applying resumes instead of duplicating. This does."""

    steps_applied: int = Field(
        ..., description="Plan steps already applied to this pod. Not undone."
    )
    steps_total: int = Field(..., description="Steps in the approved plan.")
    resume_from_step: int | None = Field(
        default=None,
        description=(
            "Index of the first step still to run. Applying this import again "
            "resumes here; steps already applied are not repeated."
        ),
    )
    resumable: bool = Field(
        ...,
        description=(
            "Whether applying this import again continues it. False once the "
            "job reached a status apply no longer accepts, in which case the "
            "pod keeps what was already applied and the rest must be imported "
            "afresh."
        ),
    )

    @classmethod
    def from_state(cls, state: ImportState) -> "PartialApplyResponse | None":
        """``None`` unless the import stopped part-way with the pod modified."""
        if state.status is ImportStatus.COMPLETED or not state.is_terminal:
            return None
        if not state.committed_steps:
            return None
        steps = list(state.plan.steps) if state.plan else []
        # The failed step itself is FAILED, not PENDING, and apply resets it to
        # PENDING on the way back in -- so "still to run" is anything that did
        # not reach DONE or SKIPPED, not `plan.next_pending_step()`.
        remaining = [
            step.index
            for step in steps
            if step.status not in (StepStatus.DONE, StepStatus.SKIPPED)
        ]
        return cls(
            steps_applied=len(state.committed_steps),
            steps_total=len(steps),
            resume_from_step=remaining[0] if remaining else None,
            resumable=state.status is ImportStatus.FAILED,
        )


class ImportStatusResponse(BaseModel):
    """Status of a durable pod import job."""

    import_id: UUID
    pod_id: UUID
    status: ImportStatus
    source_kind: str
    plan: ImportPlanResponse | None = None
    progress: ExportProgressResponse = Field(default_factory=ExportProgressResponse)
    events_url: str
    error: str | None = None
    error_code: str | None = None
    connect_url: str | None = Field(
        default=None,
        description=(
            "Where to connect the GitHub account the pod's `github` connector "
            "needs, when the job failed for want of one."
        ),
    )
    retryable: bool = False
    warnings: list[str] = Field(default_factory=list)
    cancel_requested_at: datetime | None = None
    current_step: int | None = None
    committed_steps: list[int] = Field(default_factory=list)
    partial_apply: PartialApplyResponse | None = Field(
        default=None,
        description=(
            "Set when the import stopped part-way and the pod was already "
            "changed. Null on a clean success, and on a job that changed "
            "nothing."
        ),
    )

    @classmethod
    def from_state(cls, state: ImportState) -> "ImportStatusResponse":
        return cls(
            import_id=state.import_id,
            pod_id=state.pod_id,
            status=state.status,
            source_kind=state.source.kind.value,
            plan=ImportPlanResponse.from_domain(state.plan) if state.plan else None,
            progress=ExportProgressResponse.from_domain(state.progress),
            events_url=(
                f"/pods/{state.pod_id}/bundle/imports/{state.import_id}/events"
            ),
            error=state.error,
            error_code=state.error_code,
            connect_url=state.connect_url,
            retryable=state.retryable,
            warnings=state.warnings,
            cancel_requested_at=state.cancel_requested_at,
            current_step=state.current_step,
            committed_steps=state.committed_steps,
            partial_apply=PartialApplyResponse.from_state(state),
        )


# --- publish -----------------------------------------------------------------


class PublishStartRequest(BaseModel):
    """Body for publishing a pod to GitHub."""

    model_config = ConfigDict(extra="forbid")

    repo_name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description=(
            "GitHub repository to publish into, as `name` or `owner/name`. It "
            "must already exist and be covered by the Lemma app's installation "
            "-- publishing does not create repositories, because a GitHub App "
            "cannot."
        ),
    )
    mode: PublishMode = Field(
        default=PublishMode.CREATE,
        description=(
            "Both modes require the repository to exist -- publishing does not "
            "create one. CREATE refuses a repository Lemma has already "
            "published to (one carrying a publish manifest), so it is what you "
            "use for a repository you just made. UPDATE requires that manifest "
            "and replaces only Lemma-managed files."
        ),
    )
    private: bool = Field(
        default=False,
        description=(
            "Recorded on the job and reported back, but not acted on: the "
            "repository already exists, so its visibility is whatever it was "
            "created with."
        ),
    )
    account_id: UUID | None = Field(
        default=None,
        deprecated=True,
        description=(
            "Deprecated and ignored: the publish runs as the account the pod's "
            "`github` connector resolves to for you."
        ),
    )
    ai_readme: bool = Field(
        default=False, description="Polish the generated README with the system model."
    )

    @field_validator("repo_name")
    @classmethod
    def validate_repo_name(cls, value: str) -> str:
        """`name`, or `owner/name` to publish into an organisation.

        The owner half is new and is what makes an organisation reachable at
        all: publishing used to resolve the connected user's own login and
        nothing else, so a pod could only ever land in a personal namespace.
        """
        import re

        owner, slash, bare = value.rpartition("/")
        if slash and re.fullmatch(r"[A-Za-z0-9_.-]+", owner) is None:
            raise ValueError(
                "Repository owners may contain only letters, numbers, dot, "
                "dash, and underscore."
            )
        if bare in {".", ".."} or re.fullmatch(r"[A-Za-z0-9_.-]+", bare) is None:
            raise ValueError(
                "Repository names may contain only letters, numbers, dot, dash, "
                "and underscore."
            )
        return value


class PublishStatusResponse(BaseModel):
    """Status of a pod publish job (pure Redis read)."""

    publish_id: UUID
    pod_id: UUID
    status: PublishStatus
    repo_name: str
    mode: PublishMode
    private: bool
    # Deprecated, and always null: a publish runs through the pod's `github`
    # connector. Kept because older generated clients read it as required.
    account_id: UUID | None = Field(default=None, deprecated=True)
    repo_url: str | None = None
    progress: ExportProgressResponse = Field(default_factory=ExportProgressResponse)
    events_url: str
    error: str | None = None
    error_code: str | None = None
    connect_url: str | None = Field(
        default=None,
        description=(
            "Where to connect the GitHub account the pod's `github` connector "
            "needs, when the publish failed for want of one."
        ),
    )
    retryable: bool = False
    warnings: list[str] = Field(default_factory=list)

    @classmethod
    def from_state(cls, state: PublishState) -> "PublishStatusResponse":
        return cls(
            publish_id=state.publish_id,
            pod_id=state.pod_id,
            status=state.status,
            repo_name=state.repo_name,
            mode=state.mode,
            private=state.private,
            repo_url=state.repo_url,
            progress=ExportProgressResponse.from_domain(state.progress),
            events_url=f"/pods/{state.pod_id}/bundle/publishes/{state.publish_id}/events",
            error=state.error,
            error_code=state.error_code,
            connect_url=state.connect_url,
            retryable=state.retryable,
            warnings=state.warnings,
        )
