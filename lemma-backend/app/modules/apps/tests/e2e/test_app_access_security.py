"""Private app hosts against real authorization, Redis and identity services."""

from __future__ import annotations

import io
import socket
import time
from dataclasses import dataclass, replace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4
from zipfile import ZipFile

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import update
from supertokens_python.exceptions import SuperTokensError
from supertokens_python.recipe.session.asyncio import revoke_session
from supertokens_python.recipe.session.recipe import SessionRecipe

from app.core.auth_state_cache import invalidate_auth_state
from app.core.authorization.delegation_revocation import revoke_delegation
from app.core.config import settings
from app.modules.apps.config import apps_settings
from app.modules.apps.services.app_access import (
    AGENT_COOKIE_TTL_SECONDS,
    AppAccessClaims,
    AppAccessPurpose,
    mint_app_access_token,
    verify_app_access_token,
)
from app.modules.apps.tests.e2e.test_app_e2e import build_dist_archive
from app.modules.identity.infrastructure.models.user_models import User
from app.modules.identity.infrastructure.supertokens_auth.helpers import get_user_token
from app.modules.identity.infrastructure.supertokens_auth.token_factory import (
    build_delegation_claims,
)
from app.modules.test_support.e2e import fixtures as e2e_fixtures
from app.modules.test_support.e2e_authz import (
    auth_headers,
    create_role_visibility_context,
    signup_user,
)

pytestmark = pytest.mark.e2e

# One user and organization for the module, a fresh pod per test (`test_pod`).
# A fresh session per test too: these tests revoke and inspect the session.
module_identity = e2e_fixtures.module_identity
fixed_test_user = e2e_fixtures.module_test_user_own_session
fixed_test_org = e2e_fixtures.module_test_org
ACCESS_COOKIE = "__Host-lemmaAppAccess"
CONTENT = "PRIVATE_APP_CONTENT"


@dataclass(frozen=True)
class HostedApp:
    pod_id: str
    name: str
    origin: str


@pytest.fixture(autouse=True)
def check_every_request(monkeypatch):
    """Revocation tests need the live check; the cache test turns it back on."""
    monkeypatch.setattr(apps_settings, "app_access_cache_ttl_seconds", 0)


@pytest_asyncio.fixture
async def browser(test_app):
    async with AsyncClient(
        transport=ASGITransport(app=test_app, client=("192.0.2.1", 443)),
        base_url="https://api.example.test",
    ) as client:
        yield client


@pytest_asyncio.fixture
async def hosted_app(request, authenticated_client, test_pod, monkeypatch):
    monkeypatch.setattr(settings, "api_url", "https://api.example.test")
    monkeypatch.setattr(settings, "app_base_domain", "apps.example.test")
    monkeypatch.setattr(settings, "frontend_url", "https://workspace.example.test")
    monkeypatch.setattr(settings, "app_api_via_app_origin", False)
    name = f"private-{uuid4().hex[:8]}"
    pod_id = test_pod["id"]
    created = await authenticated_client.post(
        f"/pods/{pod_id}/apps",
        json={
            "name": name,
            "public_slug": name,
            "visibility": getattr(request, "param", "POD"),
        },
    )
    assert created.status_code == 201, created.text
    await _upload(authenticated_client, pod_id, name, build_dist_archive(CONTENT))
    return HostedApp(pod_id, name, f"https://{name}.apps.example.test")


async def _upload(client: AsyncClient, pod_id: str, name: str, archive: bytes) -> None:
    uploaded = await client.post(
        f"/pods/{pod_id}/apps/{name}/bundle",
        files={"dist_archive": ("dist.zip", archive, "application/zip")},
    )
    assert uploaded.status_code == 200, uploaded.text


async def ticket(
    client: AsyncClient, origin: str | None, headers: dict[str, str] | None = None
) -> Response:
    sent = dict(headers or {})
    if origin is not None:
        sent["Origin"] = origin
    return await client.post("/apps/access/tickets", headers=sent)


async def redeem(
    browser: AsyncClient, host: str, value: str, *, origin: str | None = None
) -> Response:
    return await browser.post(
        host + "/_lemma/app-access/redeem",
        headers={"Origin": origin if origin is not None else host},
        json={"ticket": value},
    )


async def establish(
    browser: AsyncClient,
    client: AsyncClient,
    origin: str,
    headers: dict[str, str] | None = None,
) -> AppAccessClaims:
    issued = await ticket(client, origin, headers)
    assert issued.status_code == 200, issued.text
    assert issued.headers["cache-control"] == "private, no-store"
    assert issued.json()["expires_in_seconds"] == 60
    redeemed = await redeem(browser, origin, issued.json()["ticket"])
    assert redeemed.status_code == 200, redeemed.text
    cookie = redeemed.headers["set-cookie"]
    assert cookie.startswith(ACCESS_COOKIE + "=")
    assert "Domain=" not in cookie
    assert all(
        flag in cookie for flag in ("HttpOnly", "Secure", "SameSite=lax", "Path=/")
    )
    claims = verify_app_access_token(
        redeemed.cookies[ACCESS_COOKIE],
        purpose=AppAccessPurpose.COOKIE,
        origin=origin,
    )
    assert claims is not None
    return claims


