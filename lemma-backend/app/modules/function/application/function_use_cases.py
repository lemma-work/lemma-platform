"""Application/use-case layer for the function sagas.

Each operation (create / update / delete / execute) has its HOME here: one method
that owns the phase sequencing across SHORT units of work + the sandbox execution
engine, so a pooled DB connection is never held across the multi-second sandbox
round-trip. Authorization (``ctx.require``) always runs inside a short UoW whose
session is live; the engine then runs the sandbox with no ctx and no connection.

The same object serves every caller — the API controller (request ctx), the
worker (no ctx; trusts the persisted run), the agent-as-tool path (delegated
workload ctx, built + used inside one live UoW), and the workflow adapter (user
ctx).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.modules.function.application.function_definition_compiler import (
        FunctionDefinitionCompiler,
    )

from app.modules.function.config import revision_settings

from collections.abc import Awaitable, Callable
from datetime import datetime
from uuid import UUID

from fastapi import Request

from app.core.authorization.scope import context_scope, pod_context_scope, uow_scope
from app.core.authorization.service import AuthorizationDataService
from app.core.infrastructure.db.uow_factory import UnitOfWorkFactory
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.function.application.function_revision_use_cases import (
    FunctionRevisionUseCasesMixin,
)
from app.modules.function.domain.entities import (
    FunctionDispatchMode,
    FunctionEntity,
    FunctionRunEntity,
    FunctionStatus,
    FunctionType,
    FunctionUpdateEntity,
    RunAsWorkload,
)
from app.modules.function.domain.errors import (
    FunctionValidationError,
    refuse_stale_revision,
)
from app.modules.function.domain.ports import FunctionExecutionPort
from app.modules.function.domain.types import JsonObject
from app.modules.function.services.contact_execution import resolve_contact_execute
from app.modules.function.services.delayed_runs import delayed_start
from app.modules.function.services.execution_preflight import (
    LegacyFunctionRevisionRequired,
)
from app.modules.function.services.function_service import (
    FunctionService,
    ResolvedExecution,
    parse_python_packages,
)
from app.core.log.log import get_logger


logger = get_logger(__name__)


class FunctionUseCases(FunctionRevisionUseCasesMixin):
    """Owns the function sagas. Built from a uow_factory + a per-phase bound
    service builder + the sandbox execution engine."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        service_builder: Callable[[SqlAlchemyUnitOfWork], FunctionService],
        compiler: FunctionDefinitionCompiler,
        dispatcher: FunctionExecutionPort,
    ):
        self._uow_factory = uow_factory
        self._build = service_builder
        self._compiler = compiler
        self._dispatcher = dispatcher

    # -- Code-bearing create/update assembly (sandbox, no connection) ---------

    async def _apply_code(
        self,
        function: FunctionEntity,
        code: str,
        *,
        user_id: UUID,
    ) -> None:
        """Build and stage one immutable executable revision with no DB connection."""
        if function.id is None:
            raise ValueError("function must be persisted before code is compiled")
        # Fail fast on a bad dependency spec before the heavier schema extraction.
        python_packages = tuple(parse_python_packages(code))
        function.pending_artifact = await self._compiler.build_artifact(
            function,
            code,
            python_packages=python_packages,
        )
        schemas = await self._compiler.extract_schemas(
            function,
            function.pending_artifact,
            user_id=user_id,
        )
        function.input_schema = schemas.input
        function.output_schema = schemas.output
        function.config_schema = schemas.config
        function.revision_hash = function.pending_artifact.revision_hash
        function.code_path = function.pending_artifact.code_path
        # Each upload has its own storage generation. A failed update can leave an
        # unreferenced artifact/source, but it cannot overwrite the code belonging
        # to the still-active database revision.
        await self._compiler.write_code(function.id, function.code_path, code)
        function.status = FunctionStatus.READY

    async def _backfill_legacy_revision(self, function: FunctionEntity) -> None:
        """Compile and atomically activate a pre-artifact function definition."""
        if function.id is None or function.code_path is None:
            raise FunctionValidationError(
                "Function has no source available for revision migration"
            )
        legacy_code_path = function.code_path
        code = await self._compiler.read_code(function.id, legacy_code_path)
        artifact = await self._compiler.build_artifact(
            function,
            code,
            python_packages=tuple(parse_python_packages(code)),
        )
        revision_code_path = artifact.code_path
        await self._compiler.write_code(function.id, revision_code_path, code)

        async with uow_scope(self._uow_factory) as uow:
            activated = await self._build(uow).activate_revision_if_missing(
                function.id,
                expected_code_path=legacy_code_path,
                revision_hash=artifact.revision_hash,
                code_path=revision_code_path,
            )
            if activated is not None and activated.code_path == revision_code_path:
                activated.pending_artifact = artifact
                await self._build(uow).persist_create(activated)
        if activated is None or activated.revision_hash is None:
            raise FunctionValidationError(
                "Function revision migration did not activate an executable revision"
            )
        logger.info(
            "function.use_cases.legacy_revision_backfilled",
            function_id=str(function.id),
            pod_id=str(function.pod_id),
            revision_hash=activated.revision_hash,
        )

    async def _resolve_with_revision_backfill(
        self,
        resolve_once: Callable[[], Awaitable[ResolvedExecution]],
    ) -> ResolvedExecution:
        try:
            return await resolve_once()
        except LegacyFunctionRevisionRequired as required:
            await self._backfill_legacy_revision(required.function)
        try:
            return await resolve_once()
        except LegacyFunctionRevisionRequired as exc:
            raise FunctionValidationError(
                "Function revision migration did not activate an executable revision"
            ) from exc

    # -- API-path operations (request ctx) ------------------------------------

    async def create_function(
        self,
        *,
        pod_id: UUID,
        entity: FunctionEntity,
        user_id: UUID,
        code: str | None,
        request: Request,
    ) -> FunctionEntity:
        async with pod_context_scope(
            self._uow_factory, request=request, user_id=user_id, pod_id=pod_id
        ) as scope:
            created = await self._build(scope.uow).resolve_create(
                entity, user_id, ctx=scope.ctx
            )
        if not code:
            return created

        # Sandbox phase — no pooled connection held.
        await self._apply_code(
            created,
            code,
            user_id=user_id,
        )

        async with pod_context_scope(
            self._uow_factory, request=request, user_id=user_id, pod_id=pod_id
        ) as scope2:
            service = self._build(scope2.uow)
            await service.persist_create(created)
            refreshed = await service.get_function_by_name(
                pod_id,
                created.name,
                user_id,
                raise_not_found=True,
                include_code=False,
                ctx=scope2.ctx,
            )
        await self._compiler.discard_unused_artifact(created)
        return refreshed or created

    async def update_function(
        self,
        *,
        pod_id: UUID,
        name: str,
        update_entity: FunctionUpdateEntity,
        user_id: UUID,
        request: Request,
    ) -> FunctionEntity:
        async with pod_context_scope(
            self._uow_factory, request=request, user_id=user_id, pod_id=pod_id
        ) as scope:
            plan = await self._build(scope.uow).resolve_update(
                pod_id, name, update_entity, user_id, ctx=scope.ctx
            )
        expected = update_entity.expected_revision_hash
        refuse_stale_revision(plan.function.name, plan.function.revision_hash, expected)

        # Sandbox phase — no connection held.
        if plan.code is not None:
            await self._apply_code(
                plan.function,
                plan.code,
                user_id=user_id,
            )

        async with pod_context_scope(
            self._uow_factory, request=request, user_id=user_id, pod_id=pod_id
        ) as scope2:
            service = self._build(scope2.uow)
            if expected is not None and plan.function.id is not None:
                # Again, locked: another save may have landed during the build.
                live = await service.repository.get_for_update(plan.function.id)
                if live is not None:
                    refuse_stale_revision(live.name, live.revision_hash, expected)
            refreshed = await service.persist_update(
                plan, pod_id=pod_id, name=name, ctx=scope2.ctx
            )
        await self._compiler.discard_unused_artifact(plan.function)
        # Icon cleanup is a storage call — run it with no connection held.
        await service.delete_old_icon(plan.old_icon_url, refreshed.icon_url)
        if plan.code is not None:
            # A code save is when this function's storage grows by an artifact,
            # so it is when surplus revisions are worth removing. Best-effort:
            # the new revision is already live, and the daily sweep retries.
            await self._prune_revisions_quietly(refreshed)
        return refreshed

    async def _prune_revisions_quietly(self, function: FunctionEntity) -> None:

        if not revision_settings.function_revision_retention_enabled:
            return

        from app.modules.function.services.function_revision_retention import (
            PRUNE_FAILURES,
            FunctionRevisionRetention,
        )

        if function.id is None:
            return
        try:
            async with uow_scope(self._uow_factory) as uow:
                service = self._build(uow)
                retention = FunctionRevisionRetention(
                    service.repository, service.storage_factory
                )
                prune_plan = await retention.plan(function)
            # Storage deletes hold no pooled connection.
            await retention.execute(prune_plan)
            async with self._uow_factory() as completed_uow:
                await self._build(completed_uow).repository.mark_revisions_purged(
                    prune_plan.version_ids
                )
                await completed_uow.commit()
        except PRUNE_FAILURES:
            logger.warning(
                "function.use_cases.revision_retention.degraded",
                function_id=str(function.id),
                exc_info=True,
            )

    async def upsert_function_for_import(
        self,
        *,
        entity: FunctionEntity,
        update_entity: FunctionUpdateEntity,
        code: str | None,
        user_id: UUID,
    ) -> FunctionEntity:
        """Idempotently apply one bundle function without spanning external I/O.

        Unlike the HTTP methods this has no request object, so it builds the
        importing user's authorization context in each short UoW. Schema
        extraction and artifact construction happen between those UoWs.
        """
        result = await self._import_function(
            entity=entity, update_entity=update_entity, code=code, user_id=user_id
        )
        assert result is not None, "an upsert always writes"
        return result

    async def create_function_for_import(
        self, *, entity: FunctionEntity, code: str | None, user_id: UUID
    ) -> FunctionEntity | None:
        """Create one bundle function, or return ``None`` when the pod already
        has one of this name, which is left exactly as it is.

        A bundle import keeps what a pod has. Deciding that here, in the unit
        of work that resolves the create, leaves no gap between finding the
        name free and writing to it, as a lookup made beforehand would."""
        return await self._import_function(
            entity=entity, update_entity=None, code=code, user_id=user_id
        )

    async def _import_function(
        self,
        *,
        entity: FunctionEntity,
        update_entity: FunctionUpdateEntity | None,
        code: str | None,
        user_id: UUID,
    ) -> FunctionEntity | None:
        """The import saga; with no ``update_entity`` it only ever creates."""
        pod_id = entity.pod_id
        async with uow_scope(self._uow_factory) as uow:
            auth_ctx = await AuthorizationDataService(uow.session).build_user_context(
                user_id=user_id, pod_id=pod_id
            )
            async with context_scope(auth_ctx):
                service = self._build(uow)
                existing = await service.get_function_by_name(
                    pod_id,
                    entity.name,
                    user_id,
                    raise_not_found=False,
                    include_code=False,
                    ctx=auth_ctx,
                )
                if existing is None:
                    created = await service.resolve_create(
                        entity, user_id, ctx=auth_ctx
                    )
                    operation = "create"
                    plan = None
                elif update_entity is None:
                    return None
                else:
                    plan = await service.resolve_update(
                        pod_id,
                        entity.name,
                        update_entity,
                        user_id,
                        ctx=auth_ctx,
                    )
                    created = None
                    operation = "update"

        if operation == "create":
            assert created is not None
            if code is None:
                return created
            await self._apply_code(
                created,
                code,
                user_id=user_id,
            )
        else:
            assert plan is not None
            if plan.code is not None:
                await self._apply_code(
                    plan.function,
                    plan.code,
                    user_id=user_id,
                )

        async with uow_scope(self._uow_factory) as uow:
            auth_ctx = await AuthorizationDataService(uow.session).build_user_context(
                user_id=user_id, pod_id=pod_id
            )
            async with context_scope(auth_ctx):
                service = self._build(uow)
                if operation == "create":
                    assert created is not None
                    await service.persist_create(created)
                    refreshed = await service.get_function_by_name(
                        pod_id,
                        created.name,
                        user_id,
                        raise_not_found=True,
                        include_code=False,
                        ctx=auth_ctx,
                    )
                    result = refreshed or created
                    old_icon_url = None
                else:
                    assert plan is not None
                    result = await service.persist_update(
                        plan,
                        pod_id=pod_id,
                        name=entity.name,
                        ctx=auth_ctx,
                    )
                    old_icon_url = plan.old_icon_url

        compiled = created if operation == "create" else plan.function
        if compiled is not None:
            await self._compiler.discard_unused_artifact(compiled)
        await self._prune_revisions_quietly(result)
        await service.delete_old_icon(old_icon_url, result.icon_url)
        return result

    async def delete_function(
        self, *, pod_id: UUID, name: str, user_id: UUID, request: Request
    ) -> None:
        async with pod_context_scope(
            self._uow_factory, request=request, user_id=user_id, pod_id=pod_id
        ) as scope:
            service = self._build(scope.uow)
            function = await service.resolve_delete(
                pod_id, name, user_id, ctx=scope.ctx
            )
        # Icon and artifact cleanup are storage calls — no connection held. The
        # function's rows (and its revision history) are already gone, so this is
        # the last chance anything can find these objects; failing to run it
        # orphans them permanently.
        await service.delete_icon(function.icon_url)
        if function.id is not None:
            await self._build_revisions(scope.uow).cleanup_function_storage(function.id)

    async def delete_function_for_import(
        self, *, pod_id: UUID, name: str, user_id: UUID
    ) -> None:
        """:meth:`delete_function` for a bundle upgrade or uninstall, which has
        no request: the person's context is built in the unit of work, as
        :meth:`_import_function` builds it."""
        async with uow_scope(self._uow_factory) as uow:
            auth_ctx = await AuthorizationDataService(uow.session).build_user_context(
                user_id=user_id, pod_id=pod_id
            )
            async with context_scope(auth_ctx):
                service = self._build(uow)
                function = await service.resolve_delete(
                    pod_id, name, user_id, ctx=auth_ctx
                )
        await service.delete_icon(function.icon_url)
        if function.id is not None:
            await self._build_revisions(uow).cleanup_function_storage(function.id)

    async def execute_function(
        self,
        *,
        pod_id: UUID,
        name: str,
        input_data: JsonObject,
        user_id: UUID,
        user_email: str | None,
        request: Request,
        run_as_workload: RunAsWorkload | None = None,
        revision_ref: str | None = None,
        wait: bool = True,
        run_at: datetime | None = None,
    ) -> FunctionRunEntity:
        """Run a function for a member.

        ``wait=False`` queues the run -- an API function as a JOB would be, with
        the same execution budget -- and returns it still PENDING, so a caller
        whose connection cannot outlive the run does not lose it. ``run_at``
        (with ``wait=False``) queues it to start then: ``services.delayed_runs``.
        """

        async def resolve_once() -> ResolvedExecution:
            async with pod_context_scope(
                self._uow_factory, request=request, user_id=user_id, pod_id=pod_id
            ) as scope:
                delayed = run_at and await delayed_start(scope.uow, pod_id, run_at)
                return await self._build(scope.uow).resolve_execute(
                    pod_id,
                    name,
                    input_data,
                    user_id,
                    user_email,
                    ctx=scope.ctx,
                    revision_ref=revision_ref,
                    dispatch_mode=(None if wait else FunctionDispatchMode.ASYNCHRONOUS),
                    delayed=delayed,
                )

        resolved = await self._resolve_with_revision_backfill(resolve_once)
        if not wait:
            # Written with its `function.run` item; the worker starts it.
            return resolved.run
        return await self._run_resolved(
            resolved, user_email=user_email, run_as_workload=run_as_workload
        )

    # -- Agent-as-tool path (delegated workload ctx) --------------------------

    async def execute_function_as_workload(
        self,
        *,
        pod_id: UUID,
        name: str,
        input_data: JsonObject,
        user_id: UUID,
        principal_type: str,
        principal_id: UUID,
        delegation_scope,
        delegation_actor_name: str | None,
        run_as_workload: RunAsWorkload | None = None,
        is_default_pod_agent: bool = False,
    ) -> FunctionRunEntity:
        async def resolve_once() -> ResolvedExecution:
            # Build the delegated ctx AND resolve inside one live UoW, so
            # ctx.require's resource hydration never touches a closed session.
            async with uow_scope(self._uow_factory) as uow:
                auth_ctx = await AuthorizationDataService(
                    uow.session
                ).build_delegated_workload_context(
                    user_id=user_id,
                    principal_type=principal_type,
                    principal_id=principal_id,
                    pod_id=pod_id,
                    delegation_scope=delegation_scope,
                    delegation_actor_name=delegation_actor_name,
                    is_default_pod_agent=is_default_pod_agent,
                )
                async with context_scope(auth_ctx):
                    return await self._build(uow).resolve_execute(
                        pod_id, name, input_data, user_id, None, ctx=auth_ctx
                    )

        resolved = await self._resolve_with_revision_backfill(resolve_once)
        return await self._run_resolved(
            resolved, user_email=None, run_as_workload=run_as_workload
        )

    async def cancel_function_run(self, run_id: UUID) -> None:
        """Cancel a dispatched run. Used when a workflow run that was waiting on
        it is cancelled, so the sandbox stops work nobody is waiting for."""
        await self._dispatcher.cancel(run_id)

    async def dispatch_function_for_contact(
        self,
        *,
        pod_id: UUID,
        name: str,
        input_data: JsonObject,
        contact_id: UUID | None,
        contact: JsonObject | None,
    ) -> FunctionRunEntity:
        """Create + enqueue a run for a contact, acting for no member."""

        async def resolve_once() -> ResolvedExecution:
            async with uow_scope(self._uow_factory) as uow:
                return await resolve_contact_execute(
                    self._build(uow),
                    pod_id=pod_id,
                    name=name,
                    input_data=input_data,
                    contact_id=contact_id,
                    contact=contact,
                )

        resolved = await self._resolve_with_revision_backfill(resolve_once)
        return resolved.run

    # -- Shared dispatch ------------------------------------------------------

    async def _run_resolved(
        self,
        resolved,
        *,
        user_email: str | None,
        run_as_workload: RunAsWorkload | None = None,
    ) -> FunctionRunEntity:
        function, run = resolved.function, resolved.run
        # A JOB run was written with the `function.run` item that starts it,
        # in the transaction above; the worker takes it from there.
        if function.type == FunctionType.JOB:
            return run
        del function, user_email, run_as_workload
        return await self._dispatcher.execute(
            run.id,
            mode=FunctionDispatchMode.SYNCHRONOUS,
        )
