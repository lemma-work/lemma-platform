"""Which routes a workload's token may call at all.

``verify_auth`` admits a delegated token -- an agent or function acting for a
person -- on every authenticated route, because the token *is* that person's
session with claims attached. Whether the claims then narrowed anything used to
depend on the route: one that built a pod or org ``Context`` applied them, and
one that read only ``request.state.user`` treated the workload as the person.
Workloads were kept off the second kind route by route, with a denylist, so
every route nobody remembered stayed open -- three of them minted fresh,
unrestricted sessions for the person behind the token.

Inverted here. A workload may call:

- any route under ``/pods/{pod_id}``, where the pod context applies its claims
  and pins it to its own pod, unless that route requires a person
  (:func:`require_person`);
- the few routes outside a pod listed in :data:`WORKLOAD_ROUTES`, each of which
  applies the claims itself;

and nothing else. A new route is closed to workloads until someone opens it.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import Depends, Request
from starlette.requests import HTTPConnection

from app.core.domain.errors import DomainError

#: The pod prefix every pod-scoped route shares.
POD_SCOPED_PREFIX = "/pods/{pod_id}"

_MACHINE = "/machines/{ref}"

#: A machine's work: its processes, its files, its previews, and how it is.
#: Open to workloads and to apps' pages because every one of these resolves
#: the machine through the workspace module's machine resolver, which applies
#: the caller's own rule -- a run reaches its person's machine when it answers
#: a member, a pod machine as a pod resource (role, or grant intersected with
#: the person), and an app's page a pod machine as its viewer in its own pod
#: and nobody's own machine. The browser, its logins, creating, changing and
#: deleting machines, their grants, and resetting a machine's home are none
#: of these: those stay a person's.
MACHINE_WORK_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/machines"),
        ("GET", _MACHINE),
        ("GET", f"{_MACHINE}/startup"),
        ("POST", f"{_MACHINE}/processes"),
        ("GET", f"{_MACHINE}/processes"),
        ("GET", f"{_MACHINE}/processes/{{process_id}}"),
        ("GET", f"{_MACHINE}/processes/{{process_id}}/output"),
        ("POST", f"{_MACHINE}/processes/{{process_id}}:input"),
        ("POST", f"{_MACHINE}/processes/{{process_id}}:resize"),
        ("DELETE", f"{_MACHINE}/processes/{{process_id}}"),
        ("GET", f"{_MACHINE}/files"),
        ("GET", f"{_MACHINE}/files:stat"),
        ("GET", f"{_MACHINE}/files:content"),
        ("PUT", f"{_MACHINE}/files:content"),
        ("DELETE", f"{_MACHINE}/files"),
        ("POST", f"{_MACHINE}/files:move"),
        ("POST", f"{_MACHINE}/files:sync"),
        ("POST", f"{_MACHINE}/previews"),
        ("GET", f"{_MACHINE}/previews"),
        ("DELETE", f"{_MACHINE}/previews/{{preview_id}}"),
    }
)

#: A machine's processes as a terminal sees them: starting one, typing into
#: one, and stopping one. An app's page reaches a pod machine as its viewer,
#: but its script is the app author's: a process it started would be that
#: author's code running beside everybody else's on a machine where anything
#: reads everything, and typing into a member's terminal is acting as them.
#: Reading what runs is left to it; running is not.
_MACHINE_TERMINAL_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("POST", f"{_MACHINE}/processes"),
        ("GET", f"{_MACHINE}/processes/{{process_id}}/output"),
        ("POST", f"{_MACHINE}/processes/{{process_id}}:input"),
        ("POST", f"{_MACHINE}/processes/{{process_id}}:resize"),
        ("DELETE", f"{_MACHINE}/processes/{{process_id}}"),
    }
)

#: Routes outside a pod that a workload may call, as ``(method, path template)``.
#: Each resolves the workload's own context (or reads nothing beyond the person's
#: own profile), so opening it does not hand the workload the person.
WORKLOAD_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        # Who am I acting for -- the CLI in a sandbox asks before anything else.
        ("GET", "/users/me"),
        ("GET", "/users/me/profile"),
        # Where it is: the organization its pod belongs to. Reading only; every
        # route that changes the organization stays closed.
        ("GET", "/organizations/{organization_id}"),
        # The connector catalogue: public knowledge.
        ("GET", "/connectors"),
        ("GET", "/connectors/{connector_id}"),
        ("GET", "/connectors/{connector_id}/skill"),
        # Reading what the org has installed. Running an operation goes
        # through a pod connector under /pods/{pod_id}, where the pod pin and
        # the workload's grants apply (and the deprecated route below).
        ("GET", "/organizations/{organization_id}/connectors/status"),
        ("GET", "/organizations/{organization_id}/connectors/accounts"),
        ("GET", "/organizations/{organization_id}/connectors/accounts/{account_id}"),
        ("GET", "/organizations/{organization_id}/connectors/auth-configs"),
        (
            "GET",
            "/organizations/{organization_id}/connectors/auth-configs/{auth_config_name}",
        ),
        (
            "GET",
            "/organizations/{organization_id}/connectors/{auth_config_name}/operations",
        ),
        (
            "GET",
            (
                "/organizations/{organization_id}/connectors/{auth_config_name}"
                "/operations/{operation_name}"
            ),
        ),
        (
            "POST",
            (
                "/organizations/{organization_id}/connectors/{auth_config_name}"
                "/operations/details"
            ),
        ),
        (
            "GET",
            "/organizations/{organization_id}/connectors/{auth_config_name}/triggers",
        ),
        (
            "GET",
            (
                "/organizations/{organization_id}/connectors/{auth_config_name}"
                "/triggers/{trigger_name}"
            ),
        ),
        # Deprecated, kept so code written before pod connectors keeps running:
        # executing by installation name resolves through the token's pod and
        # its connectors (``execute_installation_operation``), the same checks
        # as the pod route, and searching operations across installs is a read.
        (
            "POST",
            (
                "/organizations/{organization_id}/connectors/{auth_config_name}"
                "/operations/{operation_name}/execute"
            ),
        ),
        ("GET", "/organizations/{organization_id}/connector-operations"),
        # An agent hands its person a link to connect an account; the link is
        # theirs and completes only in their browser.
        ("POST", "/organizations/{organization_id}/connectors/connect-requests"),
        # The people of its own organization, so an agent can name, assign or
        # mention a colleague. The route pins the token to its pod's
        # organization (:func:`refuse_workload_other_organization`); what the
        # organization may change stays closed.
        ("GET", "/organizations/{organization_id}/members"),
        ("GET", "/organizations/{organization_id}/permissions/me"),
        # Its person's own usage and limits -- "how much have I spent?". Their
        # own, nobody else's, and nothing to change.
        ("GET", "/usage/me/summary"),
        ("GET", "/usage/me/limits"),
        ("GET", "/usage/me/stats"),
        # Which models an agent may be configured with.
        ("GET", "/organizations/{organization_id}/agent-runtime/profiles"),
        ("GET", "/organizations/{organization_id}/agent-runtime/profiles/{profile_id}"),
        # A function's own runtime: fetching its code and reporting how its run
        # ended. The controller holds the token to that function and run.
        (
            "GET",
            (
                "/internal/function-runtime/functions/{function_id}"
                "/artifacts/{revision_hash}"
            ),
        ),
        ("POST", "/internal/function-runtime/runs/{run_id}:terminal"),
        # Tools the sandbox calls back for.
        ("POST", "/tools/web-search"),
        ("POST", "/tools/report-feedback"),
        # An agent cleaning the machine it works on. The route takes only the
        # agent scopes from a workload -- processes, runs, caches, docker --
        # never the home, and never anybody's logins.
        ("POST", "/machines/{ref}:reset"),
        # An agent opening an app it built or is testing (``lemma apps open``).
        # The controller holds it to its own pod and grants and binds the
        # cookie to the delegation (``apps/api/app_access_controller``).
        ("POST", "/apps/access/tickets"),
        *MACHINE_WORK_ROUTES,
    }
)

_ORG_CONNECTORS = "/organizations/{organization_id}/connectors"

#: Routes outside a pod that a pod app's page may call (H20, ``core/app_pin``).
#: The page acts as its viewer, only in its own pod, and never beyond what the
#: person who published it could do (``authorization/app_author``). Outside
#: the pod: who is viewing, the connector catalogue, the organization's
#: installations and the viewer's own connect flow, inviting someone as a
#: member. An installation can be edited here because the publisher must hold
#: ``org.installation.manage`` too -- an editor's app opened by an owner
#: borrows nothing the editor lacks. Someone's role or membership stays out:
#: those are bounded by *level* (an editor manages people up to their own),
#: which a permission set cannot express (review of #1059).
APP_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/users/me"),
        ("GET", "/users/me/profile"),
        ("GET", "/connectors"),
        ("GET", "/connectors/{connector_id}"),
        ("GET", "/connectors/{connector_id}/skill"),
        # Installations: create, read, edit and refresh -- what an onboarding
        # app sets up. Editing points every member's credentials somewhere, so
        # the route holds the page to its publisher's ``org.installation.manage``
        # as well as the viewer's (``app_author_must_hold``). Deleting one,
        # which takes every member's connected account with it, stays in Lemma.
        ("POST", f"{_ORG_CONNECTORS}/auth-configs"),
        ("GET", f"{_ORG_CONNECTORS}/auth-configs"),
        ("GET", f"{_ORG_CONNECTORS}/auth-configs/{{auth_config_name}}"),
        ("PATCH", f"{_ORG_CONNECTORS}/auth-configs/{{auth_config_name}}"),
        (
            "POST",
            f"{_ORG_CONNECTORS}/auth-configs/{{auth_config_name}}/operations/refresh",
        ),
        # The viewer's own accounts: connect, read, update; never delete.
        ("POST", f"{_ORG_CONNECTORS}/accounts"),
        ("GET", f"{_ORG_CONNECTORS}/accounts"),
        ("GET", f"{_ORG_CONNECTORS}/accounts/{{account_id}}"),
        ("PATCH", f"{_ORG_CONNECTORS}/accounts/{{account_id}}"),
        ("GET", f"{_ORG_CONNECTORS}/accounts/{{account_id}}/github/installations"),
        ("POST", f"{_ORG_CONNECTORS}/accounts/{{account_id}}/github/installations"),
        # Connect requests and installs.
        ("POST", f"{_ORG_CONNECTORS}/connect-requests"),
        ("POST", f"{_ORG_CONNECTORS}/connect-requests/install"),
        # Operation discovery, details and search.
        ("GET", f"{_ORG_CONNECTORS}/{{auth_config_name}}/operations"),
        (
            "GET",
            f"{_ORG_CONNECTORS}/{{auth_config_name}}/operations/{{operation_name}}",
        ),
        ("POST", f"{_ORG_CONNECTORS}/{{auth_config_name}}/operations/details"),
        ("GET", "/organizations/{organization_id}/connector-operations"),
        # Deprecated execute by installation name, as for workloads.
        (
            "POST",
            (
                f"{_ORG_CONNECTORS}/{{auth_config_name}}"
                "/operations/{operation_name}/execute"
            ),
        ),
        # Which pods may use an account the viewer connected.
        ("GET", "/me/connectors/accounts/{account_id}/pods"),
        # The models a chat may run on: the SDK's assistant UI lists them
        # before a chat, so an app's chat keeps working as on main.
        ("GET", "/organizations/{organization_id}/agent-runtime/profiles"),
        ("GET", "/organizations/{organization_id}/agent-runtime/profiles/{profile_id}"),
        # The app host's own door: a ticket for this host's access cookie. It
        # names the app by ``Origin`` itself (``apps/api/app_access_controller``).
        ("POST", "/apps/access/tickets"),
        # The app's own organization and its people: internal apps pick
        # colleagues (`useOrganizationMembers`) and invite new ones -- as a
        # plain member only, which the invitation route holds an app to.
        # Changing anyone's role or removing them stays in Lemma.
        ("GET", "/organizations/{organization_id}"),
        ("GET", "/organizations/{organization_id}/permissions/me"),
        ("GET", "/organizations/{organization_id}/members"),
        ("GET", "/organizations/{organization_id}/invitations"),
        ("POST", "/organizations/{organization_id}/invitations"),
        # Connector reads an onboarding app shows alongside setup.
        ("GET", f"{_ORG_CONNECTORS}/status"),
        ("GET", f"{_ORG_CONNECTORS}/{{auth_config_name}}/triggers"),
        (
            "GET",
            f"{_ORG_CONNECTORS}/{{auth_config_name}}/triggers/{{trigger_name}}",
        ),
        # A machine of the app's own pod, as its viewer: its files, previews
        # and what runs there. Never the viewer's own machine, which is not
        # the pod's to offer, and never a terminal (``_MACHINE_TERMINAL_ROUTES``).
        *(MACHINE_WORK_ROUTES - _MACHINE_TERMINAL_ROUTES),
    }
)

WORKLOAD_NOT_ALLOWED = "WORKLOAD_NOT_ALLOWED"
APP_ROUTE_NOT_ALLOWED = "APP_ROUTE_NOT_ALLOWED"
#: The code a pod app's page is refused with on a route a person must call
#: themselves (:func:`require_person`).
APP_PERSON_ONLY = "APP_PERSON_ONLY"


def workload_may_call(method: str, path_template: str) -> bool:
    """Whether a workload's token may call this route at all."""
    if _is_pod_route(path_template):
        return True
    return (method.upper(), path_template) in WORKLOAD_ROUTES