def assert_gate(response: Response) -> None:
    assert response.status_code == 401, response.text
    assert response.headers["cache-control"] == "private, no-store"
    assert CONTENT not in response.text


@pytest.mark.parametrize("hosted_app", ["POD", "PERSONAL", "RESTRICTED"], indirect=True)
async def test_visibility_requires_the_real_app_permission(
    browser, authenticated_client, hosted_app
):
    app = hosted_app
    page = await browser.get(
        app.origin + "/deep/path?mode=study", headers={"Accept": "text/html"}
    )
    assert_gate(page)
    assert "Opening this app" in page.text and app.name not in page.text
    for path in ["/assets/app.js", "/styles.css"]:
        denied = await browser.get(app.origin + path, headers={"Accept": "text/html"})
        assert_gate(denied)
        assert "<!doctype" not in denied.text.lower()

    outsider = await signup_user(browser, "private-outsider")
    refused = await ticket(browser, app.origin, auth_headers(outsider))
    assert refused.status_code == 404 and app.name not in refused.text

    await establish(browser, authenticated_client, app.origin)
    for path in ["/", "/deep/path?mode=study", "/assets/app.js"]:
        opened = await browser.get(app.origin + path)
        assert opened.status_code == 200, opened.text
        assert opened.headers["cache-control"] == "private, no-cache"
        assert opened.headers["x-robots-tag"] == "noindex"
        revalidated = await browser.get(
            app.origin + path, headers={"If-None-Match": opened.headers["etag"]}
        )
        assert revalidated.status_code == 304
        assert revalidated.headers["cache-control"] == "private, no-cache"

    api_asset = await authenticated_client.get(
        f"/pods/{app.pod_id}/apps/{app.name}/assets"
    )
    assert api_asset.status_code == 200
    assert api_asset.headers["cache-control"] == "private, no-cache"
    assert "etag" in api_asset.headers

    # The app's cookie opens its files, and nothing on the API.
    assert (await browser.get("https://api.example.test/users/me")).status_code == 401


async def test_a_conditional_read_without_the_cookie_is_refused(browser, hosted_app):
    refused = await browser.get(
        hosted_app.origin + "/assets/app.js", headers={"If-None-Match": "*"}
    )
    assert_gate(refused)


async def test_missing_app_is_indistinguishable_from_a_private_one(
    browser, hosted_app, authenticated_client
):
    missing = "https://missing.apps.example.test"
    known = await browser.get(hosted_app.origin + "/", headers={"Accept": "text/html"})
    absent = await browser.get(missing + "/", headers={"Accept": "text/html"})
    assert known.status_code == absent.status_code == 401
    assert known.content == absent.content

    outsider = await signup_user(browser, "private-guesser")
    forbidden = await ticket(browser, hosted_app.origin, auth_headers(outsider))
    nonexistent = await ticket(authenticated_client, missing)
    assert forbidden.status_code == nonexistent.status_code == 404
    assert forbidden.json() == nonexistent.json()


@pytest.mark.parametrize("asset_path", ["reports.html", "nested/index.html"])
async def test_private_html_navigation_can_sign_in_at_its_original_path(
    browser, hosted_app, authenticated_client, asset_path
):
    archive = io.BytesIO(build_dist_archive(CONTENT))
    with ZipFile(archive, "a") as bundle:
        bundle.writestr(asset_path, "<html><body>PRIVATE_REPORT</body></html>")
    await _upload(
        authenticated_client, hosted_app.pod_id, hosted_app.name, archive.getvalue()
    )
    url = hosted_app.origin + "/" + asset_path + "?period=current"
    gate = await browser.get(url, headers={"Accept": "text/html"})
    assert_gate(gate)
    assert "Opening this app" in gate.text and "PRIVATE_REPORT" not in gate.text
    script = await browser.get(
        url, headers={"Accept": "text/html", "Sec-Fetch-Dest": "script"}
    )
    assert script.status_code == 401
    assert "text/html" not in script.headers["content-type"]

    await establish(browser, authenticated_client, hosted_app.origin)
    opened = await browser.get(url, headers={"Accept": "text/html"})
    assert opened.status_code == 200 and "PRIVATE_REPORT" in opened.text


