"""What an import plan says about the bundle's install: upgrade or not."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.modules.pod_bundle.domain.state import ImportPlan


class PlanInstallFields(BaseModel):
    bundle_key: str | None = Field(
        default=None,
        description=(
            "What this bundle is installed as (its pod.json name as a slug); "
            "null when it has no name, and the install is not recorded."
        ),
    )
    upgrade: bool = Field(
        default=False,
        description=(
            "The pod already has this bundle installed. Functions and agents it "
            "made that nobody has changed since are planned UPDATE (code "
            "included), and parts the new version dropped are planned DELETE; "
            "a dropped table is deleted only when applied with "
            "confirm_destructive=true, and otherwise kept and detached."
        ),
    )
    not_updated: list[str] = Field(
        default_factory=list,
        description=(
            "KIND:name of every part the plan keeps exactly as the pod has it: "
            "already here, and not this bundle's to rewrite."
        ),
    )

    @staticmethod
    def of(plan: ImportPlan) -> dict[str, object]:
        return {
            "bundle_key": plan.bundle_key,
            "upgrade": plan.upgrade,
            "not_updated": plan.not_updated,
        }