def _is_pod_route(path_template: str) -> bool:
    return path_template == POD_SCOPED_PREFIX or path_template.startswith(
        POD_SCOPED_PREFIX + "/"
    )


def app_may_call(method: str, path_template: str) -> bool:
    """Whether a pod app's page may call this route at all. Which pod and which
    organization it names is ``core/app_pin``'s to check."""
    if _is_pod_route(path_template):
        return True
    return (method.upper(), path_template) in APP_ROUTES


def refuse_app_route(method: str, path_template: str | None) -> DomainError:
    route = f"{method.upper()} {path_template or 'an unmatched route'}"
    return DomainError(
        f"A pod app's page may not call {route}: an app reaches its own pod, "
        "who is viewing it, and connector setup in its own organization.",
        code=APP_ROUTE_NOT_ALLOWED,
        status_code=403,
        details={"method": method.upper(), "route": path_template},
    )


async def refuse_workload_other_organization(
    request: Request, organization_id: UUID
) -> None:
    """Refuse a workload naming an organization other than its pod's.

    For a route outside a pod opened to workloads whose service checks only the
    person behind the token: without this, an agent pinned to one pod would
    read every organization its person belongs to. A person passes.
    """
    claims = getattr(request.state, "delegation_claims", None)
    if claims is None:
        return
    from sqlalchemy import text

    from app.core.infrastructure.db.session import async_session_maker

    async with async_session_maker() as session:
        own = (
            await session.execute(
                text("SELECT organization_id FROM pods WHERE id = :pod_id"),
                {"pod_id": claims.pod_id},
            )
        ).scalar_one_or_none()
    if own != organization_id:
        raise refuse_workload("reach an organization other than its pod's")