async def test_a_navigation_through_the_install_worker_can_sign_in(
    browser, hosted_app, authenticated_client
):
    """The worker an opened app installs forwards every later navigation.

    Chrome resets a forwarded navigation's destination to `empty` and keeps its
    mode. Read as a script, a lapsed cookie got a bare JSON 401, the page that
    renews it never loaded, and the app stayed shut until the site was cleared.
    """
    forwarded = {
        "Accept": "text/html,application/xhtml+xml",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Dest": "empty",
    }
    gate = await browser.get(hosted_app.origin + "/inbox", headers=forwarded)
    assert_gate(gate)
    assert "text/html" in gate.headers["content-type"]
    assert "Opening this app" in gate.text

    await establish(browser, authenticated_client, hosted_app.origin)
    opened = await browser.get(hosted_app.origin + "/inbox", headers=forwarded)
    assert opened.status_code == 200 and CONTENT in opened.text


MARKER = "st-last-access-token-update"
PAGE = {"Accept": "text/html,application/xhtml+xml", "Sec-Fetch-Mode": "navigate"}


def expired_marker(response: Response) -> bool:
    expired = [
        c for c in response.headers.get_list("set-cookie") if c.startswith(MARKER)
    ]
    # SameSite=None and Secure, or a frame on another site refuses it.
    attributes = ("Max-Age=0", "Path=/", "SameSite=none", "Secure")
    return len(expired) == 1 and all(part in expired[0] for part in attributes)


async def test_a_page_load_drops_the_session_marker_a_failed_refresh_left(
    browser, hosted_app, authenticated_client
):
    """The marker alone made the app's SDK say "signed out" without asking.

    The portal saw the live session and sent the person straight back, so
    every sign-in ended where it started. A page load from this site with the
    marker and no front token is answered with the marker expired -- the top
    window back from the portal, the workspace's frame, and a revalidation.
    """
    archive = io.BytesIO(build_dist_archive(CONTENT))
    with ZipFile(archive, "a") as bundle:
        bundle.writestr("reports.html", "<html><body>PRIVATE_REPORT</body></html>")
    await _upload(
        authenticated_client, hosted_app.pod_id, hosted_app.name, archive.getvalue()
    )
    await establish(browser, authenticated_client, hosted_app.origin)
    host = hosted_app.origin.removeprefix("https://")

    async def load(path: str, headers: dict[str, str]) -> Response:
        # An expiry also clears the client's copy, so each load starts stale.
        browser.cookies.set(MARKER, "1791545000000", domain=host)
        return await browser.get(hosted_app.origin + path, headers=headers)

    back = await load(
        "/", PAGE | {"Sec-Fetch-Dest": "document", "Sec-Fetch-Site": "same-site"}
    )
    assert back.status_code == 200 and CONTENT in back.text
    assert expired_marker(back)
    assert back.headers["cache-control"] == "private, no-cache"

    framed = PAGE | {"Sec-Fetch-Dest": "iframe", "Sec-Fetch-Site": "same-site"}
    assert expired_marker(await load("/", framed))
    assert expired_marker(await load("/reports.html", framed))
    revalidated = await load("/", framed | {"If-None-Match": back.headers["etag"]})
    assert revalidated.status_code == 304 and expired_marker(revalidated)

    # Apps on a registrable domain of their own (self-hosting allows it): the
    # workspace's frame is cross-site, and its Referer names the workspace.
    workspace = framed | {
        "Sec-Fetch-Site": "cross-site",
        "Referer": settings.frontend_url + "/pod/p1",
    }
    assert expired_marker(await load("/", workspace))


@pytest.mark.parametrize(
    ("headers", "front_token"),
    [
        # Signed in: the front token is there, and the marker is its partner.
        (PAGE | {"Sec-Fetch-Site": "same-site"}, True),
        # Code asking for HTML is still not a page load.
        (
            {
                "Accept": "text/html",
                "Sec-Fetch-Mode": "no-cors",
                "Sec-Fetch-Dest": "script",
            },
            False,
        ),
        # Typed, bookmarked or from a search: not the loop, so no refused refresh.
        (PAGE | {"Sec-Fetch-Dest": "document", "Sec-Fetch-Site": "none"}, False),
        (PAGE | {"Sec-Fetch-Dest": "document", "Sec-Fetch-Site": "cross-site"}, False),
        (
            PAGE
            | {
                "Sec-Fetch-Dest": "document",
                "Sec-Fetch-Site": "cross-site",
                "Referer": "https://search.example/?q=app",
            },
            False,
        ),
    ],
    ids=["signed-in", "script", "typed", "cross-site", "from-a-search"],
)
async def test_the_session_marker_is_left_alone_outside_the_loop(
    browser, hosted_app, authenticated_client, headers, front_token
):
    await establish(browser, authenticated_client, hosted_app.origin)
    host = hosted_app.origin.removeprefix("https://")
    browser.cookies.set(MARKER, "1791545000000", domain=host)
    if front_token:
        browser.cookies.set("sFrontToken", "front", domain=host)

    response = await browser.get(hosted_app.origin + "/", headers=headers)
    assert response.status_code == 200
    assert MARKER not in response.headers.get("set-cookie", "")


