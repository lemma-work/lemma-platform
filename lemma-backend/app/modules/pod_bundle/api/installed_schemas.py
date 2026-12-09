"""Request and response shapes for the bundles a pod has installed."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.pod_bundle.application.installed_use_cases import (
    PartToRecord,
    PartView,
    RemovalStep,
    UninstallOutcome,
)
from app.modules.pod_bundle.domain.install_parts import PartOrigin
from app.modules.pod_bundle.domain.state import StepKind
from app.modules.pod_bundle.infrastructure.install_store import InstallRow, PartRow

#: The part kinds an install records (``lemma_pod_bundle.installs``).
InstalledPartKind = Literal[
    "TABLE", "FUNCTION", "AGENT", "WORKFLOW", "SCHEDULE", "APP", "SURFACE"
]
PartOriginValue = Literal["created", "adopted"]

#: Bounds one request; a bundle past it records in several calls.
MAX_PARTS_PER_RECORD = 2000


class InstalledPartResponse(BaseModel):
    kind: InstalledPartKind
    name: str
    resource_id: UUID | None = None
    origin: PartOriginValue = Field(
        description=(
            "created: the bundle made this part or wrote its content. adopted: "
            "it was already in the pod and the bundle left it as it was."
        )
    )
    content_hash: str | None = Field(
        default=None,
        description=(
            "The part's fingerprint when it was recorded. A part whose "
            "fingerprint has changed since was edited, and an upgrade or "
            "uninstall keeps it."
        ),
    )
    created_at: datetime
    present: bool | None = Field(
        default=None,
        description="Whether the pod still has the part. Null in a parts listing "
        "that did not check.",
    )
    edited: bool | None = Field(
        default=None,
        description=(
            "Whether the part's fingerprint now differs from the recorded one "
            "(somebody changed it since), or the part of that name is another "
            "one, made again after the install. An upgrade keeps an edited part "
            "as it is "
            "rather than rewriting it. Null when the pod no longer has it."
        ),
    )

    @classmethod
    def from_view(cls, view: PartView) -> InstalledPartResponse:
        return cls.from_row(view.row).model_copy(
            update={"present": view.present, "edited": view.edited}
        )

    @classmethod
    def from_row(cls, row: PartRow) -> InstalledPartResponse:
        part = row.part
        return cls.model_validate(
            {
                "kind": part.kind.value,
                "name": part.name,
                "resource_id": part.resource_id,
                "origin": part.origin.value,
                "content_hash": part.content_hash,
                "created_at": row.created_at,
            }
        )


class InstalledBundleResponse(BaseModel):
    bundle_key: str = Field(
        description="The bundle's pod.json name as a slug: what it is installed as."
    )
    version: str | None = None
    digest: str | None = None
    installed_by: UUID | None = None
    created_at: datetime
    updated_at: datetime
    part_count: int
    parts: list[InstalledPartResponse] = Field(
        default_factory=list, description="Empty in a listing."
    )

    @classmethod
    def from_rows(
        cls, install: InstallRow, parts: list[PartView] | None = None
    ) -> InstalledBundleResponse:
        return cls(
            bundle_key=install.bundle_key,
            version=install.version,
            digest=install.digest,
            installed_by=install.installed_by,
            created_at=install.created_at,
            updated_at=install.updated_at,
            part_count=install.part_count,
            parts=[InstalledPartResponse.from_view(view) for view in parts or []],
        )


class InstalledBundleListResponse(BaseModel):
    items: list[InstalledBundleResponse] = Field(default_factory=list)


class PartToRecordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: InstalledPartKind
    name: str = Field(min_length=1, max_length=255)
    origin: PartOriginValue

    def to_domain(self) -> PartToRecord:
        return PartToRecord(
            kind=StepKind(self.kind), name=self.name, origin=PartOrigin(self.origin)
        )


class PartToForgetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: InstalledPartKind
    name: str = Field(min_length=1, max_length=255)

    def to_domain(self) -> tuple[StepKind, str]:
        return StepKind(self.kind), self.name


class RecordInstallPartsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str | None = Field(default=None, max_length=64)
    digest: str | None = Field(default=None, max_length=128)
    parts: list[PartToRecordRequest] = Field(
        default_factory=list, max_length=MAX_PARTS_PER_RECORD
    )
    forget: list[PartToForgetRequest] = Field(
        default_factory=list,
        max_length=MAX_PARTS_PER_RECORD,
        description=(
            "Parts no longer the bundle's -- removed, or a table detached, by an "
            "upgrade done outside the server's import. Their records go, so a "
            "later uninstall does not act on them and no other bundle's part of "
            "the same name is counted as held by this one. A part not recorded "
            "is ignored."
        ),
    )


class ClaimInstallPartsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parts: list[PartToForgetRequest] = Field(
        default_factory=list,
        max_length=MAX_PARTS_PER_RECORD,
        description="The parts to claim, by kind and name.",
    )
    all_adopted: bool = Field(
        default=False,
        description=(
            "Claim every part the install records as adopted, instead of "
            "naming them in `parts`."
        ),
    )

    @model_validator(mode="after")
    def _one_way_of_naming(self) -> ClaimInstallPartsRequest:
        if self.all_adopted == bool(self.parts):
            raise ValueError("name the parts to claim, or set all_adopted; not both")
        return self


class UninstallBundleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    drop_data: bool = Field(
        default=False,
        description=(
            "Delete the bundle's tables and their rows. Without it a table is "
            "kept with its rows and detached from the bundle."
        ),
    )
    dry_run: bool = Field(
        default=False, description="Plan only: say what would happen, change nothing."
    )


class UninstallStepResponse(BaseModel):
    kind: InstalledPartKind
    name: str
    action: Literal["DELETE", "DETACH", "KEEP"]
    reason: str
    status: Literal["PLANNED", "DONE", "KEPT", "FAILED"] = Field(
        description=(
            "PLANNED on a dry run. KEPT: a part planned for deletion that was "
            "changed (or made again under the same name) after the plan was "
            "made, so it was left as it is; `error` says so."
        )
    )
    error: str | None = None

    @classmethod
    def from_step(cls, step: RemovalStep) -> UninstallStepResponse:
        return cls.model_validate(
            {
                "kind": step.removal.kind.value,
                "name": step.removal.name,
                "action": step.removal.action.value,
                "reason": step.removal.reason,
                "status": step.status,
                "error": step.error,
            }
        )


class UninstallBundleResponse(BaseModel):
    bundle_key: str
    dry_run: bool
    completed: bool = Field(
        description=(
            "Every step landed and the install record is gone. False on a dry "
            "run, and when a step failed: the steps before it are done and no "
            "longer recorded, so asking again continues."
        )
    )
    steps: list[UninstallStepResponse] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @classmethod
    def from_outcome(cls, outcome: UninstallOutcome) -> UninstallBundleResponse:
        return cls(
            bundle_key=outcome.bundle_key,
            dry_run=outcome.dry_run,
            completed=outcome.completed,
            steps=[UninstallStepResponse.from_step(step) for step in outcome.steps],
            warnings=outcome.warnings,
        )
