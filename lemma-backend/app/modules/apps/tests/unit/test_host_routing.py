from starlette.datastructures import Headers
import pytest

from app.core.config import settings
from app.core.runtime_config import APP_ORIGIN_API_URL, build_runtime_config
from app.modules.apps.api.host_routing import (
    AppHostRoutingMiddleware,
    _strip_app_api_prefix,
    app_slug_from_host,
)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _base_domain(monkeypatch):
    monkeypatch.setattr(settings, "app_base_domain", "apps.lemma.localhost:8711")
    # The app-origin API door is gated; these tests are about what it does when
    # a deployment has opted in.
    monkeypatch.setattr(settings, "app_api_via_app_origin", True)


@pytest.mark.parametrize(
    "host,expected",
    [
        ("my-app.apps.lemma.localhost:8711", "my-app"),
        ("my-app.apps.lemma.localhost", "my-app"),  # port optional
        ("MY-APP.APPS.LEMMA.LOCALHOST:8711", "my-app"),  # case-insensitive
        ("apps.lemma.localhost:8711", None),  # bare base domain is not an app
        ("apps.lemma.localhost", None),
        ("a.b.apps.lemma.localhost:8711", None),  # multi-level is not an app
        ("example.com", None),  # unrelated host
        ("", None),
    ],
)
def test_app_slug_from_host(host, expected):
    assert app_slug_from_host(host) == (expected, None)


def test_no_base_domain_disables_routing(monkeypatch):
    monkeypatch.setattr(settings, "app_base_domain", "")
    assert app_slug_from_host("my-app.apps.lemma.localhost:8711") == (None, None)


async def _drive(
    path, *, host=b"my-app.apps.lemma.localhost:8711", extra_headers=None, kind="http"
):
    """Run the middleware for a request and return the downstream scope."""
    seen = {}

    async def downstream(scope, receive, send):
        seen["scope"] = scope

    middleware = AppHostRoutingMiddleware(downstream)
    headers = [(b"host", host), *(extra_headers or [])]
    scope = {
        "type": kind,
        "path": path,
        # utf-8, as uvicorn builds it -- `scope["path"]` is a decoded str and
        # `raw_path` its bytes.
        "raw_path": path.encode("utf-8"),
        "headers": headers,
    }

    async def receive():
        return {"type": "http.request"}

    async def send(_message):
        return None

    await middleware(scope, receive, send)
    return seen["scope"]


@pytest.mark.asyncio
async def test_global_public_routes_pass_through_on_app_host():
    # The browser SDK (and other real /public routes) must reach their own
    # handler, not be rewritten into a missing app asset.
    scope = await _drive("/public/sdk/lemma-client.js")
    assert scope["path"] == "/public/sdk/lemma-client.js"
    assert all(key != b"x-app-public-slug" for key, _ in scope["headers"])


@pytest.mark.asyncio
async def test_short_file_links_pass_through_on_app_host():
    """An app showing a shared image by its short link."""
    path = "/public/s/abc123"
    scope = await _drive(path)
    assert scope["path"] == path
    assert all(key != b"x-app-public-slug" for key, _ in scope["headers"])


@pytest.mark.asyncio
async def test_app_assets_are_rewritten_with_slug():
    scope = await _drive("/assets/app.js")
    assert scope["path"] == "/public/apps/assets/app.js"
    assert (b"x-app-public-slug", b"my-app") in scope["headers"]

    root = await _drive("/")
    assert root["path"] == "/public/apps"


# --- the app's own door onto the API ------------------------------------------
#
# Why this exists at all: a browser only sends the session cookie on a
# first-party request, and on desktop `app.lemma.localhost` and
# `<slug>.apps.lemma.localhost` are separate *sites* (localhost is not a public
# suffix, so WebKit cannot derive a registrable domain). An app calling the API
# at its real host therefore got no cookie and rendered signed out. Routing
# those calls through the app's own origin is what makes them first-party.


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "requested,expected",
    [
        ("/_lemma/users/me", "/users/me"),
        ("/_lemma/st/auth/session/refresh", "/st/auth/session/refresh"),
        ("/_lemma", "/"),
    ],
)
async def test_the_app_reaches_the_api_through_its_own_origin(requested, expected):
    scope = await _drive(requested)
    assert scope["path"] == expected
    assert scope["raw_path"] == expected.encode("latin-1")
    # Not an asset request, so it must not be tagged as one — a slug header
    # here would send it to the public app controller instead of the API.
    assert all(key != b"x-app-public-slug" for key, _ in scope["headers"])


