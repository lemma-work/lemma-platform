"""Self-scoped function bundle step runner.

Function compilation uses the sandbox runtime and object storage, so it must never run
inside the apply loop's shared database unit of work.

A function the pod already has is kept as it is: its code, schema and access
stay the pod's. The plan keeps one it saw (``kept_parts``); here the function
module creates only (``create_function_for_import``), deciding in the unit of
work that resolves the create, and one found there is the import's own or kept.
A function is written in the saga's last unit of work, so one that exists is
whole.

An upgrade's UPDATE step is the exception: planned only for a function the
install made and nobody has changed since (``install_planning``), it rewrites
the function from the new bundle, code included, through the same saga.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import UUID

from lemma_pod_bundle import load_resource_payload

from app.modules.function.contracts import (
    FunctionEntity,
    FunctionType,
    FunctionUpdateEntity,
)
from app.modules.pod_bundle.domain.state import StepAction, StepKind
from app.modules.pod_bundle.infrastructure.applier import _substitute
from app.modules.pod_bundle.infrastructure.kept_parts import CreatedParts


def function_use_cases(uow_factory: Any) -> Any:
    """The function module's sagas: the one way into them from this module,
    for the step runner and for an upgrade's or uninstall's removals."""
    from app.modules.function.api.dependencies import build_function_use_cases

    return build_function_use_cases(uow_factory)


class FunctionStepRunner:
    """Apply one function through the canonical short-UoW function saga."""

    def __init__(self, *, uow_factory: Any, use_cases: Any | None = None) -> None:
        self._uow_factory = uow_factory
        self._use_cases = use_cases or function_use_cases(uow_factory)

    async def run(
        self,
        step: Any,
        *,
        pod_id: UUID,
        user_id: UUID,
        bundle_root: Path,
        replacements: dict[str, str],
        created: CreatedParts | None = None,
        resumed: bool = False,
    ) -> None:
        created = created or CreatedParts()
        resource_dir = bundle_root / "functions" / step.name
        payload = _substitute(
            load_resource_payload(
                resource_dir,
                step.name,
                resource_type="functions",
            ),
            replacements,
        )
        code_value = payload.get("code")
        code = code_value if isinstance(code_value, str) else None
        function_type = FunctionType(str(payload.get("type") or FunctionType.API.value))
        # Absent means offered to the assistant: what every function was before
        # the field, and what an export leaves out.
        assistant_invoke = payload.get("assistant_invoke")
        entity = FunctionEntity(
            pod_id=pod_id,
            user_id=user_id,
            name=step.name,
            description=payload.get("description"),
            icon_url=payload.get("icon_url"),
            config=payload.get("config"),
            type=function_type,
            visibility=payload.get("visibility") or "POD",
            assistant_invoke=assistant_invoke is not False,
        )
        if step.action is StepAction.UPDATE:
            await self._use_cases.upsert_function_for_import(
                entity=entity,
                update_entity=FunctionUpdateEntity(
                    description=entity.description,
                    icon_url=entity.icon_url,
                    code=code,
                    config=entity.config,
                    type=entity.type,
                    visibility=entity.visibility,
                    assistant_invoke=entity.assistant_invoke,
                ),
                code=code,
                user_id=user_id,
            )
            # The install's own: its deferred grants step rewrites its access.
            created.add(StepKind.FUNCTION, step.name)
            return
        made = await self._use_cases.create_function_for_import(
            entity=entity, code=code, user_id=user_id
        )
        if made is None:
            created.claim(step, resumed=resumed)
            return
        created.add(StepKind.FUNCTION, step.name)

        # Grants are NOT applied here. They are a deferred FUNCTION_GRANTS plan
        # step (see plan_builder / applier._apply_function_grants) so a function
        # granted a folder, an app, or another function that this same bundle
        # creates resolves those names after they exist — this step runs before
        # agents, apps, and files.