def refuse_workload(action_label: str) -> DomainError:
    return DomainError(
        f"Delegated workloads may not {action_label}.",
        code=WORKLOAD_NOT_ALLOWED,
        status_code=403,
    )


def refuse_app_for_person(action_label: str) -> DomainError:
    return DomainError(
        f"A pod app's page may not {action_label}: a person must do this "
        "themselves in Lemma, not through an app acting for them.",
        code=APP_PERSON_ONLY,
        status_code=403,
    )


def route_template(connection: HTTPConnection) -> str | None:
    """The matched route's path template, e.g. ``/pods/{pod_id}/agents``."""
    route = connection.scope.get("route")
    return getattr(route, "path_format", None) or getattr(route, "path", None)


def require_person(action_label: str):
    """Close one pod-scoped route to workloads and to pod apps' pages.

    Pod routes are open to workloads by default; this is for the few that must
    be a person's own act whatever a workload was granted or approved for --
    conferring membership, opening a function to people outside the pod,
    sharing their own account, answering their own approvals.

    A pod app's page (``core/app_pin``) is a workload too, for these: it holds
    its viewer's cookie, but its script is the app author's, so a member
    opening an editor's app would otherwise have it share their account or
    approve on their behalf without ever seeing the question.
    """

    async def _dependency(request: Request) -> None:
        if getattr(request.state, "delegation_claims", None) is not None:
            raise refuse_workload(action_label)
        # Lazily: ``app_pin`` imports this module.
        from app.core.app_pin import app_request_of

        if app_request_of(request) is not None:
            raise refuse_app_for_person(action_label)

    return Depends(_dependency)


