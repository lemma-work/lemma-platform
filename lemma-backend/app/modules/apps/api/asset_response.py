"""Adapt a ``AppAssetDocument`` onto the shared HTML asset response builder."""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import Response

from app.core.api.content_encoding import (
    accepts_gzip,
    confirmed_etag,
    gzip_body,
    gzip_etag,
    worth_gzipping,
)
from app.core.api.html_response import build_asset_response
from app.core.concurrency.offload import run_blocking
from app.modules.apps.domain.entities import AppAssetDocument

#: An app's files read from the API's own host (``/pods/{pod_id}/apps/{name}/
#: assets``) are for downloading and inspecting, never for running. Opened there,
#: the app's script would run as the API's own origin -- whose same-origin
#: requests the API cannot tell from the viewer's own, so the app's pod pin
#: (H20, ``core/app_pin``) would not hold. ``sandbox`` gives the document an
#: opaque origin and no scripts; the app runs on its own host.
API_HOST_SANDBOX = {"Content-Security-Policy": "sandbox"}


async def app_asset_response(
    request: Request, asset: AppAssetDocument, *, sandboxed: bool = False
) -> Response:
    """The asset as this caller can take it: gzipped if that helps and it may be.

    Compressed for each download, not kept: a browser that has the file
    revalidates it to a 304 or does not ask, so a body goes out about once per
    browser per release.
    """
    content = asset.content
    if isinstance(content, str):
        content = content.encode("utf-8")
    etag = asset.etag
    # On every answer, the uncompressed ones and the 304s too: a cache that saw
    # one of those without it would hand the copy it has to anybody.
    headers = {**(asset.headers or {}), "Vary": "Accept-Encoding"}
    if sandboxed:
        headers |= API_HOST_SANDBOX
    if asset.not_modified:
        etag = confirmed_etag(request, etag) if etag else None
    elif (
        content is not None
        and accepts_gzip(request)
        and worth_gzipping(asset.media_type, content)
    ):
        content = await run_blocking(gzip_body, content, limiter="cpu_bound")
        etag = gzip_etag(etag) if etag else None
        headers["Content-Encoding"] = "gzip"
    return build_asset_response(
        content=content,
        media_type=asset.media_type,
        etag=etag,
        is_entrypoint=asset.is_entrypoint,
        not_modified=asset.not_modified,
        extra_headers=headers,
        private=asset.private,
        name_has_hash=asset.name_has_hash,
    )
