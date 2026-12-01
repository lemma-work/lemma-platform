"""Removing a part a bundle installed, through the part's own module.

As the person, never round them: each module's delete asks its own
authorizer, so an uninstall removes only what the person could remove by hand.
Self-scoped, like the function step runner: a function's delete ends with
storage calls that must hold no pooled connection.

A remover also reads a part's fingerprint now, on its own short unit of work,
so a caller can check -- right before it removes -- that the part is still the
one its plan was made for.
"""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from app.core.authorization.scope import context_scope, uow_scope
from app.core.authorization.service import AuthorizationDataService
from app.core.infrastructure.db.uow_factory import UnitOfWorkFactory
from app.modules.pod_bundle.domain.errors import StepNotApplicableError
from app.modules.pod_bundle.domain.install_parts import REMOVABLE_KINDS
from app.modules.pod_bundle.domain.state import StepKind
from app.modules.pod_bundle.infrastructure.part_fingerprints import (
    Fingerprint,
    ServicePartFingerprints,
)


class PartRemover(Protocol):
    async def current(self, kind: StepKind, name: str) -> Fingerprint | None: ...

    async def remove(self, kind: StepKind, name: str) -> None: ...


class ServicePartRemover:
    """Production :class:`PartRemover`, one short unit of work per part."""

    def __init__(self, *, uow_factory: UnitOfWorkFactory, pod_id: UUID, user_id: UUID):
        self._uow_factory = uow_factory
        self._pod_id = pod_id
        self._user_id = user_id

    async def current(self, kind: StepKind, name: str) -> Fingerprint | None:
        async with uow_scope(self._uow_factory) as uow:
            ctx = await AuthorizationDataService(uow.session).build_user_context(
                user_id=self._user_id, pod_id=self._pod_id
            )
            async with context_scope(ctx):
                return await ServicePartFingerprints(
                    uow=uow, ctx=ctx, pod_id=self._pod_id, user_id=self._user_id
                ).current(kind, name)

    async def remove(self, kind: StepKind, name: str) -> None:
        if kind not in REMOVABLE_KINDS:
            raise StepNotApplicableError(
                f"A {kind.value.lower()} is not removed with its bundle."
            )
        if kind is StepKind.FUNCTION:
            from app.modules.pod_bundle.infrastructure.function_builder import (
                function_use_cases,
            )

            await function_use_cases(self._uow_factory).delete_function_for_import(
                pod_id=self._pod_id, name=name, user_id=self._user_id
            )
            return
        async with uow_scope(self._uow_factory) as uow:
            ctx = await AuthorizationDataService(uow.session).build_user_context(
                user_id=self._user_id, pod_id=self._pod_id
            )
            async with context_scope(ctx):
                if kind is StepKind.TABLE:
                    from app.modules.datastore.contracts.provisioning import (
                        delete_table,
                    )

                    await delete_table(uow, pod_id=self._pod_id, name=name, ctx=ctx)
                elif kind is StepKind.AGENT:
                    from app.modules.agent.contracts.provisioning import delete_agent

                    await delete_agent(
                        uow,
                        pod_id=self._pod_id,
                        name=name,
                        user_id=self._user_id,
                        ctx=ctx,
                    )
                else:
                    from app.modules.workflow.contracts.provisioning import (
                        delete_workflow,
                    )

                    await delete_workflow(
                        uow,
                        pod_id=self._pod_id,
                        name=name,
                        user_id=self._user_id,
                        ctx=ctx,
                    )
                await uow.commit()


__all__ = ["PartRemover", "ServicePartRemover"]