def require_person_or_approval(
    permission_id: str, action_label: str, *, open_to_apps: bool
):
    """A pod route that is its person's own act, done by software they approve.

    An agent acting for a person may do it once that person approved
    ``permission_id`` for the conversation: the refusal is an approvable one
    (``PERSON_APPROVAL_REQUIRED``), so the agent is handed a ``needs_approval``
    result and the person a card, and their "allow" is what makes the act
    theirs. That is the difference from :func:`require_person`, which refused
    outright and left a chat with nothing to offer but "go do it in Lemma".

    ``open_to_apps`` says whether a pod app's page may call it as its viewer.
    True where the route's own checks go through the authorizer, which holds
    the page to its publisher as well (``authorization/app_author``). False
    where the act is the viewer's consent rather than anybody's authority --
    sharing their own account -- which an app's script must not give for them.
    """

    async def _dependency(request: Request) -> None:
        if getattr(request.state, "delegation_claims", None) is not None:
            await refuse_unless_person_approved(request, permission_id, action_label)
            return
        if open_to_apps:
            return
        from app.core.app_pin import app_request_of

        if app_request_of(request) is not None:
            raise refuse_app_for_person(action_label)

    return Depends(_dependency)


async def refuse_unless_person_approved(
    request: Request, permission_id: str, action_label: str
) -> None:
    """Refuse software acting for a person unless they approved this act.

    For a route whose body says whether it is the person's own act -- adding
    their account to the pod for themselves is not, sharing it is -- and so
    cannot be gated as a whole. A person's own request passes.
    """
    claims = getattr(request.state, "delegation_claims", None)
    if claims is None:
        return
    # Its own pod only. Several of these routes never build a pod context --
    # deciding a join request checks the person's role in the path's pod -- so
    # the pin the pod context applies is applied here: an approval given in a
    # conversation in one pod is no say-so for another the person runs.
    named = getattr(request, "path_params", {}).get("pod_id")
    if named is not None and not _same_pod(named, claims.pod_id):
        raise refuse_workload("act in a pod other than its own")
    if not await _person_approved(claims, permission_id):
        raise _refuse_until_approved(action_label, permission_id)


