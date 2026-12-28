"""The database half of rebuilding a revision for another runtime.

Each method is one short unit of work: the rebuild between them runs uv and
writes object storage, and no pooled connection is held across that.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, update

from app.core.infrastructure.db.uow_factory import UnitOfWorkFactory
from app.modules.function.domain.entities import (
    FunctionArtifact,
    FunctionExecutionDispatch,
    FunctionRunEntity,
    FunctionRunStatus,
)
from app.modules.function.infrastructure.execution_repository import (
    FunctionExecutionRepository,
)
from app.modules.function.infrastructure.models import FunctionRunModel
from app.modules.function.infrastructure.repositories import FunctionRepository
from app.modules.function.infrastructure.run_repository import FunctionRunRepository


class RevisionRetargetStore:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    async def current_revision(self, function_id: UUID) -> tuple[str, str] | None:
        """``(revision_hash, code_path)`` of the function's live revision."""
        async with self._uow_factory() as uow:
            function = await FunctionRepository(uow).get(function_id)
        if function is None or function.revision_hash is None:
            return None
        if function.code_path is None:
            return None
        return function.revision_hash, function.code_path

    async def artifact_generation(
        self, function_id: UUID, revision_hash: str
    ) -> UUID | None:
        async with self._uow_factory() as uow:
            return await FunctionExecutionRepository(uow).artifact_generation(
                function_id, revision_hash
            )

    async def replace_current_revision(
        self,
        function_id: UUID,
        *,
        stale_hash: str,
        artifact: FunctionArtifact,
    ) -> bool:
        """Make ``artifact`` the live revision if ``stale_hash`` still is.

        A save that landed during the rebuild wins: the row is locked and
        compared, as a save compares its If-Match, and nothing is written.
        Schemas are kept -- the source is the same, and so is what it declares.
        """
        from app.modules.function.services.function_revision_service import (
            FunctionRevisionService,
        )

        async with self._uow_factory() as uow:
            repository = FunctionRepository(uow)
            live = await repository.get_for_update(function_id)
            if live is None or live.revision_hash != stale_hash:
                return False
            live.revision_hash = artifact.revision_hash
            live.code_path = artifact.code_path
            live.pending_artifact = artifact
            await FunctionRevisionService(repository).record(live)
            await repository.update(live)
        return True

    async def rebind_pending_run(
        self,
        dispatch: FunctionExecutionDispatch,
        *,
        revision_hash: str,
        start_by: datetime,
    ) -> FunctionExecutionDispatch | FunctionRunEntity | None:
        """Point a run that has not started at the rebuilt revision.

        Only while it is PENDING on the revision it was dispatched with, so a
        run that started meanwhile is never changed under its runtime. Its
        start deadline is moved to ``start_by`` if that is later: the time the
        rebuild took was not the run's to lose.
        """
        async with self._uow_factory() as uow:
            await uow.session.execute(
                update(FunctionRunModel)
                .where(
                    FunctionRunModel.id == dispatch.run_id,
                    FunctionRunModel.status == FunctionRunStatus.PENDING,
                    FunctionRunModel.revision_hash == dispatch.revision_hash,
                )
                .values(
                    revision_hash=revision_hash,
                    deadline_at=func.greatest(FunctionRunModel.deadline_at, start_by),
                )
            )
            return await FunctionExecutionRepository(uow).resolve_dispatch(
                dispatch.run_id, mode=dispatch.mode
            )

    async def fail_unstarted(self, run_id: UUID, *, error: str) -> FunctionRunEntity:
        async with self._uow_factory() as uow:
            failed = await FunctionExecutionRepository(uow).fail_unfinished(
                run_id, error=error
            )
            if failed is not None:
                return failed
            run = await FunctionRunRepository(uow).get_run(run_id)
        if run is None:
            raise LookupError(f"function run {run_id} does not exist")
        return run
