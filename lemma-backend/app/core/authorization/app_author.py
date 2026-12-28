"""A pod app's page does no more than the person who published it could.

An app's page calls the API with its viewer's cookie, so it acts as the viewer
(``core/app_pin``). Its script, though, is whoever published the live release.
Those are two people, and the page used to carry only the first: an editor's
app, opened by a pod admin or an org owner, ran on the owner's authority. That
is the whole reason so much was shut to apps outside the pod (``APP_ROUTES``)
and inside it (``require_person``) -- the review of #1059 found an editor's app
that, opened by an owner, could make the editor an owner.

The page now carries both, and a change goes through only when both could make
it -- the rule a delegated workload already lives under (``workload_authority``:
the person's access intersected with the workload's, never the union):

- the **viewer**, decided exactly as before -- their roles, their grants, their
  ownership of what they are touching;
- the **publisher**, who must hold the permission too: in their pod role, or on
  that resource. Either suffices, so a viewer editing their own PERSONAL row
  through an editor's app is still allowed -- the editor holds the write, even
  though that row is not theirs to read.

Reads are left to the viewer alone. An app shows its viewer their own world --
a dashboard of rows only they can see is the point -- and bounding reads by the
author would empty it. A read changes nothing for anybody else.

When the viewer published the app themselves there is nobody else to bound
them by, and nothing changes.
"""

# No ``from __future__ import annotations``: FastAPI reads the dependency's
# ``UoWDep`` annotation, imported inside ``app_author_must_hold`` to keep this
# module out of an import cycle, from the closure as written.
import asyncio
from typing import TYPE_CHECKING
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authorization.actor import Person
from app.core.authorization.context import (
    AuthorizationDecision,
    Context,
    ResourceRef,
)
from app.core.authorization.permission_implications import is_pure_read
from app.core.domain.errors import DomainError

if TYPE_CHECKING:  # ``service`` -> ``authorizer`` -> this module
    from app.core.authorization.authorizer import Authorizer

#: The reason a change an app's viewer could make is refused: its publisher
#: could not.
APP_EXCEEDS_AUTHOR = "APP_EXCEEDS_AUTHOR"


async def bind_app_author(
    session: AsyncSession, request: object, ctx: Context
) -> Context:
    """Attach the app's publisher to a viewer's context built for its page.

    Only a person's own context is bound: a delegated token is never an app
    page's (``app_pin`` recognises cookie sessions only). Built for the app's
    own pod, which the page is pinned to, so the publisher's org role and pod
    role are both in it whatever the route is scoped to.
    """
    from app.core.app_pin import app_request_of

    app = app_request_of(request)  # type: ignore[arg-type]
    if (
        app is None
        or not isinstance(ctx.actor, Person)
        or ctx.user_id is None
        or ctx.app_author is not None
        or ctx.app_author_loader is not None
    ):
        return ctx
    viewer = ctx.user_id
    lock = asyncio.Lock()
    resolved: list[Context | None] = []

    async def _load() -> Context | None:
        # Once per context, and never "unbound" by accident: an overlapping
        # check waits for the first lookup, and a failed one raises -- the
        # change is refused with it -- and is tried again on the next check.
        async with lock:
            if not resolved:
                author = await _publisher_context(
                    session, request, app, request_id=ctx.request_id
                )
                resolved.append(author if author.user_id != viewer else None)
        return resolved[0]

    # Deferred: most of a page's calls are reads, which the bound never asks
    # about, so the publisher is looked up only when a change is.
    ctx.app_author_loader = _load
    return ctx


async def _author_of(ctx: Context) -> Context | None:
    """The publisher bound to ``ctx``, looked up once on first need."""
    if ctx.app_author is None and ctx.app_author_loader is not None:
        ctx.app_author = await ctx.app_author_loader()
    return ctx.app_author


#: Whom a page is held to when its publisher cannot be established: a person
#: holding nothing, so every change it asks for is refused.
_NOBODY = UUID(int=0)


async def _publisher_context(
    session: AsyncSession, request: object, app, *, request_id: str | None = None
) -> Context:
    """The publisher of the build this page runs, as a context in its pod.

    Read per request (``app_pin.app_publisher``), never from the app's cache,
    and from the release the host serves -- a preview's, not the live one's.
    When no one publisher can be named, the page is held to nobody.
    """
    from app.core.app_pin import app_publisher

    return await _context_of_publisher(
        session,
        await app_publisher(request, app),  # type: ignore[arg-type]
        pod_id=app.pod_id,
        organization_id=app.organization_id,
        request_id=request_id,
    )


