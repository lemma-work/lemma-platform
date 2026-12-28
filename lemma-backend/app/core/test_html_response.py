"""Unit tests for the shared HTML asset response builders."""

from __future__ import annotations

from uuid import uuid4

from app.core.api.html_response import (
    build_asset_response,
    build_injected_html_response,
)


def test_injected_html_response_injects_config_and_no_store():
    pod_id = uuid4()
    resp = build_injected_html_response(
        "<html><head></head><body>x</body></html>", pod_id
    )
    body = resp.body.decode()
    assert "data-lemma-runtime-config" in body
    assert str(pod_id) in body
    assert resp.headers["cache-control"] == "no-store"
    assert resp.media_type == "text/html; charset=utf-8"


def test_injected_html_response_custom_cache_control():
    resp = build_injected_html_response(
        "<html></html>", uuid4(), cache_control="public, max-age=60"
    )
    assert resp.headers["cache-control"] == "public, max-age=60"


def test_asset_response_entrypoint_is_no_cache_with_etag():
    resp = build_asset_response(
        content=b"<html></html>",
        media_type="text/html",
        etag='"v1"',
        is_entrypoint=True,
    )
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "public, no-cache"
    assert resp.headers["etag"] == '"v1"'


def test_asset_response_static_is_immutable():
    resp = build_asset_response(
        content=b"console.log(1)",
        media_type="application/javascript",
        etag='"v1"',
        is_entrypoint=False,
    )
    assert "immutable" in resp.headers["cache-control"]


def test_asset_response_html_page_revalidates():
    """A bundler hashes script names, never a page's: `report.html` is reused."""
    for not_modified in (False, True):
        resp = build_asset_response(
            content=None if not_modified else b"<html></html>",
            media_type="text/html",
            etag='"r7"',
            is_entrypoint=False,
            not_modified=not_modified,
        )
        assert resp.headers["cache-control"] == "public, no-cache"
        assert resp.headers["etag"] == '"r7"'


def test_asset_response_not_modified_returns_304():
    resp = build_asset_response(
        content=None,
        media_type="text/html",
        etag='"v1"',
        is_entrypoint=True,
        not_modified=True,
    )
    assert resp.status_code == 304
    assert resp.headers["etag"] == '"v1"'


def test_private_hashed_file_is_reused_for_minutes_by_that_browser_only():
    for not_modified in (False, True):
        resp = build_asset_response(
            content=None if not_modified else b"console.log(1)",
            media_type="application/javascript",
            etag='"v1"',
            is_entrypoint=False,
            not_modified=not_modified,
            private=True,
            name_has_hash=True,
        )
        assert resp.headers["cache-control"] == "private, max-age=240"
        assert resp.headers["x-robots-tag"] == "noindex"


def test_only_how_a_private_app_looks_and_runs_is_reused():
    """A hashed data file or document is what the app knows: asked for each time."""
    reused = ("text/css", "text/javascript; charset=utf-8", "image/png", "font/woff2")
    asked_for = (
        "application/json",
        "application/xhtml+xml",
        "application/pdf",
        "text/csv",
        "application/octet-stream",
    )
    for media_types, expected in (
        (reused, "private, max-age=240"),
        (asked_for, "private, no-cache"),
    ):
        for media_type in media_types:
            for not_modified in (False, True):
                resp = build_asset_response(
                    content=None if not_modified else b"x",
                    media_type=media_type,
                    etag='"v1"',
                    is_entrypoint=False,
                    not_modified=not_modified,
                    private=True,
                    name_has_hash=True,
                )
                assert resp.headers["cache-control"] == expected, media_type


def test_private_page_revalidates_whatever_its_name():
    """The page is what refuses someone who lost access: it is always asked for."""
    for media_type, is_entrypoint in (
        ("text/html", False),
        ("application/octet-stream", True),
    ):
        resp = build_asset_response(
            content=b"<html></html>",
            media_type=media_type,
            etag='"v1"',
            is_entrypoint=is_entrypoint,
            private=True,
            name_has_hash=True,
        )
        assert resp.headers["cache-control"] == "private, no-cache"


def test_private_asset_revalidates_and_keeps_its_etag():
    for not_modified in (False, True):
        resp = build_asset_response(
            content=None if not_modified else b"console.log(1)",
            media_type="application/javascript",
            etag='"v1"',
            is_entrypoint=False,
            not_modified=not_modified,
            private=True,
        )
        assert resp.headers["cache-control"] == "private, no-cache"
        assert resp.headers["x-robots-tag"] == "noindex"
        assert resp.headers["etag"] == '"v1"'
