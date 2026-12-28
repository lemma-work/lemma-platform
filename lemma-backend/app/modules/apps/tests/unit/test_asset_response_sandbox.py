"""An app's HTML read from the API's own host never runs there (H20).

On the API's origin the app's script would be indistinguishable from the
viewer's own requests, so its pod pin (``core/app_pin``) would not hold.
"""

from __future__ import annotations

import pytest
from starlette.requests import Request

from app.modules.apps.api.asset_response import app_asset_response
from app.modules.apps.domain.entities import AppAssetDocument


pytestmark = pytest.mark.asyncio

_REQUEST = Request({"type": "http", "method": "GET", "path": "/", "headers": []})


def _asset(**extra) -> AppAssetDocument:
    return AppAssetDocument(
        content=b"<html></html>",
        media_type="text/html",
        etag='"e"',
        is_entrypoint=True,
        **extra,
    )


async def test_app_html_on_the_api_host_is_sandboxed():
    response = await app_asset_response(_REQUEST, _asset(), sandboxed=True)

    assert response.headers["content-security-policy"] == "sandbox"


async def test_the_sandbox_keeps_the_assets_own_headers():
    response = await app_asset_response(
        _REQUEST, _asset(headers={"Service-Worker-Allowed": "/"}), sandboxed=True
    )

    assert response.headers["service-worker-allowed"] == "/"
    assert response.headers["content-security-policy"] == "sandbox"


async def test_the_app_on_its_own_host_is_not_sandboxed():
    response = await app_asset_response(_REQUEST, _asset())

    assert "content-security-policy" not in response.headers