async def _context_of_publisher(
    session: AsyncSession,
    publisher: UUID | None,
    *,
    pod_id: UUID,
    organization_id: UUID | None,
    request_id: str | None = None,
) -> Context:
    from app.core.authorization.service import AuthorizationDataService

    if publisher is None:
        return Context(
            actor=Person(user_id=_NOBODY),
            actor_id=str(_NOBODY),
            authorizer=_nobody_authorizer(session),
            user_id=_NOBODY,
            organization_id=organization_id,
            pod_id=pod_id,
            request_id=request_id,
        )
    return await AuthorizationDataService(session).build_user_context(
        user_id=publisher, pod_id=pod_id, request_id=request_id
    )


async def bind_publisher_of(
    session: AsyncSession, ctx: Context, *, app_id: UUID, release: str | None
) -> Context:
    """:func:`bind_app_author` for a decision made away from the request: a
    machine's, which a service restarted hours later asks again. ``ctx`` is
    the viewer's, in the app's own pod; ``release`` is the one a preview host
    named, None for the live one."""
    from app.core.app_pin import published_by

    if ctx.pod_id is None:
        raise ValueError("an app's viewer is held to its publisher in a pod")
    publisher = await published_by(session, app_id, release)
    if publisher is None or publisher != ctx.user_id:
        ctx.app_author = await _context_of_publisher(
            session,
            publisher,
            pod_id=ctx.pod_id,
            organization_id=ctx.organization_id,
            request_id=ctx.request_id,
        )
    return ctx


def _nobody_authorizer(session: AsyncSession):
    from app.core.authorization.authorizer import Authorizer

    return Authorizer(session)


async def bounded_by_app_author(
    authorizer: "Authorizer",
    ctx: Context,
    permission_id: str,
    resource: ResourceRef | None,
    decision: AuthorizationDecision,
) -> AuthorizationDecision:
    """``decision`` -- the viewer's allow -- unless the publisher could not.

    Asked of the publisher through the ordinary authorization, as the invoker
    ceiling is, so their grants and ownership count the way they do anywhere
    else. Their context holds no ``app_author`` of its own, so this cannot
    recurse.
    """
    if not decision.allowed or is_pure_read(permission_id):
        return decision
    author = await _author_of(ctx)
    if author is None:
        return decision
    if author.has_permission(permission_id):
        return decision
    target = decision.resource or resource
    if (await authorizer.authorize(author, permission_id, target)).allowed:
        return decision
    return AuthorizationDecision(
        False,
        APP_EXCEEDS_AUTHOR,
        permission_id,
        target,
        resource_name=await authorizer._describe_resource(target),  # noqa: SLF001
    )


def refuse_beyond_app_author(permission_id: str) -> DomainError:
    return DomainError(
        f"Missing permission {permission_id} — this app's publisher does not "
        "have it, and an app does no more than the person who published it "
        "could. Do this in Lemma, or have someone who holds it publish the app.",
        code=APP_EXCEEDS_AUTHOR,
        status_code=403,
        details={"permission_ids": [permission_id]},
    )


def app_author_must_hold(permission_id: str):
    """Hold an app's page on a route outside the pod to what its publisher holds.

    For the organization routes ``APP_ROUTES`` opens to apps whose service
    checks the person's org role directly rather than through a ``Context``
    (connector installations): there the publisher's half is asked here, of
    their role in the app's own pod and organization. A person calling from
    Lemma itself passes untouched.
    """
    from app.core.api.dependencies import UoWDep
    from app.core.app_pin import app_request_of
    from app.core.authorization.service import AuthorizationDataService

    async def _dependency(request: Request, uow: UoWDep) -> None:
        app = app_request_of(request)
        user = getattr(request.state, "user", None)
        if app is None or user is None:
            return
        author = await _publisher_context(uow.session, request, app)
        if author.user_id == user.id:
            await uow.commit()
            return
        viewer = await AuthorizationDataService(uow.session).build_user_context(
            user_id=user.id, pod_id=app.pod_id
        )
        # Hand the pooled connection back, as the context dependencies do:
        # the reads are done, and the handler opens its own transaction.
        await uow.commit()
        # A viewer who could not do this either gets the route's own refusal:
        # the app adds nothing, and naming its publisher would mislead.
        if viewer.has_permission(permission_id) and not author.has_permission(
            permission_id
        ):
            raise refuse_beyond_app_author(permission_id)

    return Depends(_dependency)


__all__ = [
    "APP_EXCEEDS_AUTHOR",
    "app_author_must_hold",
    "bind_app_author",
    "bind_publisher_of",
    "bounded_by_app_author",
    "refuse_beyond_app_author",
]
