"""Use-case e2e: an upgrade redeploys the app its install made, when it changed.

Real ASGI app and worker. A bundle installs a static app; the next version of
the bundle, with the app's source changed, is planned UPDATE and redeployed --
the app serves the new page under a new release. The same version again leaves
it as it is. Once somebody deploys the app themselves, the next version keeps
their deploy and says so.
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import status

from app.modules.pod_bundle.infrastructure.install_planning import (
    APP_CURRENT,
    EDITED_KEPT,
)
from app.modules.pod_bundle.tests.e2e.test_bundle_installs_e2e import (
    _apply,
    _plan,
)
from lemma_pod_bundle import pack_bundle

pytestmark = [pytest.mark.e2e, pytest.mark.worker]


def _bundle(tmp_path: Path, html: str) -> bytes:
    root = tmp_path / f"bundle-{uuid4().hex[:8]}"
    (root / "apps" / "board" / "source").mkdir(parents=True)
    (root / "pod.json").write_text(json.dumps({"name": "Shop", "format_version": 2}))
    (root / "apps" / "board" / "board.json").write_text(
        json.dumps({"name": "board", "public_slug": f"board-{uuid4().hex[:6]}"})
    )
    (root / "apps" / "board" / "source" / "index.html").write_text(html)
    return pack_bundle(root)


def _site(html: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("index.html", html)
    return buffer.getvalue()


def _app_step(planned: dict) -> dict:
    return next(
        step
        for step in planned["plan"]["steps"]
        if step["kind"] == "APP" and step["name"] == "board"
    )


async def _served(client, pod_id: str) -> tuple[str, str]:
    """The page the app serves, and the release serving it."""
    got = await client.get(f"/pods/{pod_id}/apps/board")
    assert got.status_code == status.HTTP_200_OK, got.text
    page = await client.get(f"/pods/{pod_id}/apps/board/assets")
    assert page.status_code == status.HTTP_200_OK, page.text
    return page.text, got.json()["current_release_id"]


async def _install(client, pod_id: str, zip_bytes: bytes) -> dict:
    import_id, planned = await _plan(client, pod_id, zip_bytes)
    assert planned["status"] == "AWAITING_CONFIRMATION", planned
    await _apply(client, pod_id, import_id)
    return planned


async def test_an_upgrade_redeploys_the_app_it_installed_when_its_source_changed(
    authenticated_client, test_pod, worker, tmp_path
):
    client = authenticated_client
    pod_id = test_pod["id"]

    first = await _install(client, pod_id, _bundle(tmp_path, "<h1>Board v1</h1>"))
    assert _app_step(first)["action"] == "CREATE"
    page, v1_release = await _served(client, pod_id)
    assert "Board v1" in page

    # The bundle's app changed: planned UPDATE, and the new page is served.
    second = await _install(client, pod_id, _bundle(tmp_path, "<h1>Board v2</h1>"))
    assert second["plan"]["upgrade"] is True
    assert _app_step(second)["action"] == "UPDATE"
    page, v2_release = await _served(client, pod_id)
    assert "Board v2" in page
    assert v2_release != v1_release

    # The same version again: nothing to redeploy.
    same = await _install(client, pod_id, _bundle(tmp_path, "<h1>Board v2</h1>"))
    step = _app_step(same)
    assert (step["action"], step["error"]) == ("SKIP", APP_CURRENT)
    assert await _served(client, pod_id) == (page, v2_release)

    # Somebody deploys the app themselves: theirs is kept, and the plan says so.
    upload = await client.post(
        f"/pods/{pod_id}/apps/board/bundle",
        files={
            "source_archive": ("source.zip", _site("<h1>Ours</h1>"), "application/zip"),
            "dist_archive": ("dist.zip", _site("<h1>Ours</h1>"), "application/zip"),
        },
    )
    assert upload.status_code == status.HTTP_200_OK, upload.text
    edited = await _install(client, pod_id, _bundle(tmp_path, "<h1>Board v3</h1>"))
    step = _app_step(edited)
    assert (step["action"], step["error"]) == ("SKIP", EDITED_KEPT)
    assert any("App 'board'" in warning for warning in edited["plan"]["warnings"])
    page, _ = await _served(client, pod_id)
    assert "Ours" in page

    parts = await client.get(f"/pods/{pod_id}/bundle/installed/shop")
    assert {(p["kind"], p["name"]): p["origin"] for p in parts.json()["parts"]} == {
        ("APP", "board"): "created"
    }