async def test_private_missing_document_navigation_offers_workspace_recovery(
    browser, hosted_app, authenticated_client
):
    await establish(browser, authenticated_client, hosted_app.origin)
    url = hosted_app.origin + "/library/report.pdf"
    navigation = await browser.get(url, headers={"Accept": "text/html"})
    assert navigation.status_code == 404
    assert "text/html" in navigation.headers["content-type"], navigation.text
    assert "Open it in your workspace" in navigation.text
    assert "library/report.pdf" in navigation.text
    assert "no-store" in navigation.headers["cache-control"]
    asset = await browser.get(url, headers={"Accept": "application/pdf"})
    assert asset.status_code == 404
    assert "application/json" in asset.headers["content-type"]


@pytest.mark.parametrize(
    "origin",
    [
        None,
        "http://{name}.apps.example.test",
        "https://workspace.example.test",
        "https://api.example.test",
        "https://{name}.apps.example.test/",
        "https://{name}.apps.example.test:8443",
        "https://x.{name}.apps.example.test",
        "https://apps.example.test",
    ],
)
async def test_a_ticket_names_the_app_by_its_exact_origin(
    authenticated_client, hosted_app, origin
):
    sent = origin.format(name=hosted_app.name) if origin is not None else None
    refused = await ticket(authenticated_client, sent)
    assert refused.status_code == 404, refused.text
    assert refused.headers["cache-control"] == "private, no-store"
    assert "ticket" not in refused.json()


async def test_a_ticket_needs_a_session(browser, hosted_app):
    unauthenticated = await ticket(browser, hosted_app.origin)
    assert unauthenticated.status_code == 401


async def another_pod(client: AsyncClient, org: dict[str, str]) -> dict[str, str]:
    created = await client.post(
        "/pods",
        json={
            "name": f"Other Pod {uuid4()}",
            "slug": f"other-pod-{uuid4()}",
            "type": "ASSISTANT",
            "organization_id": org["id"],
        },
        follow_redirects=True,
    )
    assert created.status_code == 201, created.text
    return created.json()


async def agent_headers(
    client: AsyncClient,
    *,
    pod_id: str,
    workload_type: str = "agent",
    workload_id: UUID | None = None,
    workload_name: str = "pod_default",
) -> dict[str, str]:
    """A delegated login, as ``lemma apps open`` sends it from an agent's browser.

    By default the pod's own assistant, which acts with its person's access.
    """
    me = await client.get("/users/me")
    user_id = UUID(me.json()["id"])
    token = await get_user_token(
        user_id,
        delegation_claims=build_delegation_claims(
            workload_type=workload_type,
            workload_id=workload_id or UUID(pod_id),
            pod_id=UUID(pod_id),
            session_id=uuid4().hex,
            invoked_by_user_id=user_id,
            workload_name=workload_name,
        ),
    )
    return {"Authorization": f"Bearer {token}"}


async def test_an_agent_opens_an_app_in_its_own_pod_for_minutes(
    browser, authenticated_client, hosted_app
):
    headers = await agent_headers(authenticated_client, pod_id=hosted_app.pod_id)
    issued = await ticket(browser, hosted_app.origin, headers)
    assert issued.status_code == 200, issued.text

    redeemed = await redeem(browser, hosted_app.origin, issued.json()["ticket"])
    assert redeemed.status_code == 200, redeemed.text
    assert redeemed.json()["expires_in_seconds"] == AGENT_COOKIE_TTL_SECONDS
    assert f"Max-Age={AGENT_COOKIE_TTL_SECONDS}" in redeemed.headers["set-cookie"]
    claims = verify_app_access_token(
        redeemed.cookies[ACCESS_COOKIE],
        purpose=AppAccessPurpose.COOKIE,
        origin=hosted_app.origin,
    )
    assert claims is not None and claims.delegation is not None
    assert str(claims.delegation.pod_id) == hosted_app.pod_id

    opened = await browser.get(hosted_app.origin + "/")
    assert opened.status_code == 200, opened.text
    assert CONTENT in opened.text

    # The cookie is the agent's session's, not its person's: ending the
    # delegated session ends it.
    await revoke_session(claims.session_handle)
    assert_gate(await browser.get(hosted_app.origin + "/assets/app.js"))


