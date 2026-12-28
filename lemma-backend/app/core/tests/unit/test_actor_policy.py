"""The route policy names real routes, and keeps credential routes closed.

``WORKLOAD_ROUTES`` is the whole list of routes outside a pod a workload's token
may call. An entry that matches no route opens nothing today and silently opens
whatever is later added at that path, so every entry must name a route that
exists. And the routes that hand out credentials -- the reason the policy
exists -- must stay off it whatever else is added.
"""

from __future__ import annotations

import pytest

from app.core.api.actor_policy import WORKLOAD_ROUTES, workload_may_call


def _app_routes() -> set[tuple[str, str]]:
    from app.app import app

    found: set[tuple[str, str]] = set()
    for included in app.routes:
        # Included routers resolve to their routes lazily; a plain route is its
        # own only candidate.
        candidates = getattr(included, "effective_candidates", None)
        routes = candidates() if callable(candidates) else [included]
        for candidate in routes:
            route = getattr(candidate, "route", candidate)
            path = getattr(route, "path", None)
            for method in getattr(route, "methods", None) or ():
                found.add((method, path))
    return found


def test_every_open_route_exists():
    missing = WORKLOAD_ROUTES - _app_routes()
    assert not missing, f"WORKLOAD_ROUTES names routes that do not exist: {missing}"


@pytest.mark.parametrize(
    ("method", "template"),
    [
        ("POST", "/auth/cli/session-tokens"),
        ("POST", "/auth/desktop/requests/{request_id}/complete"),
        ("GET", "/oauth/consent/{request_id}"),
        ("POST", "/oauth/consent/{request_id}"),
        ("GET", "/oauth/grants"),
        ("POST", "/organizations/{organization_id}/invitations"),
        ("PATCH", "/organizations/{organization_id}"),
        ("DELETE", "/organizations/{organization_id}/connectors/accounts/{account_id}"),
        ("POST", "/organizations/{organization_id}/connectors/auth-configs"),
        ("PUT", "/usage/organizations/{organization_id}/contacts-cap"),
        ("POST", "/pods"),
        ("GET", "/web-logins"),
    ],
)
def test_routes_that_act_as_the_person_stay_closed(method: str, template: str):
    assert not workload_may_call(method, template)


@pytest.mark.parametrize(
    "template",
    ["/pods/{pod_id}", "/pods/{pod_id}/agents", "/pods/{pod_id}/datastore/query"],
)
def test_pod_routes_are_open(template: str):
    assert workload_may_call("GET", template)
    assert workload_may_call("POST", template)


def test_a_prefix_that_only_looks_like_a_pod_route_is_not():
    assert not workload_may_call("GET", "/pods/{pod_id}x/agents")
    assert not workload_may_call("POST", "/pods/bundle/download")


# --- H20: what a pod app's page may call outside its own pod ---


def test_every_app_route_exists():
    from app.core.api.actor_policy import APP_ROUTES

    missing = APP_ROUTES - _app_routes()
    assert not missing, f"APP_ROUTES names routes that do not exist: {missing}"


@pytest.mark.parametrize(
    ("method", "template"),
    [
        ("PATCH", "/organizations/{organization_id}"),
        (
            "DELETE",
            "/organizations/{organization_id}/connectors/auth-configs/{auth_config_name}",
        ),
        # A role or a seat (review of #1059): bounded by level, which the
        # publisher's permission set cannot express. And a member's account.
        (
            "DELETE",
            "/organizations/{organization_id}/connectors/accounts/{account_id}",
        ),
        ("PATCH", "/organizations/{organization_id}/members/{member_id}/role"),
        ("DELETE", "/organizations/{organization_id}/members/{member_id}"),
        ("PUT", "/usage/organizations/{organization_id}/contacts-cap"),
        ("POST", "/users/me/profile"),
        ("POST", "/pods"),
        ("POST", "/auth/cli/session-tokens"),
        ("GET", "/oauth/grants"),
    ],
)
def test_an_app_may_not_call_org_settings_or_credentials(method: str, template: str):
    from app.core.api.actor_policy import app_may_call

    assert not app_may_call(method, template)


