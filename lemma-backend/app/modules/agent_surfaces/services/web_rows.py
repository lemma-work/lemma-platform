"""Public table row validation, persistence, and read helpers for web widgets.

Kept separate from ``services/web_chat`` so chat orchestration and table row
persistence stay modular and concise.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from uuid import UUID

from app.core.authorization.anonymous import build_anonymous_context
from app.core.authorization.current import reset_current_context, set_current_context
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
)
from app.modules.datastore.contracts.public_rows import (
    Attachment,
    OpenTable,
    PublicAudience,
    PublicRowRefused,
    PublicRowsClosed,
    add_visitor_row,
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


async def fetch_visitor_table(
    uow_factory: UnitOfWorkFactory, widget: WebWidget, *, table: str
) -> tuple[OpenTable, bool]:
    """What a page may ask for on ``table``, and whether only contacts may send."""
    async with uow_factory() as uow:
        opened = await visitor_table(uow, pod_id=widget.pod_id, table_name=table)
    if opened is None or not opened.columns:
        raise refused("There is nothing to fill in here", 404, "table_closed")
    return opened, opened.audience is PublicAudience.CONTACTS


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
    resolve_writer: Callable[[Visitor], Awaitable[UUID]],
) -> StartedSession | None:
    """Validate answers, provision an anonymous contact if needed, and save."""
    vouched = visitor is not None and visitor.session.is_vouched
    try:
        public_values(opened.columns, answers, attached=set(attachments or {}))
    except PublicRowRefused as exc:
        raise refused(exc.message, 422, "bad_answer") from exc
    started_session: StartedSession | None = None
    if visitor is not None:
        contact_id: UUID = await resolve_writer(visitor)
    else:
        if address is None:
            raise refused("Could not identify client address", 400, "bad_address")
        started_session, contact_id = await visitors.open_anonymous_row_session(
            widget, address=address
        )
    try:
        await add_visitor_row(
            uow_factory,
            pod_id=widget.pod_id,
            table_name=table,
            answers=answers,
            contact_id=contact_id,
            vouched=vouched,
            actor=f"contact:{contact_id}",
            attachments=attachments,
        )
    except PublicRowRefused as exc:
        raise refused(exc.message, 422, "bad_answer") from exc
    except PublicRowsClosed as exc:
        raise refused(
            "This isn't taking answers right now", 403, "table_closed"
        ) from exc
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
