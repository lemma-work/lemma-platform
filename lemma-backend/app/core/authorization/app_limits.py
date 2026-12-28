"""What a pod app never does for the person viewing it.

An app's page acts as its viewer, in its own pod (``core/app_pin``). The pod is
the trust boundary -- its members joined it, and whoever publishes an app there
is one of its editors -- so inside it the page may do what its viewer may.

Three things are left out, whoever wrote the app and whoever opens it: managing
the pod's members, managing its roles and grants, and deleting it. An editor's
app, opened by an admin, could otherwise make the editor an admin without the
admin seeing it happen. A person does these in Lemma themselves.

Held on the permission rather than on routes, so a route added later that needs
one of them is closed to apps from the start. None of the three can be granted
to an agent or a function, so setting one up is no way round. What a page starts
on a machine carries a token naming the app (``delegation.AppOrigin``) and is
held to the same.
"""

from __future__ import annotations

from app.core.api.actor_policy import APP_PERSON_ONLY
from app.core.authorization.context import (
    AuthorizationDecision,
    Context,
    ResourceRef,
)
from app.core.authorization.permissions import Permissions

NEVER_FROM_AN_APP: frozenset[str] = frozenset(
    {
        Permissions.POD_DELETE,
        Permissions.POD_MEMBER_MANAGE,
        Permissions.POD_ROLE_MANAGE,
    }
)


def held_to_an_app(ctx: Context) -> Context:
    """``ctx``, for something an app asked rather than the person in it."""
    ctx.from_app = True
    # For what reads the set instead of asking: conferring a role, say.
    ctx.permission_ids = ctx.permission_ids - NEVER_FROM_AN_APP
    return ctx


def refused_to_an_app(
    ctx: Context, permission_id: str, resource: ResourceRef | None
) -> AuthorizationDecision | None:
    """The refusal, or None where an app is decided like its viewer."""
    if not ctx.from_app or permission_id not in NEVER_FROM_AN_APP:
        return None
    return AuthorizationDecision(False, APP_PERSON_ONLY, permission_id, resource)


__all__ = ["NEVER_FROM_AN_APP", "held_to_an_app", "refused_to_an_app"]
