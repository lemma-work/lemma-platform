"""Private builds reach their intended people through their existing address."""

from __future__ import annotations

import io
from urllib.parse import urlsplit
from zipfile import ZipFile

import httpx
import pytest

from harness import Person, capability, covers, journey, proves, scenario
from harness.waiting import eventually
from journeys.packaging_and_reuse.test_app_publish import _dist_bytes

pytestmark = [journey("Packaging and reuse"), capability("Build an app")]

#: How late lost access may reach a private app, and how late it may reach the
#: files a browser is allowed to keep: PS-PACK-031's own two limits.
LOST_ACCESS_SECONDS = 60
KEPT_FILE_SECONDS = 5 * 60


async def _signs_in_to_app(
    person: Person, browser: httpx.AsyncClient, origin: str
) -> dict[str, str]:
    """The headers of ``person``'s browser once the app at ``origin`` let it in."""
    host = {"Host": urlsplit(origin).netloc, "Origin": origin}
    issued = await person.api.call(
        "POST", "/apps/access/tickets", headers={"Origin": origin}
    )
    assert issued.status_code == 200, issued.text[:300]
    redeemed = await browser.post(
        "/_lemma/app-access/redeem",
        headers=host,
        json={"ticket": issued.json()["ticket"]},
    )
    assert redeemed.status_code == 200, redeemed.text[:300]
    cookie = redeemed.cookies["__Host-lemmaAppAccess"]
    # Sent by hand: the jar would hold back a Secure cookie on a plain HTTP stack.
    browser.cookies.clear()
    return {**host, "Cookie": f"__Host-lemmaAppAccess={cookie}"}


@scenario("A private app opens at its address only for a person with access")
@proves("PS-PACK-031")
# The ticket and redeem doors are served only to the app host's own sign-in
# page, so they are not API operations; the private build is also readable here.
@covers("app.asset.root.get")
@pytest.mark.parametrize("visibility", ["POD", "PERSONAL", "RESTRICTED"])
@pytest.mark.parametrize(
    "asset_path",
    [
        "/deep/path?mode=study",
        "/reports.html?period=current",
        "/nested/index.html?period=current",
    ],
)
async def test_private_app_address_requires_app_access(
    world, run, visibility, asset_path
):
    alice = await world.person("daniel")
    outsider = await world.person("hannah")
    pod = await alice.creates_a_pod(named=run.name("pod"))
    app = await alice.api.post(
        f"/pods/{pod['id']}/apps",
        json={"name": run.name("app"), "visibility": visibility},
    )
    archive = io.BytesIO(_dist_bytes())
    with ZipFile(archive, "a") as bundle:
        for path in ["reports.html", "nested/index.html"]:
            bundle.writestr(path, "<html><body>scenario</body></html>")
    uploaded = await alice.api.call(
        "POST",
        f"/pods/{pod['id']}/apps/{app['name']}/bundle",
        files={"dist_archive": ("dist.zip", archive.getvalue(), "application/zip")},
    )
    assert uploaded.status_code == 200, uploaded.text[:300]
    url = uploaded.json()["app"]["url"]
    assert url and url.startswith("https://"), "This scenario needs hosted HTTPS app URLs"
    host = urlsplit(url).netloc
    origin = f"https://{host}"
    headers = {"Host": host, "Origin": origin}
    async with httpx.AsyncClient(base_url=world.base_url, timeout=15) as browser:
        gate = await browser.get(asset_path, headers={**headers, "Accept": "text/html"})
        assert gate.status_code == 401 and "Opening this app" in gate.text
        assert "<body>scenario</body>" not in gate.text

        denied = await outsider.api.call(
            "POST", "/apps/access/tickets", headers={"Origin": origin}
        )
        assert denied.status_code == 404 and app["name"] not in denied.text
        signed_in = await _signs_in_to_app(alice, browser, origin)
        opened = await browser.get(asset_path, headers=signed_in)
        assert opened.status_code == 200 and "<body>scenario</body>" in opened.text
        assert opened.headers["cache-control"] == "private, no-cache"
        unchanged = await browser.get(
            asset_path,
            headers={**signed_in, "If-None-Match": opened.headers["etag"]},
        )
        assert unchanged.status_code == 304

    in_workspace = await alice.api.call(
        "GET", f"/pods/{pod['id']}/apps/{app['name']}/assets"
    )
    assert in_workspace.status_code == 200
    assert in_workspace.headers["cache-control"] == "private, no-cache"


@scenario("Someone removed from a pod keeps none of its app but the look of it")
@proves("PS-PACK-031")
@covers("app.asset.root.get", "pod.member.remove")
async def test_lost_access_reaches_a_private_apps_files(world, run):
    """What a browser may keep is said in the answer, since no server can take
    it back: only how the app looks and runs, and not for long. Everything else
    is asked for each time, and refused once the person is out."""
    priya = await world.person("priya")
    sofia = await world.person("sofia")
    pod = await priya.creates_a_pod(named=run.name("pod"))
    await priya.adds(sofia, to_pod=pod, as_role="POD_VIEWER")
    app = await priya.api.post(
        f"/pods/{pod['id']}/apps", json={"name": run.name("app"), "visibility": "POD"}
    )
    kept = "/assets/index-CNOd4Umr.js"
    asked_for = ("/", "/assets/styles.css", "/assets/prices-CNOd4Umr.json")
    archive = io.BytesIO(_dist_bytes())
    with ZipFile(archive, "a") as bundle:
        for path in (kept, *asked_for[1:]):
            bundle.writestr(path.removeprefix("/"), '"scenario"')
    uploaded = await priya.api.call(
        "POST",
        f"/pods/{pod['id']}/apps/{app['name']}/bundle",
        files={"dist_archive": ("dist.zip", archive.getvalue(), "application/zip")},
    )
    assert uploaded.status_code == 200, uploaded.text[:300]
    origin = "https://" + urlsplit(uploaded.json()["app"]["url"]).netloc

    async with httpx.AsyncClient(base_url=world.base_url, timeout=15) as browser:
        signed_in = await _signs_in_to_app(sofia, browser, origin)
        opened = {
            path: await browser.get(path, headers=signed_in)
            for path in (kept, *asked_for)
        }
        for path, answer in opened.items():
            assert answer.status_code == 200, (path, answer.text[:300])
        for path in asked_for:
            assert opened[path].headers["cache-control"] == "private, no-cache", path
        scope, _, max_age = opened[kept].headers["cache-control"].partition(", max-age=")
        assert scope == "private"
        assert 0 < int(max_age) <= KEPT_FILE_SECONDS - LOST_ACCESS_SECONDS

        await priya.removes_member(
            await priya.membership_of(sofia, in_pod=pod), from_pod=pod
        )
        await eventually(
            lambda: browser.get("/", headers=signed_in),
            lambda answer: answer.status_code == 401,
            describe="the app to refuse sofia after she was removed from its pod",
            # The few seconds are for asking, once the minute is up.
            timeout=LOST_ACCESS_SECONDS + 5,
            interval=1.0,
        )
        # A browser that asks whether its copy is still good is told nothing.
        for path, before in opened.items():
            refused = await browser.get(
                path, headers={**signed_in, "If-None-Match": before.headers["etag"]}
            )
            assert refused.status_code == 401, (path, refused.status_code)
            assert "scenario" not in refused.text, path
