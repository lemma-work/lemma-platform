"""Unit tests for the public browser-SDK + UI bundle routes."""

from __future__ import annotations

import gzip
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.modules.apps.api.controllers import public_sdk_controller as sdk


def _request(**headers: str) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/public/sdk/lemma-client.js",
            "headers": [
                (name.replace("_", "-").encode(), value.encode())
                for name, value in headers.items()
            ],
        }
    )


@pytest.mark.asyncio
async def test_serves_sdk_bundle(tmp_path, monkeypatch):
    bundle = tmp_path / "lemma-client.js"
    bundle.write_text("window.LemmaClient = {};", encoding="utf-8")
    monkeypatch.setattr(
        sdk, "settings", SimpleNamespace(resolve_browser_sdk_path=lambda: bundle)
    )
    sdk._bundle_cache.clear()

    response = await sdk.get_browser_sdk(_request())

    assert response.status_code == 200
    assert response.media_type == "application/javascript"
    assert response.headers["cache-control"] == "public, no-cache"
    assert b"window.LemmaClient" in response.body


@pytest.mark.asyncio
async def test_missing_bundle_returns_404(monkeypatch):
    monkeypatch.setattr(
        sdk, "settings", SimpleNamespace(resolve_browser_sdk_path=lambda: None)
    )
    sdk._bundle_cache.clear()

    with pytest.raises(HTTPException) as exc:
        await sdk.get_browser_sdk(_request())
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_rereads_when_bundle_changes(tmp_path, monkeypatch):
    bundle = tmp_path / "lemma-client.js"
    bundle.write_text("v1", encoding="utf-8")
    monkeypatch.setattr(
        sdk, "settings", SimpleNamespace(resolve_browser_sdk_path=lambda: bundle)
    )
    sdk._bundle_cache.clear()

    first = await sdk.get_browser_sdk(_request())
    assert first.body == b"v1"

    # Rewrite with a newer mtime; the (path, mtime) cache key must invalidate.
    import os

    bundle.write_text("v2-updated", encoding="utf-8")
    os.utime(bundle, (bundle.stat().st_atime + 10, bundle.stat().st_mtime + 10))

    second = await sdk.get_browser_sdk(_request())
    assert second.body == b"v2-updated"


@pytest.mark.asyncio
async def test_serves_ui_bundle(tmp_path, monkeypatch):
    bundle = tmp_path / "lemma-ui.js"
    bundle.write_text(
        "customElements.define('lemma-agent-task', class {});", encoding="utf-8"
    )
    monkeypatch.setattr(
        sdk, "settings", SimpleNamespace(resolve_browser_ui_path=lambda: bundle)
    )
    sdk._bundle_cache.clear()

    response = await sdk.get_browser_ui(_request())

    assert response.status_code == 200
    assert response.media_type == "application/javascript"
    assert b"lemma-agent-task" in response.body


@pytest.mark.asyncio
async def test_missing_ui_bundle_returns_404(monkeypatch):
    monkeypatch.setattr(
        sdk, "settings", SimpleNamespace(resolve_browser_ui_path=lambda: None)
    )
    sdk._bundle_cache.clear()

    with pytest.raises(HTTPException) as exc:
        await sdk.get_browser_ui(_request())
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_client_and_ui_bundles_coexist_in_cache(tmp_path, monkeypatch):
    """Serving one bundle must not evict the other from the shared cache."""
    client = tmp_path / "lemma-client.js"
    client.write_text("CLIENT", encoding="utf-8")
    ui = tmp_path / "lemma-ui.js"
    ui.write_text("UI", encoding="utf-8")
    monkeypatch.setattr(
        sdk,
        "settings",
        SimpleNamespace(
            resolve_browser_sdk_path=lambda: client,
            resolve_browser_ui_path=lambda: ui,
        ),
    )
    sdk._bundle_cache.clear()

    assert (await sdk.get_browser_sdk(_request())).body == b"CLIENT"
    assert (await sdk.get_browser_ui(_request())).body == b"UI"
    # Both reads should now be cached under distinct (path, mtime) keys.
    assert len(sdk._bundle_cache) == 2
    assert (await sdk.get_browser_sdk(_request())).body == b"CLIENT"


