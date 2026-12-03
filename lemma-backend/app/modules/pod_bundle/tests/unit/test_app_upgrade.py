"""An upgrade redeploys the install's own app when the bundle changed its source.

The plan sets the digest of the bundle's app source beside the one the app's
stored source path names; the apply redeploys an UPDATE step's app only while
it is still what the plan recorded (``app_redeploy``).
"""

from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path
from uuid import uuid4

import pytest

from app.core.api.uploads import upload_source_sha256
from app.modules.apps.contracts import AppEntity, AppStatus
from app.modules.apps.services.app_storage_phase import (
    source_archive_path,
    source_digest_of,
)
from app.modules.pod_bundle.domain.errors import PartKeptError
from app.modules.pod_bundle.domain.install_parts import (
    PartOrigin,
    RecordedPart,
    content_hash,
)
from app.modules.pod_bundle.domain.state import (
    PlanStep,
    StepAction,
    StepKind,
    StepStatus,
)
from app.modules.pod_bundle.infrastructure import app_source
from app.modules.pod_bundle.infrastructure.app_redeploy import (
    APP_CHANGED_SINCE_PLAN,
    APP_GONE,
    redeploy_slug,
)
from app.modules.pod_bundle.infrastructure.install_planning import (
    APP_CURRENT,
    EDITED_KEPT,
    plan_upgrade,
)
from app.modules.pod_bundle.infrastructure.part_fingerprints import (
    Fingerprint,
    app_fingerprint,
)

V1 = content_hash({"v": 1})
V2 = content_hash({"v": 2})
_POD = uuid4()
V2_HTML = "<h1>v2</h1>"


def _app_dir(root: Path, name: str, html: str) -> Path:
    resource = root / "apps" / name
    (resource / "source").mkdir(parents=True, exist_ok=True)
    (resource / "source" / "index.html").write_text(html, encoding="utf-8")
    return resource


# --- the source archive -----------------------------------------------------


def test_the_same_source_zips_to_the_same_bytes_whenever_it_was_unpacked(tmp_path):
    first = _app_dir(tmp_path / "a", "board", "<h1>v1</h1>")
    second = _app_dir(tmp_path / "b", "board", "<h1>v1</h1>")
    os.utime(first / "source" / "index.html", (1_000_000, 1_000_000))

    assert app_source.source_archive(first) == app_source.source_archive(second)
    assert app_source.source_digest(first) == app_source.source_digest(second)

    (second / "source" / "index.html").write_text("<h1>v2</h1>", encoding="utf-8")
    assert app_source.source_digest(first) != app_source.source_digest(second)


def test_a_single_html_app_and_a_dist_only_app_have_a_digest(tmp_path):
    html_app = tmp_path / "apps" / "note"
    html_app.mkdir(parents=True)
    (html_app / "html.html").write_text("<p>hi</p>", encoding="utf-8")
    with zipfile.ZipFile(io.BytesIO(app_source.source_archive(html_app))) as zf:
        assert zf.namelist() == ["index.html"]

    dist_app = tmp_path / "apps" / "widget"
    dist_app.mkdir(parents=True)
    (dist_app / "dist.zip").write_bytes(b"PK-ish")
    assert app_source.source_digest(dist_app) == upload_source_sha256(b"PK-ish")

    assert app_source.source_digest(tmp_path / "apps" / "missing") is None


def test_a_stored_source_path_names_its_digest():
    digest = upload_source_sha256(b"source")
    assert source_digest_of(source_archive_path(digest)) == digest
    assert source_digest_of(None) is None
    assert source_digest_of("elsewhere/archive.zip") is None
    assert source_digest_of(f"source/{digest}") is None


def _app(*, digest: str | None, release=None) -> AppEntity:
    return AppEntity(
        id=uuid4(),
        pod_id=_POD,
        user_id=uuid4(),
        name="board",
        public_slug="board-x",
        source_archive_path=source_archive_path(digest) if digest else None,
        current_release_id=release or uuid4(),
        status=AppStatus.READY,
    )


def test_any_deploy_changes_an_apps_fingerprint():
    digest = upload_source_sha256(b"source")
    app = _app(digest=digest)
    found = app_fingerprint(app)
    assert found is not None and found.source_digest == digest
    redeployed = app.model_copy(update={"current_release_id": uuid4()})
    assert app_fingerprint(redeployed).content_hash != found.content_hash
    assert app_fingerprint(None) is None


# --- the plan ---------------------------------------------------------------


class _Installs:
    def __init__(self, parts, current):
        self._parts = parts
        self._current = current

    async def recorded(self, bundle_key):
        return self._parts if bundle_key == "shop" else None

    async def current(self, kind, name):
        return self._current.get((kind, name))

    async def held_elsewhere(self, bundle_key, kind, name):
        return []


