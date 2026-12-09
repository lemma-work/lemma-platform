"""A pod part's fingerprint now, read through the part's own module.

Computed by the server from what the pod holds, whichever path recorded the
part -- this import or the CLI's -- so "unchanged since install" compares two
readings of the same thing rather than a bundle file with a database row.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Protocol
from uuid import UUID

from pydantic import BaseModel

from app.core.authorization.context import Context
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.pod_bundle.domain.install_parts import content_hash
from app.modules.pod_bundle.domain.state import StepKind

if TYPE_CHECKING:
    from app.modules.apps.contracts import AppEntity


@dataclass(frozen=True)
class Fingerprint:
    resource_id: UUID | None
    content_hash: str
    #: An app's: the digest of the source it serves (``app_source``), which an
    #: upgrade sets beside its bundle's to tell whether there is a new version.
    source_digest: str | None = None


class PartFingerprints(Protocol):
    """A part's id and fingerprint, or ``None`` when the pod lacks it."""

    async def current(self, kind: StepKind, name: str) -> Fingerprint | None: ...


def _of(
    model: BaseModel | None, *, fields: set[str] | None = None
) -> Fingerprint | None:
    if model is None:
        return None
    dumped = model.model_dump(mode="json", include=fields)
    resource_id = getattr(model, "id", None)
    return Fingerprint(
        resource_id=resource_id if isinstance(resource_id, UUID) else None,
        content_hash=content_hash(dumped),
    )


def app_fingerprint(app: AppEntity | None) -> Fingerprint | None:
    """An app's fingerprint: of its row, whose source path and release change
    with every deploy, so any deploy since the install reads as an edit; and
    the digest of the source it serves."""
    from app.modules.apps.contracts.provisioning import deployed_source_digest

    found = _of(app)
    if app is None or found is None:
        return None
    return replace(found, source_digest=deployed_source_digest(app))


#: What a function is, for its fingerprint: its revision carries its code.
_FUNCTION_FIELDS = {
    "revision_hash",
    "description",
    "config",
    "type",
    "visibility",
    "assistant_invoke",
}

#: What a table is: its shape and who may read its rows -- row-level security,
#: visibility and contact ownership. Not its rows: a table holds rows people
#: wrote, so removing one drops it only when the person asks for its data to
#: go too (``plan_removal``), edited or not.
_TABLE_FIELDS = {
    "primary_key_column",
    "columns",
    "enable_rls",
    "visibility",
    "contact_owned",
    "contact_columns",
}


class ServicePartFingerprints:
    """Production :class:`PartFingerprints`, as the person, on a short UoW."""

    def __init__(
        self, *, uow: SqlAlchemyUnitOfWork, ctx: Context, pod_id: UUID, user_id: UUID
    ):
        self._uow = uow
        self._ctx = ctx
        self._pod_id = pod_id
        self._user_id = user_id

    async def current(self, kind: StepKind, name: str) -> Fingerprint | None:
        reader = {
            StepKind.TABLE: self._table,
            StepKind.FUNCTION: self._function,
            StepKind.AGENT: self._agent,
            StepKind.WORKFLOW: self._workflow,
            StepKind.SCHEDULE: self._schedule,
            StepKind.APP: self._app,
            StepKind.SURFACE: self._surface,
        }.get(kind)
        return await reader(name) if reader is not None else None

    async def _table(self, name: str) -> Fingerprint | None:
        from app.modules.datastore.contracts.provisioning import get_table

        table = await get_table(
            self._uow, pod_id=self._pod_id, name=name, ctx=self._ctx
        )
        return _of(table, fields=_TABLE_FIELDS)

    async def _function(self, name: str) -> Fingerprint | None:
        from app.modules.function.contracts.provisioning import get_function

        function = await get_function(
            self._uow,
            pod_id=self._pod_id,
            name=name,
            user_id=self._user_id,
            ctx=self._ctx,
            include_code=False,
        )
        return _of(function, fields=_FUNCTION_FIELDS)

    async def _agent(self, name: str) -> Fingerprint | None:
        from app.modules.agent.contracts.provisioning import get_agent

        return _of(
            await get_agent(self._uow, pod_id=self._pod_id, name=name, ctx=self._ctx)
        )

    async def _workflow(self, name: str) -> Fingerprint | None:
        from app.modules.workflow.contracts.provisioning import get_workflow

        return _of(
            await get_workflow(
                self._uow,
                pod_id=self._pod_id,
                name=name,
                user_id=self._user_id,
                ctx=self._ctx,
            )
        )

    async def _schedule(self, name: str) -> Fingerprint | None:
        from app.modules.schedule.contracts.provisioning import get_schedule_by_name

        return _of(
            await get_schedule_by_name(
                self._uow, pod_id=self._pod_id, name=name, ctx=self._ctx
            )
        )

    async def _app(self, name: str) -> Fingerprint | None:
        from app.modules.apps.contracts.provisioning import find_app_by_name

        return app_fingerprint(
            await find_app_by_name(
                self._uow,
                pod_id=self._pod_id,
                name=name,
                user_id=self._user_id,
                ctx=self._ctx,
            )
        )

    async def _surface(self, name: str) -> Fingerprint | None:
        from app.modules.agent_surfaces.contracts.provisioning import (
            get_surface_by_name,
        )

        return _of(await get_surface_by_name(self._uow, pod_id=self._pod_id, name=name))


__all__ = [
    "Fingerprint",
    "PartFingerprints",
    "ServicePartFingerprints",
    "app_fingerprint",
]