@pytest.mark.asyncio
async def test_the_prefix_does_not_swallow_an_apps_own_paths():
    # An app owns every other path on its origin. Matching on the bare string
    # would capture `/_lemmatron` and any asset whose name merely starts the
    # same way, turning one of the app's own files into a 404 from the API.
    for path in ("/_lemmatron", "/_lemma-notes/index.html"):
        scope = await _drive(path)
        assert scope["path"] == f"/public/apps{path}"
        assert (b"x-app-public-slug", b"my-app") in scope["headers"]


@pytest.mark.asyncio
async def test_the_door_is_shut_unless_the_deployment_opened_it(monkeypatch):
    # The prefix is only handed to apps where the setting is on; the strip has
    # to be gated on the same thing. Ungated, any deployment whose app domain
    # resolves straight to the backend gained a same-origin alias of the entire
    # API on the origin that serves user-authored HTML, without opting in.
    monkeypatch.setattr(settings, "app_api_via_app_origin", False)
    scope = await _drive("/_lemma/users/me")
    assert scope["path"] == "/public/apps/_lemma/users/me"
    assert (b"x-app-public-slug", b"my-app") in scope["headers"]


@pytest.mark.asyncio
async def test_an_asset_name_outside_latin_1_does_not_explode():
    # `raw_path` is bytes and uvicorn hands the middleware a decoded str, so
    # encoding it as latin-1 raised UnicodeEncodeError -- a bare 500 with a
    # traceback for any app shipping an emoji- or CJK-named file.
    scope = await _drive("/assets/\u56fe\u6807.png")
    assert scope["path"] == "/public/apps/assets/\u56fe\u6807.png"
    assert scope["raw_path"] == scope["path"].encode("utf-8")


@pytest.mark.asyncio
async def test_the_prefix_is_inert_off_an_app_host():
    # Only an app origin has a reason to carry it. On the API host it is just
    # an unknown path, and stripping it there would quietly expose every route
    # under a second spelling.
    scope = await _drive("/_lemma/users/me", host=b"app.lemma.localhost:8711")
    assert scope["path"] == "/_lemma/users/me"


def test_the_served_config_points_at_a_prefix_the_middleware_strips():
    # The two halves live in different modules and only work as a pair: the
    # config tells the app where to call, this middleware takes it back off.
    # Driven through build_runtime_config rather than compared to the constant,
    # so a change to what apps are actually handed cannot stop matching quietly.
    api_url = build_runtime_config(
        "00000000-0000-0000-0000-000000000000",
        api_url=APP_ORIGIN_API_URL,
    )["apiUrl"]
    assert _strip_app_api_prefix(f"{api_url}/users/me") == "/users/me"

    # Relative, so the SDK resolves it against the app's own origin. An
    # absolute URL here would point back at the API host and be cross-site
    # again -- the exact shape that made every pod app load signed out.
    assert not api_url.startswith("http")
    assert api_url.startswith("/")


@pytest.mark.parametrize(
    "host,expected",
    [
        # A preview host carries the release in the same label.
        ("my-app--r7.apps.lemma.localhost:8711", ("my-app", "r7")),
        ("my-app--r7.apps.lemma.localhost", ("my-app", "r7")),
        # A slug's own hyphens survive: the split is on the LAST `--`, and
        # normalize_public_slug collapses runs of `-` so a stored slug can never
        # contain one itself.
        ("a-long-app-name--r12.apps.lemma.localhost", ("a-long-app-name", "r12")),
        # Addressing a release by digest prefix works the same way.
        ("my-app--9f8e7d.apps.lemma.localhost", ("my-app", "9f8e7d")),
        # Half a label names no app or no release -- refuse rather than guess.
        ("--r7.apps.lemma.localhost", (None, None)),
        ("my-app--.apps.lemma.localhost", (None, None)),
    ],
)
def test_preview_host_carries_the_release(host, expected):
    assert app_slug_from_host(host) == expected


@pytest.mark.asyncio
async def test_preview_host_pins_the_release_on_every_asset():
    # The release rides the host, not the path, precisely so that a Vite build's
    # absolute `/assets/...` request stays on the previewed release instead of
    # falling back to whatever is live. It travels as part of the slug label --
    # one mechanism -- so there is no second header for a client to forge.
    scope = await _drive("/assets/app.js", host=b"my-app--r7.apps.lemma.localhost:8711")
    assert scope["path"] == "/public/apps/assets/app.js"
    assert (b"x-app-public-slug", b"my-app--r7") in scope["headers"]
    assert all(key != b"x-app-release" for key, _ in scope["headers"])