def _kept(name: str) -> PlanStep:
    return PlanStep(
        index=0,
        kind=StepKind.APP,
        name=name,
        action=StepAction.SKIP,
        status=StepStatus.SKIPPED,
    )


def _recorded(name: str, origin=PartOrigin.CREATED, resource_id=None):
    return RecordedPart(StepKind.APP, name, origin, V1, resource_id)


async def test_an_owned_app_is_redeployed_only_when_the_bundle_changed_it(tmp_path):
    root = tmp_path / "bundle"
    served = app_source.source_digest(_app_dir(root, "same", "<h1>v1</h1>"))
    _app_dir(root, "changed", "<h1>v2</h1>")
    _app_dir(root, "edited", "<h1>v2</h1>")
    _app_dir(root, "theirs", "<h1>v2</h1>")
    app_id = uuid4()
    installs = _Installs(
        [
            _recorded("same"),
            _recorded("changed", resource_id=app_id),
            _recorded("edited"),
            _recorded("theirs", origin=PartOrigin.ADOPTED),
        ],
        {
            (StepKind.APP, "same"): Fingerprint(None, V1, served),
            (StepKind.APP, "changed"): Fingerprint(app_id, V1, served),
            (StepKind.APP, "edited"): Fingerprint(None, V2, served),
            (StepKind.APP, "theirs"): Fingerprint(None, V1, served),
        },
    )
    steps = [_kept(name) for name in ("same", "changed", "edited", "theirs")]

    upgrade = await plan_upgrade(
        "shop", steps, installs, app_digests=app_source.bundle_source_digests(root)
    )

    same, changed, edited, theirs = steps
    assert (same.action, same.status, same.error) == (
        StepAction.SKIP,
        StepStatus.SKIPPED,
        APP_CURRENT,
    )
    assert (changed.action, changed.status) == (StepAction.UPDATE, StepStatus.PENDING)
    # What the install recorded, for the apply to check again.
    assert changed.detail["content_hash"] == V1
    assert changed.detail["resource_id"] == str(app_id)
    assert edited.action is StepAction.SKIP and edited.error == EDITED_KEPT
    assert any("App 'edited'" in warning for warning in upgrade.warnings)
    assert theirs.action is StepAction.SKIP and theirs.error is None
    assert not any("'theirs'" in warning for warning in upgrade.warnings)


async def test_without_the_bundle_an_owned_unchanged_app_is_redeployed():
    installs = _Installs(
        [_recorded("board")], {(StepKind.APP, "board"): Fingerprint(None, V1, "x")}
    )
    steps = [_kept("board")]
    await plan_upgrade("shop", steps, installs)
    assert steps[0].action is StepAction.UPDATE


# --- the apply ---------------------------------------------------------------


def _update_step(app: AppEntity) -> PlanStep:
    found = app_fingerprint(app)
    return PlanStep(
        index=0,
        kind=StepKind.APP,
        name="board",
        action=StepAction.UPDATE,
        detail={
            "owned": True,
            "content_hash": found.content_hash,
            "resource_id": str(app.id),
        },
    )


def _redeployed(app: AppEntity, source: bytes) -> AppEntity:
    return app.model_copy(
        update={
            "source_archive_path": source_archive_path(upload_source_sha256(source)),
            "current_release_id": uuid4(),
        }
    )


def test_an_update_redeploys_the_app_under_its_own_slug():
    app = _app(digest=upload_source_sha256(b"v1 source"))
    bundled = upload_source_sha256(b"v2 source")
    assert redeploy_slug(_update_step(app), app, bundled) == app.public_slug


def test_an_update_already_deployed_is_done():
    """An apply that deployed and stopped before its checkpoint: the app
    serves the bundle's source already, under a new release."""
    recorded = _app(digest=upload_source_sha256(b"v1 source"))
    deployed = _redeployed(recorded, b"v2 source")
    bundled = upload_source_sha256(b"v2 source")
    assert redeploy_slug(_update_step(recorded), deployed, bundled) is None


def test_an_app_deployed_by_somebody_since_the_plan_is_kept():
    recorded = _app(digest=upload_source_sha256(b"v1 source"))
    theirs = _redeployed(recorded, b"their source")
    bundled = upload_source_sha256(b"v2 source")
    with pytest.raises(PartKeptError, match=APP_CHANGED_SINCE_PLAN):
        redeploy_slug(_update_step(recorded), theirs, bundled)


def test_an_app_removed_since_the_plan_is_not_redeployed():
    recorded = _app(digest=upload_source_sha256(b"v1 source"))
    with pytest.raises(PartKeptError, match=APP_GONE):
        redeploy_slug(_update_step(recorded), None, upload_source_sha256(b"v2"))