async def test_revoking_an_agent_ends_its_cookie_even_when_cached(
    browser, authenticated_client, hosted_app, monkeypatch
):
    """Deleting an agent revokes its delegation; its app cookie ends too, not
    when the cached answer or the cookie runs out."""
    monkeypatch.setattr(apps_settings, "app_access_cache_ttl_seconds", 60)
    headers = await agent_headers(authenticated_client, pod_id=hosted_app.pod_id)
    issued = await ticket(browser, hosted_app.origin, headers)
    redeemed = await redeem(browser, hosted_app.origin, issued.json()["ticket"])
    claims = verify_app_access_token(
        redeemed.cookies[ACCESS_COOKIE],
        purpose=AppAccessPurpose.COOKIE,
        origin=hosted_app.origin,
    )
    assert claims is not None and claims.delegation is not None
    assert (await browser.get(hosted_app.origin + "/")).status_code == 200

    await revoke_delegation(actor_id=claims.delegation.actor_id)

    assert_gate(await browser.get(hosted_app.origin + "/assets/app.js"))


async def test_an_agents_refusals_say_why_without_confirming_the_app(
    browser, authenticated_client, hosted_app, fixed_test_org
):
    other_pod = await another_pod(authenticated_client, fixed_test_org)
    cases = {
        # A named agent with no grant on the app.
        "ungranted agent": await agent_headers(
            authenticated_client,
            pod_id=hosted_app.pod_id,
            workload_id=uuid4(),
            workload_name="reviewer",
        ),
        # The pod's assistant, but of another pod.
        "other pod": await agent_headers(authenticated_client, pod_id=other_pod["id"]),
        # A function has no browser to open an app in.
        "function": await agent_headers(
            authenticated_client,
            pod_id=hosted_app.pod_id,
            workload_type="function",
            workload_id=uuid4(),
            workload_name="nightly",
        ),
    }
    missing = f"https://missing-{uuid4().hex[:8]}.apps.example.test"
    answers = []
    for case, headers in cases.items():
        for origin in (hosted_app.origin, missing):
            refused = await ticket(browser, origin, headers)
            assert refused.status_code == 403, (case, refused.text)
            assert refused.headers["cache-control"] == "private, no-store"
            assert "ticket" not in refused.json()
            answers.append(refused.json())
    # One answer, app or no app: it names the rule, not the app.
    assert all(answer == answers[0] for answer in answers)
    assert answers[0]["code"] == "APP_ACCESS_AGENT_REFUSED"


async def test_an_agents_cookie_is_checked_with_the_agents_own_pod(
    browser, authenticated_client, hosted_app, fixed_test_org
):
    """A cookie re-signed onto another pod's delegation opens nothing."""
    headers = await agent_headers(authenticated_client, pod_id=hosted_app.pod_id)
    issued = await ticket(browser, hosted_app.origin, headers)
    redeemed = await redeem(browser, hosted_app.origin, issued.json()["ticket"])
    claims = verify_app_access_token(
        redeemed.cookies[ACCESS_COOKIE],
        purpose=AppAccessPurpose.COOKIE,
        origin=hosted_app.origin,
    )
    assert claims is not None and claims.delegation is not None
    other_pod = await another_pod(authenticated_client, fixed_test_org)
    moved = replace(
        claims,
        delegation=claims.delegation.model_copy(
            update={"pod_id": UUID(other_pod["id"])}
        ),
    )
    browser.cookies.clear()
    refused = await browser.get(
        hosted_app.origin + "/assets/app.js",
        headers={
            "Cookie": f"{ACCESS_COOKIE}="
            + mint_app_access_token(AppAccessPurpose.COOKIE, moved)
        },
    )
    assert_gate(refused)


@pytest.mark.parametrize("attack", ["tampered", "other-origin", "header", "cookie"])
async def test_redemption_takes_only_a_ticket_for_this_origin(
    browser, hosted_app, authenticated_client, attack
):
    issued = await ticket(authenticated_client, hosted_app.origin)
    value = issued.json()["ticket"]
    host, origin = hosted_app.origin, hosted_app.origin
    if attack == "tampered":
        value = value[:-2] + ("AA" if not value.endswith("AA") else "BB")
    elif attack == "other-origin":
        host = origin = "https://other.apps.example.test"
    elif attack == "header":
        origin = "https://workspace.example.test"
    else:
        claims = verify_app_access_token(
            value, purpose=AppAccessPurpose.TICKET, origin=hosted_app.origin
        )
        assert claims is not None
        value = mint_app_access_token(AppAccessPurpose.COOKIE, claims)
    refused = await redeem(browser, host, value, origin=origin)
    assert refused.status_code == 401, refused.text
    assert ACCESS_COOKIE not in refused.headers.get("set-cookie", "")