def test_gzips_for_a_browser_that_accepts_it(tmp_path):
    """The load balancer passes bodies through as they are: a megabyte of SDK
    went over the wire uncompressed on every app's first load."""
    bundle = tmp_path / "lemma-client.js"
    bundle.write_text("window.LemmaClient = {};" * 200, encoding="utf-8")

    def serve(request):
        return sdk._bundle_response(request, bundle, label="SDK")

    response = serve(_request(accept_encoding="gzip, deflate, br"))

    assert response.headers["content-encoding"] == "gzip"
    assert response.headers["vary"] == "Accept-Encoding"
    assert gzip.decompress(response.body) == bundle.read_bytes()
    assert len(response.body) < len(bundle.read_bytes()) / 10

    refused = serve(_request(accept_encoding="gzip;q=0"))
    assert "content-encoding" not in refused.headers
    assert refused.body == bundle.read_bytes()


def test_revalidation_with_the_same_etag_is_a_304(tmp_path):
    """`no-cache` revalidates every load; without a validator each of those
    downloaded the bundle again."""
    bundle = tmp_path / "lemma-client.js"
    bundle.write_text("v1", encoding="utf-8")

    def serve(request):
        return sdk._bundle_response(request, bundle, label="SDK")

    first = serve(_request())
    etag = first.headers["etag"]
    assert etag.startswith('"') and etag.endswith('"')

    again = serve(_request(if_none_match=etag))
    assert again.status_code == 304
    assert again.body == b""
    assert again.headers["etag"] == etag
    weakened = serve(_request(if_none_match=f"W/{etag}"))
    assert weakened.status_code == 304

    import os

    bundle.write_text("v2", encoding="utf-8")
    os.utime(bundle, (bundle.stat().st_atime + 10, bundle.stat().st_mtime + 10))
    rebuilt = serve(_request(if_none_match=etag))
    assert rebuilt.status_code == 200
    assert rebuilt.body == b"v2"
    assert rebuilt.headers["etag"] != etag


def test_each_encoding_has_its_own_strong_etag(tmp_path):
    """Gzip and identity are different bytes, so one strong tag cannot name both."""
    bundle = tmp_path / "lemma-client.js"
    bundle.write_text("v1", encoding="utf-8")

    plain = sdk._bundle_response(_request(), bundle, label="SDK")
    zipped = sdk._bundle_response(_request(accept_encoding="gzip"), bundle, label="SDK")

    assert plain.headers["etag"] != zipped.headers["etag"]
    # A tag cached for one encoding does not revalidate the other.
    crossed = sdk._bundle_response(
        _request(accept_encoding="gzip", if_none_match=plain.headers["etag"]),
        bundle,
        label="SDK",
    )
    assert crossed.status_code == 200
    same = sdk._bundle_response(
        _request(accept_encoding="gzip", if_none_match=zipped.headers["etag"]),
        bundle,
        label="SDK",
    )
    assert same.status_code == 304


@pytest.mark.parametrize(
    ("accept_encoding", "gzipped"),
    [
        ("*;q=1, gzip;q=0", False),
        ("gzip;q=0, *;q=1", False),
        ("gzip;q=0.000", False),
        ("gzip; q=0.5", True),
        ("br, *", True),
        ("*;q=0", False),
        ("identity", False),
    ],
)
def test_gzip_follows_its_own_quality_before_the_wildcard(accept_encoding, gzipped):
    assert sdk._accepts_gzip(_request(accept_encoding=accept_encoding)) is gzipped


@pytest.mark.parametrize(
    ("if_none_match", "matches"),
    [
        ('"a,*,b"', False),
        ('"other", "tag"', True),
        ('W/"tag"', True),
        ("*", True),
        ('"other"', False),
    ],
)
def test_if_none_match_reads_whole_entity_tags(if_none_match, matches):
    request = _request(if_none_match=if_none_match)
    assert sdk._etag_matches(request, '"tag"') is matches