def _same_pod(named: object, own: object) -> bool:
    """By value, as the pod context parses it: one pod however its id is
    spelled; a malformed id is no pod at all."""
    try:
        return UUID(str(named)) == UUID(str(own))
    except ValueError:
        return False


async def _person_approved(claims, permission_id: str) -> bool:
    from app.core.authorization.session_approvals import has_session_approval

    return await has_session_approval(
        session_id=claims.session_id,
        person_user_id=claims.invoked_by_user_id,
        # The same derivation a delegated context's ``actor_id`` uses, which is
        # what an approval is recorded under.
        workload_actor_id=f"{claims.actor_type.value.lower()}:{claims.actor_id}",
        permission_id=permission_id,
    )


def _refuse_until_approved(action_label: str, permission_id: str) -> DomainError:
    from app.core.authorization.session_approvals import PERSON_APPROVAL_REQUIRED

    return DomainError(
        f"Software acting for a person may {action_label} only once that "
        "person approves it.",
        code=PERSON_APPROVAL_REQUIRED,
        status_code=403,
        details={"permission_ids": [permission_id]},
    )


def refuse_named_workloads(action_label: str):
    """Close a pod route to named agents and functions, but not the assistant.

    For work done as the person in a background job -- exporting, importing or
    publishing the whole pod -- which cannot carry a workload's grants into the
    job. The pod's assistant acts as its person anyway, so it keeps them; a named
    agent holding only ``pod.read`` used to export everything its person could
    read.
    """
    from app.core.authorization.delegation import is_default_pod_agent_claims

    async def _dependency(request: Request) -> None:
        claims = getattr(request.state, "delegation_claims", None)
        if claims is not None and not is_default_pod_agent_claims(claims):
            raise refuse_workload(action_label)

    return Depends(_dependency)


__all__ = [
    "MACHINE_WORK_ROUTES",
    "APP_PERSON_ONLY",
    "APP_ROUTE_NOT_ALLOWED",
    "APP_ROUTES",
    "app_may_call",
    "refuse_app_for_person",
    "refuse_app_route",
    "refuse_named_workloads",
    "POD_SCOPED_PREFIX",
    "WORKLOAD_NOT_ALLOWED",
    "WORKLOAD_ROUTES",
    "refuse_workload",
    "refuse_workload_other_organization",
    "require_person",
    "require_person_or_approval",
    "refuse_unless_person_approved",
    "route_template",
    "workload_may_call",
]
