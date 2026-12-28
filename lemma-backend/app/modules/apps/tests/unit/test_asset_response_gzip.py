"""An app's files go out compressed to a caller that can take them so."""

from __future__ import annotations

import gzip

import pytest
from starlette.requests import Request

from app.core.api.html_response import PRIVATE_FILE_MAX_AGE_SECONDS
from app.modules.apps.api.asset_response import app_asset_response
from app.modules.apps.config import AppsSettings
from app.modules.apps.domain.entities import AppAssetDocument

pytestmark = pytest.mark.asyncio

_SCRIPT = "console.log('ünïcode');\n" * 400


def _request(**headers: str) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/assets/app.js",
            "headers": [
                (name.replace("_", "-").encode(), value.encode())
                for name, value in headers.items()
            ],
        }
    )


def _script(**extra) -> AppAssetDocument:
    fields = {
        "content": _SCRIPT,
        "media_type": "application/javascript",
        "etag": '"v1"',
    } | extra
    return AppAssetDocument(**fields)


async def test_a_script_is_gzipped_under_a_tag_of_its_own():
    response = await app_asset_response(
        _request(accept_encoding="gzip, deflate, br"), _script()
    )

    assert response.headers["content-encoding"] == "gzip"
    assert response.headers["etag"] == '"v1-gzip"'
    assert response.headers["vary"] == "Accept-Encoding"
    assert int(response.headers["content-length"]) == len(response.body)
    assert len(response.body) < len(_SCRIPT) / 10
    assert gzip.decompress(response.body).decode() == _SCRIPT


async def test_a_caller_that_refuses_gzip_gets_the_file_itself():
    response = await app_asset_response(_request(accept_encoding="gzip;q=0"), _script())

    assert "content-encoding" not in response.headers
    assert response.headers["etag"] == '"v1"'
    assert response.headers["vary"] == "Accept-Encoding"
    assert response.body.decode() == _SCRIPT


async def test_a_picture_is_sent_as_it_is():
    picture = b"\x89PNG" + bytes(4096)
    response = await app_asset_response(
        _request(accept_encoding="gzip"),
        _script(content=picture, media_type="image/png"),
    )

    assert "content-encoding" not in response.headers
    assert response.headers["etag"] == '"v1"'
    assert response.body == picture


async def test_compressing_leaves_the_cache_policy_and_headers_alone():
    response = await app_asset_response(
        _request(accept_encoding="gzip"),
        _script(private=True, headers={"Service-Worker-Allowed": "/"}),
        sandboxed=True,
    )

    assert response.headers["content-encoding"] == "gzip"
    assert response.headers["cache-control"] == "private, no-cache"
    assert response.headers["x-robots-tag"] == "noindex"
    assert response.headers["service-worker-allowed"] == "/"
    assert response.headers["content-security-policy"] == "sandbox"


@pytest.mark.parametrize("held", ['"v1-gzip"', '"v1"'])
async def test_a_304_confirms_the_copy_the_browser_holds(held):
    response = await app_asset_response(
        _request(accept_encoding="gzip", if_none_match=held),
        _script(content=None, not_modified=True),
    )

    assert response.status_code == 304
    assert response.headers["etag"] == held
    assert response.headers["vary"] == "Accept-Encoding"
    assert "content-encoding" not in response.headers


async def test_a_kept_file_outlasts_lost_access_by_five_minutes_at_most():
    """PS-PACK-031: the access check's own age counts against the five."""
    ttl = AppsSettings.model_fields["app_access_cache_ttl_seconds"]
    oldest_check = next(m.le for m in ttl.metadata if hasattr(m, "le"))

    assert oldest_check + PRIVATE_FILE_MAX_AGE_SECONDS <= 5 * 60