async def test_expired_ticket_and_ticket_as_cookie_are_refused(
    browser, hosted_app, authenticated_client
):
    claims = await establish(browser, authenticated_client, hosted_app.origin)
    expired = mint_app_access_token(
        AppAccessPurpose.TICKET, replace(claims, expires_at=int(time.time()) - 1)
    )
    assert (await redeem(browser, hosted_app.origin, expired)).status_code == 401

    as_cookie = mint_app_access_token(AppAccessPurpose.TICKET, claims)
    browser.cookies.clear()
    refused = await browser.get(
        hosted_app.origin + "/assets/app.js",
        headers={"Cookie": f"{ACCESS_COOKIE}={as_cookie}"},
    )
    assert_gate(refused)


async def test_a_cookie_opens_only_the_app_and_host_it_was_issued_for(
    browser, hosted_app, authenticated_client, test_pod
):
    claims = await establish(browser, authenticated_client, hosted_app.origin)
    other = f"other-{uuid4().hex[:8]}"
    created = await authenticated_client.post(
        f"/pods/{test_pod['id']}/apps",
        json={"name": other, "public_slug": other, "visibility": "POD"},
    )
    assert created.status_code == 201, created.text
    await _upload(authenticated_client, test_pod["id"], other, build_dist_archive("B"))

    # The same cookie value, presented to the other app's host and to a preview.
    value = mint_app_access_token(AppAccessPurpose.COOKIE, claims)
    for host in (
        f"https://{other}.apps.example.test",
        f"https://{hosted_app.name}--r1.apps.example.test",
    ):
        refused = await browser.get(
            host + "/assets/app.js", headers={"Cookie": f"{ACCESS_COOKIE}={value}"}
        )
        assert_gate(refused)

    # Re-signed for the other host, it still names the first app.
    moved = replace(claims, origin=f"https://{other}.apps.example.test")
    refused = await browser.get(
        moved.origin + "/assets/app.js",
        headers={
            "Cookie": f"{ACCESS_COOKIE}="
            + mint_app_access_token(AppAccessPurpose.COOKIE, moved)
        },
    )
    assert_gate(refused)


async def test_sign_out_and_account_disable_end_access(
    browser, hosted_app, authenticated_client
):
    from app.core.infrastructure.db.session import async_session_maker

    claims = await establish(browser, authenticated_client, hosted_app.origin)

    async def set_active(active: bool) -> None:
        async with async_session_maker() as session:
            await session.execute(
                update(User).where(User.id == claims.user_id).values(is_active=active)
            )
            await session.commit()
        await invalidate_auth_state(claims.user_id)

    await set_active(False)
    try:
        assert_gate(await browser.get(hosted_app.origin + "/assets/app.js"))
    finally:
        await set_active(True)
    assert (await browser.get(hosted_app.origin + "/")).status_code == 200

    await revoke_session(claims.session_handle)
    assert_gate(await browser.get(hosted_app.origin + "/assets/app.js"))


async def test_a_public_apps_other_pages_revalidate(
    browser, hosted_app, authenticated_client
):
    """A bundler names its scripts by their content, never a page.

    `reports.html` keeps its name across releases, so an immutable copy kept
    the last release's page for a year and never asked the server again.
    """
    archive = io.BytesIO(build_dist_archive(CONTENT))
    with ZipFile(archive, "a") as bundle:
        bundle.writestr("reports.html", "<html><body>PUBLIC_REPORT</body></html>")
    await _upload(
        authenticated_client, hosted_app.pod_id, hosted_app.name, archive.getvalue()
    )
    path = f"/pods/{hosted_app.pod_id}/apps/{hosted_app.name}"
    public = await authenticated_client.patch(path, json={"visibility": "PUBLIC"})
    assert public.status_code == 200, public.text

    page = await browser.get(hosted_app.origin + "/reports.html")
    assert page.status_code == 200 and "PUBLIC_REPORT" in page.text
    assert page.headers["cache-control"] == "public, no-cache"
    again = await browser.get(
        hosted_app.origin + "/reports.html",
        headers={"If-None-Match": page.headers["etag"]},
    )
    assert again.status_code == 304
    assert again.headers["cache-control"] == "public, no-cache"

    script = await browser.get(hosted_app.origin + "/assets/app.js")
    assert script.headers["cache-control"] == "public, max-age=31536000, immutable"


