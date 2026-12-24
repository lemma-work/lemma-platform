from __future__ import annotations

from uuid import UUID

from app.core.infrastructure.db.transaction_locks import safe_to_release
from app.core.authorization.context import Context, ResourceRef, ResourceType
from app.core.authorization.current import get_current_context
from app.core.authorization.permissions import Permissions
from app.core.authorization.context import ResourceVisibility
from app.core.log.log import get_logger
from app.modules.datastore.domain.row_rules import RowAccess, Viewer
from app.modules.datastore.domain.row_security import row_role_keys
from app.modules.datastore.domain.errors import DatastoreAccessDeniedError
from app.modules.datastore.domain.file_entities import DatastoreFileEntity
from app.modules.datastore.services.table_context import TableContext, TableHydration

logger = get_logger(__name__)


def outside_writer(ctx: TableContext) -> str | None:
    """Who outside the pod a write to ``ctx`` is for, as its events name them.

    A table opened to visitors says so on ``ctx``. Work done for a contact -- a
    function they called, or their own run -- writes under a context carrying
    their id, whatever table it reaches: the run is the function's, the words
    are the contact's, passed through a model.
    """
    if ctx.outside_actor is not None:
        return ctx.outside_actor
    auth_ctx = get_current_context()
    if auth_ctx is None or auth_ctx.contact_id is None:
        return None
    return f"contact:{auth_ctx.contact_id}"


