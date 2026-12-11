"""Public table row validation, persistence, and read helpers for web widgets.

Kept separate from ``services/web_chat`` so chat orchestration and table row
persistence stay modular and concise.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime, timezone
from typing import Protocol
from uuid import UUID

from app.core.authorization.anonymous import build_anonymous_context
from app.core.authorization.current import reset_current_context, set_current_context
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.infrastructure.db.uow_factory import UnitOfWorkFactory
from app.modules.agent_surfaces.domain.web_widgets import (
    WebWidget,
    WidgetAnswer,
    refused,
)
from app.modules.agent_surfaces.services.outsider_limits import WebWidgetLimiter
from app.modules.agent_surfaces.services.visitor_access import Visitor
from app.modules.agent_surfaces.services.visitor_proofs import ROW_PROOF, prove_human
from app.modules.agent_surfaces.services.web_visitors import (
    StartedSession,
    WebVisitors,
    address_hash,
)
from app.modules.contacts.contracts import open_anonymous_contact
from app.modules.contacts.contracts.visitor_sessions import (
    VisitorSession,
    VisitorStrength,
    open_visitor_session,
    visitor_session_by_secret,
)
from app.modules.datastore.contracts.public_rows import (
    Attachment,
    CreateFilePlan,
    OpenTable,
    PublicAudience,
    PublicRowRefused,
    PublicRowsClosed,
    add_visitor_row,
    discard_visitor_row_attachments,
    public_values,
    visitor_table,
)
from app.modules.datastore.contracts.public_tables import (
    PublicOrderRefused,
    PublicRows,
    PublicTableClosed,
    read_public_table,
)
from app.modules.pod.contracts.members import pod_organization_id


class VisitorRowStore(Protocol):
    """Persistence boundary for visitor table lookups, sessions, contacts, and rows."""

    async def fetch_table(
        self, uow_factory: UnitOfWorkFactory, widget: WebWidget, *, table: str
    ) -> tuple[OpenTable, bool]: ...

    async def find_session(
        self, uow_factory: UnitOfWorkFactory, widget: WebWidget, *, secret: str
    ) -> VisitorSession | None: ...

    async def open_session(
        self,
        uow: SqlAlchemyUnitOfWork,
        *,
        pod_id: UUID,
        widget_id: UUID,
        ip_hash: str,
    ) -> tuple[VisitorSession, str]: ...

    async def open_contact(
        self, uow: SqlAlchemyUnitOfWork, *, pod_id: UUID, session_id: UUID
    ) -> UUID: ...

    async def add_row(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        pod_id: UUID,
        table: str,
        answers: dict[str, object],
        contact_id: UUID,
        vouched: bool,
        attachments: dict[str, Attachment] | None,
        uow: SqlAlchemyUnitOfWork | None = None,
    ) -> Sequence[CreateFilePlan]: ...

    async def discard_attachments(
        self, uow: SqlAlchemyUnitOfWork, stored: Sequence[CreateFilePlan]
    ) -> None: ...


class DatabaseVisitorRowStore:
    """Default visitor row persistence backed by module contracts."""

    async def fetch_table(
        self, uow_factory: UnitOfWorkFactory, widget: WebWidget, *, table: str
    ) -> tuple[OpenTable, bool]:
        async with uow_factory() as uow:
            opened = await visitor_table(uow, pod_id=widget.pod_id, table_name=table)
        if opened is None or not opened.columns:
            raise refused("There is nothing to fill in here", 404, "table_closed")
        return opened, opened.audience is PublicAudience.CONTACTS

    async def find_session(
        self, uow_factory: UnitOfWorkFactory, widget: WebWidget, *, secret: str
    ) -> VisitorSession | None:
        async with uow_factory() as uow:
            return await visitor_session_by_secret(
                uow, widget_id=widget.id, secret=secret
            )

    async def open_session(
        self,
        uow: SqlAlchemyUnitOfWork,
        *,
        pod_id: UUID,
        widget_id: UUID,
        ip_hash: str,
    ) -> tuple[VisitorSession, str]:
        return await open_visitor_session(
            uow,
            pod_id=pod_id,
            widget_id=widget_id,
            contact_id=None,
            strength=VisitorStrength.ANONYMOUS,
            ip_hash=ip_hash,
        )

    async def open_contact(
        self, uow: SqlAlchemyUnitOfWork, *, pod_id: UUID, session_id: UUID
    ) -> UUID:
        contact = await open_anonymous_contact(
            uow, pod_id=pod_id, session_id=session_id
        )
        return contact.id

    async def add_row(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        pod_id: UUID,
        table: str,
        answers: dict[str, object],
        contact_id: UUID,
        vouched: bool,
        attachments: dict[str, Attachment] | None,
        uow: SqlAlchemyUnitOfWork | None = None,
    ) -> Sequence[CreateFilePlan]:
        return await add_visitor_row(
            uow_factory,
            pod_id=pod_id,
            table_name=table,
            answers=answers,
            contact_id=contact_id,
            vouched=vouched,
            actor=f"contact:{contact_id}",
            attachments=attachments,
            uow=uow,
        )

    async def discard_attachments(
        self, uow: SqlAlchemyUnitOfWork, stored: Sequence[CreateFilePlan]
    ) -> None:
        await discard_visitor_row_attachments(uow, stored)


_DEFAULT_ROW_STORE = DatabaseVisitorRowStore()


async def fetch_visitor_table(
    uow_factory: UnitOfWorkFactory,
    widget: WebWidget,
    *,
    table: str,
    row_store: VisitorRowStore | None = None,
) -> tuple[OpenTable, bool]:
    """What a page may ask for on ``table``, and whether only contacts may send."""
    store = row_store or _DEFAULT_ROW_STORE
    return await store.fetch_table(uow_factory, widget, table=table)


async def admit_table_row(
    limiter: WebWidgetLimiter,
    widget: WebWidget,
    visitor: Visitor | None,
    *,
    opened: OpenTable,
    contacts_only: bool,
    address: str,
    altcha: str | None = None,
) -> OpenTable:
    """Enforce widget audience, human proof, and submission rate limits."""
    vouched = visitor is not None and visitor.session.is_vouched
    if widget.answer is WidgetAnswer.KNOWN and not vouched:
        raise refused("This is for existing customers only", 403, "not_a_contact")
    if contacts_only and not vouched:
        raise refused("Confirm your email first", 403, "needs_contact")
    if not vouched:
        await prove_human(altcha, purpose=ROW_PROOF)
    if not await limiter.allow_submission(
        pod_id=widget.pod_id,
        table=opened.name,
        address=address,
        per_day=opened.answers_per_day,
    ):
        raise refused("Too many answers. Try again later.", 429, "rate_limited")
    return opened


async def _find_live_kept_session(
    uow_factory: UnitOfWorkFactory,
    widget: WebWidget,
    kept_secret: str,
    *,
    row_store: VisitorRowStore,
) -> VisitorSession | None:
    now = datetime.now(timezone.utc)
    existing = await row_store.find_session(uow_factory, widget, secret=kept_secret)
    if (
        existing is None
        or not existing.is_live(now)
        or not existing.refreshes_from_secret
    ):
        return None
    return existing


async def _prepare_row_session(
    uow: SqlAlchemyUnitOfWork,
    visitors: WebVisitors,
    widget: WebWidget,
    *,
    address: str,
    existing: VisitorSession | None,
    row_store: VisitorRowStore,
) -> tuple[StartedSession, UUID]:
    if existing is not None:
        contact_id = existing.contact_id
        if contact_id is None:
            contact_id = await row_store.open_contact(
                uow, pod_id=widget.pod_id, session_id=existing.id
            )
            existing = existing.model_copy(update={"contact_id": contact_id})
        started = await visitors.issue_row_access(uow, widget, existing, secret=None)
        return started, contact_id
    session, secret = await row_store.open_session(
        uow,
        pod_id=widget.pod_id,
        widget_id=widget.id,
        ip_hash=address_hash(address),
    )
    contact_id = await row_store.open_contact(
        uow, pod_id=widget.pod_id, session_id=session.id
    )
    session_with_contact = session.model_copy(update={"contact_id": contact_id})
    started = await visitors.issue_row_access(
        uow, widget, session_with_contact, secret=secret
    )
    return started, contact_id


async def _persist_visitor_row(
    uow_factory: UnitOfWorkFactory,
    *,
    pod_id: UUID,
    table: str,
    answers: dict[str, object],
    contact_id: UUID,
    vouched: bool,
    attachments: dict[str, Attachment] | None,
    uow: SqlAlchemyUnitOfWork | None = None,
    row_store: VisitorRowStore,
) -> Sequence[CreateFilePlan]:
    try:
        return await row_store.add_row(
            uow_factory,
            pod_id=pod_id,
            table=table,
            answers=answers,
            contact_id=contact_id,
            vouched=vouched,
            attachments=attachments,
            uow=uow,
        )
    except PublicRowRefused as exc:
        raise refused(exc.message, 422, "bad_answer") from exc
    except PublicRowsClosed as exc:
        raise refused(
            "This isn't taking answers right now", 403, "table_closed"
        ) from exc


async def save_table_row(
    uow_factory: UnitOfWorkFactory,
    visitors: WebVisitors,
    widget: WebWidget,
    visitor: Visitor | None,
    *,
    opened: OpenTable,
    table: str,
    answers: dict[str, object],
    attachments: dict[str, Attachment] | None = None,
    address: str | None = None,
    kept_secret: str | None = None,
    resolve_writer: Callable[[Visitor], Awaitable[UUID]],
    row_store: VisitorRowStore | None = None,
) -> StartedSession | None:
    """Validate answers, provision an anonymous contact if needed, and save."""
    store = row_store or _DEFAULT_ROW_STORE
    vouched = visitor is not None and visitor.session.is_vouched
    try:
        public_values(opened.columns, answers, attached=set(attachments or {}))
    except PublicRowRefused as exc:
        raise refused(exc.message, 422, "bad_answer") from exc
    if visitor is not None:
        contact_id: UUID = await resolve_writer(visitor)
        await _persist_visitor_row(
            uow_factory,
            pod_id=widget.pod_id,
            table=table,
            answers=answers,
            contact_id=contact_id,
            vouched=vouched,
            attachments=attachments,
            row_store=store,
        )
        return None
    if address is None:
        raise refused("Could not identify client address", 400, "bad_address")
    existing = (
        await _find_live_kept_session(uow_factory, widget, kept_secret, row_store=store)
        if kept_secret
        else None
    )
    if existing is None and not await visitors.limiter.allow_session(
        widget_id=widget.id, address=address
    ):
        raise refused("Too many chats. Try again later.", 429, "rate_limited")
    # Provision session/contact and write the row inside one unit of work so a
    # closed-table or database refusal rolls back the anonymous contact cleanly.
    async with uow_factory() as uow:
        started_session, contact_id = await _prepare_row_session(
            uow, visitors, widget, address=address, existing=existing, row_store=store
        )
        stored = await _persist_visitor_row(
            uow_factory,
            pod_id=widget.pod_id,
            table=table,
            answers=answers,
            contact_id=contact_id,
            vouched=vouched,
            attachments=attachments,
            uow=uow,
            row_store=store,
        )
        try:
            await uow.commit()
        except BaseException:
            if stored:
                await store.discard_attachments(uow, stored)
            raise
    return started_session


async def read_visitor_public_rows(
    uow_factory: UnitOfWorkFactory,
    limiter: WebWidgetLimiter,
    widget: WebWidget,
    visitor: Visitor | None,
    *,
    table: str,
    address: str,
    order_by: str | None,
    descending: bool,
) -> PublicRows:
    """Read every row of a Public table in this visitor's outsider context."""
    if not await limiter.allow_read(widget_id=widget.id, address=address):
        raise refused("Too many requests. Try again later.", 429, "rate_limited")
    async with uow_factory() as uow:
        ctx = (
            visitor.context
            if visitor is not None
            else build_anonymous_context(
                session=uow.session,
                pod_id=widget.pod_id,
                organization_id=await pod_organization_id(uow, widget.pod_id),
                actor_id=f"web:{widget.id}",
            )
        )
        token = set_current_context(ctx)
        try:
            return await read_public_table(
                uow,
                ctx=ctx,
                table_name=table,
                order_by=order_by,
                descending=descending,
            )
        except PublicTableClosed as exc:
            raise refused("There is nothing to read here", 404, "table_closed") from exc
        except PublicOrderRefused as exc:
            raise refused("The table has no such column", 422, "bad_order") from exc
        finally:
            reset_current_context(token)