async def test_a_private_script_is_gzipped_and_reused_for_minutes_by_its_viewer(
    browser, hosted_app, authenticated_client
):
    """The gzipped copy has a tag of its own. It must revalidate for someone who
    may read the app, and confirm nothing to someone who no longer may."""
    script = f"console.log({CONTENT!r});\n" * 200
    archive = io.BytesIO(build_dist_archive(CONTENT))
    with ZipFile(archive, "a") as bundle:
        bundle.writestr("assets/index-CNOd4Umr.js", script)
    await _upload(
        authenticated_client, hosted_app.pod_id, hosted_app.name, archive.getvalue()
    )
    await establish(browser, authenticated_client, hosted_app.origin)
    url = hosted_app.origin + "/assets/index-CNOd4Umr.js"

    opened = await browser.get(url, headers={"Accept-Encoding": "gzip"})
    assert opened.status_code == 200 and opened.text == script
    assert opened.headers["content-encoding"] == "gzip"
    assert int(opened.headers["content-length"]) < len(script) / 10
    assert opened.headers["cache-control"] == "private, max-age=240"
    # The page that loads it is asked for every time, whatever the browser kept.
    page = await browser.get(hosted_app.origin + "/")
    assert page.headers["cache-control"] == "private, no-cache"
    assert "Accept-Encoding" in opened.headers["vary"]
    plain = await browser.get(url, headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers and plain.text == script
    assert plain.headers["etag"] != opened.headers["etag"]

    conditional = {
        "Accept-Encoding": "gzip",
        "If-None-Match": opened.headers["etag"],
    }
    revalidated = await browser.get(url, headers=conditional)
    assert revalidated.status_code == 304
    assert revalidated.headers["etag"] == opened.headers["etag"]
    assert revalidated.headers["cache-control"] == "private, max-age=240"
    # A caller that cannot read gzip is sent the file, not told its copy is good.
    unreadable = await browser.get(
        url, headers=conditional | {"Accept-Encoding": "identity"}
    )
    assert unreadable.status_code == 200 and unreadable.text == script

    browser.cookies.clear()
    assert_gate(await browser.get(url, headers=conditional))
    assert_gate(await browser.get(hosted_app.origin + "/"))


async def test_public_to_private_stops_anonymous_and_conditional_reads(
    browser, hosted_app, authenticated_client
):
    path = f"/pods/{hosted_app.pod_id}/apps/{hosted_app.name}"
    public = await authenticated_client.patch(path, json={"visibility": "PUBLIC"})
    assert public.status_code == 200, public.text
    opened = await browser.get(hosted_app.origin + "/assets/app.js")
    assert opened.status_code == 200
    assert opened.headers["cache-control"] == "public, max-age=31536000, immutable"
    etag = opened.headers["etag"]
    conditional = {"If-None-Match": etag}
    assert (
        await browser.get(hosted_app.origin + "/assets/app.js", headers=conditional)
    ).status_code == 304

    private = await authenticated_client.patch(path, json={"visibility": "POD"})
    assert private.status_code == 200
    assert_gate(
        await browser.get(hosted_app.origin + "/assets/app.js", headers=conditional)
    )
    await establish(browser, authenticated_client, hosted_app.origin)
    reopened = await browser.get(
        hosted_app.origin + "/assets/app.js", headers=conditional
    )
    assert reopened.status_code == 304
    assert reopened.headers["cache-control"] == "private, no-cache"


async def test_a_public_app_ignores_a_stale_cookie(
    browser, hosted_app, authenticated_client, monkeypatch
):
    await establish(browser, authenticated_client, hosted_app.origin)
    path = f"/pods/{hosted_app.pod_id}/apps/{hosted_app.name}"
    assert (
        await authenticated_client.patch(path, json={"visibility": "PUBLIC"})
    ).status_code == 200
    implementation = SessionRecipe.get_instance().recipe_implementation
    monkeypatch.setattr(
        implementation,
        "get_session_information",
        AsyncMock(side_effect=SuperTokensError("down")),
    )
    opened = await browser.get(hosted_app.origin + "/assets/app.js")
    assert opened.status_code == 200
    assert opened.headers["cache-control"].startswith("public")


async def test_restricted_grant_revocation_and_preview_update_permission(
    browser, authenticated_client, async_client, fixed_test_org, monkeypatch
):
    monkeypatch.setattr(settings, "api_url", "https://api.example.test")
    monkeypatch.setattr(settings, "app_base_domain", "apps.example.test")
    ctx = await create_role_visibility_context(
        authenticated_client,
        async_client,
        fixed_test_org,
        pod_name_prefix="host-access",
        custom_role="APP_READERS",
    )
    name = f"restricted-{uuid4().hex[:8]}"
    created = await authenticated_client.post(
        f"/pods/{ctx['pod_id']}/apps",
        json={"name": name, "public_slug": name, "visibility": "RESTRICTED"},
    )
    assert created.status_code == 201, created.text
    await _upload(
        authenticated_client, ctx["pod_id"], name, build_dist_archive(CONTENT)
    )
    grants_path = f"/pods/{ctx['pod_id']}/roles/{ctx['custom_role']}/permissions"
    granted = await authenticated_client.put(
        grants_path,
        json={
            "grants": [
                {
                    "resource_type": "app",
                    "resource_name": name,
                    "permission_ids": ["app.read"],
                }
            ]
        },
    )
    assert granted.status_code == 200, granted.text
    origin = f"https://{name}.apps.example.test"
    await establish(browser, async_client, origin, ctx["custom_headers"])
    assert (await browser.get(origin + "/")).status_code == 200

    preview = f"https://{name}--r1.apps.example.test"
    denied = await ticket(async_client, preview, ctx["custom_headers"])
    assert denied.status_code == 404, denied.text
    await establish(browser, authenticated_client, preview)
    assert (await browser.get(preview + "/")).status_code == 200

    revoked = await authenticated_client.put(grants_path, json={"grants": []})
    assert revoked.status_code == 200, revoked.text
    assert_gate(await browser.get(origin + "/assets/app.js"))


async def test_a_recent_check_is_reused_and_kept_per_session_and_app(
    browser, hosted_app, authenticated_client, monkeypatch
):
    monkeypatch.setattr(apps_settings, "app_access_cache_ttl_seconds", 60)
    claims = await establish(browser, authenticated_client, hosted_app.origin)
    assert (await browser.get(hosted_app.origin + "/")).status_code == 200

    implementation = SessionRecipe.get_instance().recipe_implementation
    lookup = AsyncMock(return_value=None)
    monkeypatch.setattr(implementation, "get_session_information", lookup)
    # Within the window the earlier answer stands, without asking again.
    assert (await browser.get(hosted_app.origin + "/assets/app.js")).status_code == 200
    lookup.assert_not_called()

    # Another session for the same person and app is not covered by it.
    other = replace(claims, session_handle="another-session")
    refused = await browser.get(
        hosted_app.origin + "/assets/app.js",
        headers={
            "Cookie": f"{ACCESS_COOKIE}="
            + mint_app_access_token(AppAccessPurpose.COOKIE, other)
        },
    )
    assert_gate(refused)
    lookup.assert_awaited_once()


async def test_redis_outage_falls_back_to_the_live_check(
    browser, hosted_app, authenticated_client, monkeypatch
):
    await establish(browser, authenticated_client, hosted_app.origin)
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    # A cache built now, at a TTL no earlier test used, talks to nothing.
    monkeypatch.setattr(settings, "redis_url", f"redis://127.0.0.1:{port}/0")
    monkeypatch.setattr(apps_settings, "app_access_cache_ttl_seconds", 59)
    opened = await browser.get(hosted_app.origin + "/assets/app.js")
    assert opened.status_code == 200, opened.text


async def test_identity_outage_cannot_serve_private_content(
    browser, hosted_app, authenticated_client, monkeypatch
):
    await establish(browser, authenticated_client, hosted_app.origin)
    implementation = SessionRecipe.get_instance().recipe_implementation
    monkeypatch.setattr(
        implementation,
        "get_session_information",
        AsyncMock(side_effect=SuperTokensError("provider secret")),
    )
    failed = await browser.get(hosted_app.origin + "/assets/app.js")
    assert failed.status_code == 503
    assert failed.headers["cache-control"] == "private, no-store"
    assert "provider secret" not in failed.text and CONTENT not in failed.text
    # Unknown is not revoked: the cookie survives for the next try.
    assert ACCESS_COOKIE not in failed.headers.get("set-cookie", "")


@pytest.mark.parametrize("parent_state", ["expired", "wrong-user", "missing"])
async def test_the_session_behind_the_cookie_is_rechecked(
    browser, hosted_app, authenticated_client, monkeypatch, parent_state
):
    claims = await establish(browser, authenticated_client, hosted_app.origin)
    implementation = SessionRecipe.get_instance().recipe_implementation
    information = await implementation.get_session_information(
        claims.session_handle, {}
    )
    assert information is not None
    if parent_state == "expired":
        information.expiry = int(time.time() * 1000) - 1
    elif parent_state == "wrong-user":
        information.user_id = str(uuid4())
    else:
        information = None
    monkeypatch.setattr(
        implementation, "get_session_information", AsyncMock(return_value=information)
    )
    assert_gate(await browser.get(hosted_app.origin + "/assets/app.js"))


async def test_access_paths_do_not_expose_the_general_api(browser, hosted_app):
    # The redeem door is only on app hosts.
    on_api = await browser.post(
        "https://api.example.test/public/apps/_lemma/app-access/redeem",
        headers={"Origin": hosted_app.origin, "X-App-Public-Slug": hosted_app.name},
        json={"ticket": "x"},
    )
    assert on_api.status_code == 401
    assert (
        await browser.post(hosted_app.origin + "/_lemma/users/me")
    ).status_code != 200