@pytest.mark.parametrize(
    "host,path",
    [
        (b"my-app.apps.lemma.localhost:8711", "/assets/app.js"),
        (b"my-app--r7.apps.lemma.localhost:8711", "/assets/app.js"),
        (b"my-app.apps.lemma.localhost:8711", "/public/sdk/lemma-client.js"),
        (b"api.lemma.localhost:8711", "/public/apps/assets/app.js"),
    ],
)
@pytest.mark.asyncio
async def test_a_client_supplied_release_header_never_survives(host, path):
    """The security regression.

    Nothing upstream sets this header, so one arriving from a client was
    honoured verbatim, and anyone could serve any superseded build from the
    canonical live host by adding a line to a request.
    """
    scope = await _drive(path, host=host, extra_headers=[(b"x-app-release", b"r1")])
    assert all(key != b"x-app-release" for key, _ in scope["headers"])


@pytest.mark.asyncio
async def test_a_client_supplied_slug_cannot_beat_the_host():
    """Starlette resolves a repeated header to the FIRST occurrence, so the
    middleware has to replace rather than append."""
    scope = await _drive(
        "/assets/app.js",
        host=b"my-app.apps.lemma.localhost:8711",
        extra_headers=[(b"x-app-public-slug", b"other-app--r1")],
    )
    slugs = [value for key, value in scope["headers"] if key == b"x-app-public-slug"]
    assert slugs == [b"my-app"]
    assert Headers(raw=scope["headers"]).get("x-app-public-slug") == "my-app"


@pytest.mark.parametrize(
    "host,path",
    [
        (b"my-app.apps.lemma.localhost:8711", "/_lemma/users/me"),
        (b"my-app.apps.lemma.localhost:8711", "/users/me"),
        (b"my-app.apps.lemma.localhost:8711", "/public/apps/assets/app.js"),
        (b"api.lemma.localhost:8711", "/public/apps/assets/app.js"),
        (b"api.lemma.localhost:8711", "/users/me"),
    ],
)
@pytest.mark.asyncio
async def test_a_client_supplied_slug_never_survives(monkeypatch, host, path):
    """Nothing upstream sets this header: every ingress passes Host through.

    It used to mean "a proxy already routed this", so on an app host it skipped
    the rewrite and reached ordinary API routes on the origin that renders
    user-authored HTML, and on any other host it chose which app to serve.
    """
    monkeypatch.setattr(settings, "app_api_via_app_origin", False)
    scope = await _drive(
        path, host=host, extra_headers=[(b"x-app-public-slug", b"other-app--r1")]
    )
    slugs = [value for key, value in scope["headers"] if key == b"x-app-public-slug"]
    if host.startswith(b"api."):
        assert slugs == []
        assert scope["path"] == path
    else:
        # Rewritten as the app's own path, labelled from the Host alone.
        assert slugs == [b"my-app"]
        assert scope["path"] == f"/public/apps{path}"


@pytest.mark.asyncio
async def test_an_apps_own_public_apps_path_is_still_its_own():
    """No proxy pre-rewrites the path any more, so `/public/apps/...` on an app
    host is a file the app ships, served under the asset endpoint like any other."""
    scope = await _drive("/public/apps/assets/app.js")
    assert scope["path"] == "/public/apps/public/apps/assets/app.js"
    assert (b"x-app-public-slug", b"my-app") in scope["headers"]


@pytest.mark.asyncio
async def test_an_apps_live_socket_reaches_the_api_through_its_own_origin():
    # Passed through untouched, `/_lemma/pods/<id>/live` matched no route and
    # the handshake was refused with a 403: an app's live updates never
    # connected on Desktop or `make dev`.
    scope = await _drive("/_lemma/pods/p1/live", kind="websocket")
    assert scope["path"] == "/pods/p1/live"
    assert scope["raw_path"] == b"/pods/p1/live"
    assert (b"x-app-public-slug", b"my-app") not in scope["headers"]


@pytest.mark.asyncio
async def test_a_socket_is_left_alone_off_an_app_host_or_with_the_door_shut(
    monkeypatch,
):
    scope = await _drive(
        "/_lemma/pods/p1/live", host=b"api.lemma.localhost:8711", kind="websocket"
    )
    assert scope["path"] == "/_lemma/pods/p1/live"
    monkeypatch.setattr(settings, "app_api_via_app_origin", False)
    scope = await _drive("/_lemma/pods/p1/live", kind="websocket")
    assert scope["path"] == "/_lemma/pods/p1/live"


@pytest.mark.asyncio
async def test_a_socket_cannot_smuggle_the_slug_header():
    scope = await _drive(
        "/pods/p1/live",
        kind="websocket",
        extra_headers=[(b"x-app-public-slug", b"other")],
    )
    assert all(key != b"x-app-public-slug" for key, _ in scope["headers"])