def test_an_app_may_call_its_pod_and_connector_setup():
    from app.core.api.actor_policy import app_may_call

    assert app_may_call("DELETE", "/pods/{pod_id}/datastore/tables/{table_name}")
    assert app_may_call("GET", "/users/me")
    assert app_may_call(
        "POST", "/organizations/{organization_id}/connectors/auth-configs"
    )
    assert app_may_call("POST", "/organizations/{organization_id}/invitations")
    assert not app_may_call("POST", "/pods/bundle/download")


def test_an_app_edits_an_installation_its_publisher_could():
    """Editing and refreshing an installation are open to an app's page because
    the route holds it to its publisher's ``org.installation.manage`` as well
    as the viewer's (``app_author_must_hold``); deleting one is not."""
    from app.core.api.actor_policy import app_may_call

    install = (
        "/organizations/{organization_id}/connectors/auth-configs/{auth_config_name}"
    )
    assert app_may_call("PATCH", install)
    assert app_may_call("POST", f"{install}/operations/refresh")
    assert not app_may_call("DELETE", install)


def test_an_agent_reads_its_organization_people_and_its_person_usage():
    from app.core.api.actor_policy import workload_may_call

    assert workload_may_call("GET", "/organizations/{organization_id}/members")
    assert workload_may_call("GET", "/usage/me/summary")
    assert not workload_may_call("POST", "/organizations/{organization_id}/invitations")
    assert not workload_may_call(
        "PATCH", "/organizations/{organization_id}/members/{member_id}/role"
    )


@pytest.mark.parametrize(
    ("method", "template"),
    [
        ("POST", "/machines/{ref}/processes"),
        ("GET", "/machines/{ref}/processes/{process_id}/output"),
        ("POST", "/machines/{ref}/processes/{process_id}:input"),
        ("POST", "/machines/{ref}/processes/{process_id}:resize"),
        ("DELETE", "/machines/{ref}/processes/{process_id}"),
    ],
)
def test_an_app_runs_and_drives_processes_as_an_agent_does(method: str, template: str):
    """The route is open; which app, on which machine, is the machine
    resolver's (``workspace/domain/machine_access.AppStanding``)."""
    from app.core.api.actor_policy import app_may_call, workload_may_call

    assert app_may_call(method, template)
    assert workload_may_call(method, template)


@pytest.mark.parametrize(
    ("method", "template"),
    [
        ("POST", "/machines/{ref}:reset"),
        ("POST", "/machines/{ref}:restart"),
        ("POST", "/machines/{ref}:release"),
        ("GET", "/machines/{ref}/browser"),
        ("POST", "/machines/{ref}/browser:navigate"),
        ("GET", "/machines/{ref}/browser/logins"),
    ],
)
def test_an_app_neither_manages_a_machine_nor_drives_its_browser(
    method: str, template: str
):
    from app.core.api.actor_policy import app_may_call

    assert (method, template) in _app_routes(), "names a route that exists"
    assert not app_may_call(method, template)


def test_an_app_reads_what_a_conversation_cost_but_not_its_viewers_whole_usage():
    """The viewer's cost for one conversation in the app's pod, through a pod
    route; never their usage across every pod, which ``/usage/me`` is."""
    from app.core.api.actor_policy import app_may_call
    from app.modules.agent.api.controllers.conversation_run_controller import (
        router,
    )

    template = "/pods/{pod_id}/conversations/{conversation_id}/usage"
    assert template in {getattr(route, "path", None) for route in router.routes}
    assert app_may_call("GET", template)
    assert not app_may_call("GET", "/usage/me/events")
    assert not app_may_call("GET", "/usage/me/summary")


def test_an_app_still_reads_a_pod_machine_and_its_files():
    from app.core.api.actor_policy import app_may_call

    assert app_may_call("GET", "/machines/{ref}/processes")
    assert app_may_call("GET", "/machines/{ref}/files:content")
    assert app_may_call("POST", "/machines/{ref}/previews")