class DatastoreAuthorization:
    """Datastore-facing authorization gateway.

    Services depend on datastore intents while this adapter owns the translation
    to the core permission ids used by workload request contexts.
    """

    def __init__(self, authorization_service: object):
        self.authorization_service = authorization_service

    async def _release_application_connection(self) -> None:
        """Give the application connection back once the check is done.

        Every datastore authorization check reads the pod, the resource and the
        role snapshot from the APPLICATION database, and what follows it runs
        against the DATASTORE engine — a different pool. The request-scoped
        session would otherwise hold the application connection until the
        response was written: measured at 4.1 seconds on a bulk record write
        with the database asked nothing for the whole of it.

        Guarded rather than unconditional. The checks themselves are read-only,
        so normally there is nothing pending and committing simply returns the
        connection. If a caller HAS written something first, committing here
        would make its work durable earlier than it asked for — so in that case
        we leave the session alone and keep the old behaviour.
        """
        session = getattr(self.authorization_service, "session", None)
        if session is None:
            return
        if not safe_to_release(session):
            return
        await session.commit()

    @staticmethod
    def _context(ctx: Context | None = None) -> Context:
        auth_ctx = ctx or get_current_context()
        if auth_ctx is None:
            raise RuntimeError("Context is required for datastore authorization")
        return auth_ctx

    async def require_table_create(
        self,
        *,
        user_id: UUID,
        pod_id: UUID,
        ctx: Context | None,
    ) -> None:
        if ctx is not None:
            await ctx.require(
                Permissions.DATASTORE_TABLE_CREATE, ResourceRef.pod(pod_id)
            )
            return
        await self._context().require(
            Permissions.DATASTORE_TABLE_CREATE, ResourceRef.pod(pod_id)
        )
        await self._release_application_connection()

    async def require_datastore_read(
        self,
        *,
        user_id: UUID,
        pod_id: UUID,
        ctx: Context | None = None,
    ) -> None:
        if ctx is not None:
            await ctx.require(Permissions.DATASTORE_TABLE_READ, ResourceRef.pod(pod_id))
            return
        await self._context().require(
            Permissions.DATASTORE_TABLE_READ, ResourceRef.pod(pod_id)
        )
        await self._release_application_connection()

    async def require_table_read(
        self,
        *,
        user_id: UUID,
        pod_id: UUID,
        table_id: UUID,
        table_name: str,
        ctx: Context | None = None,
        hydration: TableHydration | None = None,
    ) -> None:
        await self._require_table_permission(
            user_id=user_id,
            pod_id=pod_id,
            table_id=table_id,
            table_name=table_name,
            ctx=ctx,
            hydration=hydration,
            permission_id=Permissions.DATASTORE_TABLE_READ,
            fallback_action=Permissions.DATASTORE_TABLE_READ,
        )

    async def require_table_update(
        self,
        *,
        user_id: UUID,
        pod_id: UUID,
        table_id: UUID,
        table_name: str,
        ctx: Context | None = None,
        hydration: TableHydration | None = None,
    ) -> None:
        await self._require_table_permission(
            user_id=user_id,
            pod_id=pod_id,
            table_id=table_id,
            table_name=table_name,
            ctx=ctx,
            hydration=hydration,
            permission_id=Permissions.DATASTORE_TABLE_UPDATE,
            fallback_action=Permissions.DATASTORE_TABLE_UPDATE,
        )

    async def require_table_delete(
        self,
        *,
        user_id: UUID,
        pod_id: UUID,
        table_id: UUID,
        table_name: str,
        ctx: Context | None = None,
        hydration: TableHydration | None = None,
    ) -> None:
        await self._require_table_permission(
            user_id=user_id,
            pod_id=pod_id,
            table_id=table_id,
            table_name=table_name,
            ctx=ctx,
            hydration=hydration,
            permission_id=Permissions.DATASTORE_TABLE_DELETE,
            fallback_action=Permissions.DATASTORE_TABLE_DELETE,
        )

    @staticmethod
    def _refuse_outsider_on_contact_rows(auth_ctx: Context, ctx: TableContext) -> None:
        """Keep an outsider's record tools off a contact-owned table.

        Record reads and writes run on the application's own connection, which
        bypasses row security, so the contact policy cannot hold them. A
        contact's own rows reach their run only through ``contact_records``,
        which reads under that policy and only the columns a member chose.
        """
        if ctx.contact_owned and auth_ctx.is_outsider:
            raise DatastoreAccessDeniedError("This table is not readable here")

    def contact_scope(self, ctx: TableContext) -> UUID | None:
        """The contact a write to ``ctx`` must name, for work done on their behalf.

        A function a contact called runs as its own workload, not an outsider,
        and holds grants on the table -- so the outsider refusal above does not
        stop it. Its record writes are stamped with the contact it acts for.
        """
        if not ctx.contact_owned:
            return None
        return self._context().contact_id

    def refuse_contact_scoped_records(self, ctx: TableContext) -> None:
        """Keep work for a contact off the record API of a contact-owned table.

        Record reads, updates and deletes run on the application's connection,
        where the contact policy does not hold, so one contact's call could
        reach everyone's rows. A query reads under the policy instead, and sees
        only this contact's.
        """
        if self.contact_scope(ctx) is not None:
            raise DatastoreAccessDeniedError(
                "Read this table with a query: it shows only this contact's rows"
            )

    async def require_record_read(
        self,
        *,
        user_id: UUID,
        ctx: TableContext,
    ) -> None:
        auth_ctx = self._context()
        self._refuse_outsider_on_contact_rows(auth_ctx, ctx)
        await auth_ctx.require(
            Permissions.DATASTORE_RECORD_READ,
            ResourceRef.table(ctx.pod_id, ctx.table_id),
        )
        await self._release_application_connection()

    async def require_record_write(
        self,
        *,
        user_id: UUID,
        ctx: TableContext,
    ) -> None:
        # Data writes are governed solely by DATASTORE_RECORD_WRITE, regardless of
        # RLS. DATASTORE_TABLE_UPDATE is schema-only (e.g. adding columns) and does
        # not grant data access. RLS only governs row-level scoping (see
        # ``should_enforce_record_user_scope``), not which permission a write
        # demands — so an explicit record.write grant, e.g. a function granted
        # access to a non-RLS table, is honored.
        auth_ctx = self._context()
        self._refuse_outsider_on_contact_rows(auth_ctx, ctx)
        await auth_ctx.require(
            Permissions.DATASTORE_RECORD_WRITE,
            ResourceRef.table(ctx.pod_id, ctx.table_id),
        )
        await self._release_application_connection()

    async def require_record_delete(
        self,
        *,
        user_id: UUID,
        ctx: TableContext,
    ) -> None:
        """Deleting rows asks for ``record.delete``, never ``record.write``.

        It used to ride on the write, so anyone or anything able to write one
        row could empty the table, and a workload's delete was not destructive
        (audit H14). Row-level security bounds it as it bounds writes.
        """
        auth_ctx = self._context()
        self._refuse_outsider_on_contact_rows(auth_ctx, ctx)
        await auth_ctx.require(
            Permissions.DATASTORE_RECORD_DELETE,
            ResourceRef.table(ctx.pod_id, ctx.table_id),
        )
        await self._release_application_connection()

    async def can_admin_table(
        self,
        *,
        pod_id: UUID,
        table_id: UUID,
        ctx: Context | None = None,
        hydration: TableHydration | None = None,
    ) -> bool:
        """Whether the caller administers a table (can delete it).

        Asked of an agent or function that wants every row of a table without
        rules (``may_read_widely``).
        """
        resource = (
            ResourceRef.hydrated_table(
                pod_id,
                table_id,
                visibility=hydration.visibility,
                owner_user_id=hydration.owner_user_id,
            )
            if hydration is not None
            else ResourceRef.table(pod_id, table_id)
        )
        return await self._context(ctx).can(
            Permissions.DATASTORE_TABLE_DELETE, resource
        )

    async def may_read_widely(
        self,
        *,
        pod_id: UUID,
        table_id: UUID,
        ctx: Context | None = None,
        hydration: TableHydration | None = None,
    ) -> bool:
        """Whether a caller whose person sees every row of a table without
        rules may read them all.

        A person may. An agent or function working for them needs to be granted
        the table's administration itself: being let read a table never meant
        reading every member's rows because an admin happened to ask.
        """
        if not self._context(ctx).is_delegated:
            return True
        return await self.can_admin_table(
            pod_id=pod_id, table_id=table_id, ctx=ctx, hydration=hydration
        )

    async def should_enforce_record_user_scope(
        self,
        *,
        user_id: UUID,
        ctx: TableContext,
        admin_mode: bool | RowAccess = False,
    ) -> bool:
        """Whether record rows must be scoped to the caller's own ``user_id``.

        Non-RLS tables are never row-scoped. For RLS tables every caller — pod
        admins included — is scoped to their own rows by default, so an app app
        binding to the record APIs keeps its per-user semantics no matter who is
        signed in. ``admin_mode`` is the explicit opt-out: it returns the full,
        unscoped row set, but only for a caller who administers the table (can
        delete it). A caller who requests admin mode without that permission is
        rejected with a 403 rather than silently scoped, so the client learns
        the mode was refused instead of seeing a misleadingly empty result.
        """
        if not ctx.enable_rls:
            return False
        if not admin_mode:
            return True
        if ctx.has_rules:
            # Its policies decide, per role, what a VISIBLE read returns.
            return False
        if admin_mode == RowAccess.RULES:
            return True
        auth_ctx = self._context()
        person = auth_ctx.delegating_user_id if auth_ctx.is_delegated else user_id
        viewer = Viewer(
            user_id=person,
            role_keys=frozenset(row_role_keys(auth_ctx)),
            owns_table=person is not None and person == ctx.owner_user_id,
        )
        if ctx.row_rules.sees_all(viewer) and await self.may_read_widely(
            pod_id=ctx.pod_id, table_id=ctx.table_id
        ):
            return False
        if admin_mode == RowAccess.VISIBLE:
            return True  # their own rows, which is all they may see
        raise DatastoreAccessDeniedError(
            "Admin mode requires seeing every row of this table."
        )

    async def get_user_role_names(
        self,
        *,
        user_id: UUID,
        pod_id: UUID,
        ctx: Context | None = None,
    ) -> list[str]:
        if ctx is not None:
            return list(ctx.role_names)
        return list(self._context().role_names)

    async def require_document_read(
        self,
        *,
        user_id: UUID,
        pod_id: UUID,
        resource_id: UUID | None = None,
        resource_name: str | None = None,
        ctx: Context | None = None,
    ) -> None:
        await self._require_document_action(
            user_id=user_id,
            pod_id=pod_id,
            action=Permissions.FOLDER_READ,
            resource_id=resource_id,
            resource_name=resource_name,
            ctx=ctx,
        )

    async def require_document_share(
        self,
        *,
        user_id: UUID,
        pod_id: UUID,
        resource_id: UUID | None = None,
        resource_name: str | None = None,
        ctx: Context | None = None,
    ) -> None:
        """May the caller make a public link to this file (``folder.share``)."""
        await self._require_document_action(
            user_id=user_id,
            pod_id=pod_id,
            action=Permissions.FOLDER_SHARE,
            resource_id=resource_id,
            resource_name=resource_name,
            ctx=ctx,
        )

    async def require_document_write(
        self,
        *,
        user_id: UUID,
        pod_id: UUID,
        resource_id: UUID | None = None,
        resource_name: str | None = None,
        ctx: Context | None = None,
    ) -> None:
        await self._require_document_action(
            user_id=user_id,
            pod_id=pod_id,
            action=Permissions.FOLDER_WRITE,
            resource_id=resource_id,
            resource_name=resource_name,
            ctx=ctx,
        )

    async def require_document_delete(
        self,
        *,
        user_id: UUID,
        pod_id: UUID,
        resource_id: UUID | None = None,
        resource_name: str | None = None,
        ctx: Context | None = None,
    ) -> None:
        await self._require_document_action(
            user_id=user_id,
            pod_id=pod_id,
            action=Permissions.FOLDER_DELETE,
            resource_id=resource_id,
            resource_name=resource_name,
            ctx=ctx,
        )

    async def require_file_write(
        self,
        *,
        file_entity: DatastoreFileEntity,
        user_id: UUID,
        ctx: Context | None = None,
    ) -> None:
        if (
            file_entity.visibility == ResourceVisibility.PERSONAL.value
            and file_entity.owner_user_id == user_id
        ):
            return
        await self.require_document_write(
            user_id=user_id,
            pod_id=file_entity.pod_id,
            resource_id=file_entity.id,
            resource_name=file_entity.path,
            ctx=ctx,
        )

    async def require_file_delete(
        self,
        *,
        file_entity: DatastoreFileEntity,
        user_id: UUID,
        ctx: Context | None = None,
    ) -> None:
        # Always through the authorizer: its owner rule lets a person delete
        # their own file while they are still in the pod, and gates a workload.
        await self.require_document_delete(
            user_id=user_id,
            pod_id=file_entity.pod_id,
            resource_id=file_entity.id,
            resource_name=file_entity.path,
            ctx=ctx,
        )

    async def is_document_admin(
        self,
        *,
        user_id: UUID,
        pod_id: UUID,
        ctx: Context | None = None,
    ) -> bool:
        try:
            resource = ResourceRef.pod(pod_id)
            if ctx is not None and hasattr(ctx, "require"):
                await ctx.require(Permissions.FOLDER_DELETE, resource)
            else:
                current_ctx = get_current_context()
                if current_ctx is not None:
                    await current_ctx.require(Permissions.FOLDER_DELETE, resource)
                else:
                    legacy_require = getattr(
                        self.authorization_service,
                        "require_user_action",
                        None,
                    )
                    if legacy_require is None:
                        raise RuntimeError(
                            "Context is required for datastore authorization"
                        )
                    await legacy_require(
                        user_id=user_id,
                        pod_id=pod_id,
                        action=Permissions.FOLDER_DELETE,
                        resource_type=ResourceType.POD,
                        resource_id=pod_id,
                    )
        except Exception:
            logger.debug(
                "datastore.authorization.authorization_check_document_admin_user.diagnostic",
                user_id=user_id,
                pod_id=pod_id,
                exc_info=True,
            )
            return False
        return True

    async def _require_table_permission(
        self,
        *,
        user_id: UUID,
        pod_id: UUID,
        table_id: UUID,
        table_name: str,
        ctx: Context | None,
        permission_id: str,
        fallback_action: str,
        hydration: TableHydration | None = None,
    ) -> None:
        resource = (
            ResourceRef.hydrated_table(
                pod_id,
                table_id,
                visibility=hydration.visibility,
                owner_user_id=hydration.owner_user_id,
            )
            if hydration is not None
            else ResourceRef.table(pod_id, table_id)
        )
        if ctx is not None:
            await ctx.require(permission_id, resource)
            return
        await self._context().require(fallback_action, resource)
        await self._release_application_connection()

    async def _require_document_action(
        self,
        *,
        user_id: UUID,
        pod_id: UUID,
        action: str,
        resource_id: UUID | None = None,
        resource_name: str | None = None,
        ctx: Context | None = None,
    ) -> None:
        resource = ResourceRef(
            resource_type=ResourceType.DOCUMENT,
            resource_id=resource_id or pod_id,
            pod_id=pod_id,
            # resource_name IS the internal path; carrying it lets folder grants
            # cascade to this document/folder and its descendants.
            path=resource_name,
        )
        if ctx is not None and hasattr(ctx, "require"):
            await ctx.require(action, resource)
            return
        current_ctx = get_current_context()
        if current_ctx is not None:
            await current_ctx.require(action, resource)
            return
        legacy_require = getattr(
            self.authorization_service, "require_user_action", None
        )
        if legacy_require is not None:
            await legacy_require(
                user_id=user_id,
                pod_id=pod_id,
                action=action,
                resource_type=ResourceType.DOCUMENT,
                resource_id=resource_id,
                resource_name=resource_name,
            )
            return
        raise RuntimeError("Context is required for datastore authorization")
