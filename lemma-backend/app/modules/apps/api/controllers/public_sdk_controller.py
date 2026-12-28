"""Public browser-SDK controller — serves the bundled Lemma client and the
opt-in UI bundle (unauthenticated).

No-build HTML apps cannot npm-import the SDK, so they load it from
``GET /public/sdk/lemma-client.js`` (exposes ``window.LemmaClient`` and reads
the host-injected ``window.__LEMMA_CONFIG__``). The opt-in web components
(``<lemma-agent-task>`` / ``<lemma-agent-thread>``) load alongside it from
``GET /public/sdk/lemma-ui.js`` — kept a separate request so the client bundle
stays lean for apps that don't need the components.
"""

from __future__ import annotations

import gzip
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from app.core.config import settings

router = APIRouter(
    prefix="/public/sdk",
    tags=["Public SDK"],
    redirect_slashes=False,
)

# Fixed URL: no-cache (revalidate) so a rebuilt bundle is never pinned. The
# ETag makes that revalidation a 304 instead of the whole bundle again.
_CACHE_CONTROL = "public, no-cache"


@dataclass(frozen=True)
class _Bundle:
    body: bytes
    gzipped: bytes
    etag: str
    gzipped_etag: str


# (path, mtime) -> bundle. Bundles live at fixed URLs, so we cache each read and
# invalidate per-path when the file changes on disk (dev rebuilds on startup).
_bundle_cache: dict[tuple[str, float], _Bundle] = {}


def _load_bundle(bundle_path: Path | None, *, label: str) -> _Bundle:
    if bundle_path is None:
        raise HTTPException(status_code=404, detail=f"{label} not available")

    mtime = bundle_path.stat().st_mtime
    key = (str(bundle_path), mtime)
    cached = _bundle_cache.get(key)
    if cached is not None:
        return cached

    data = bundle_path.read_bytes()
    # Compressed once per file version, here rather than per request or by a
    # middleware: the load balancer in front of the API passes bodies through
    # as they are, and the client bundle is about a megabyte uncompressed.
    # Level 6, not 9: 12 ms on the event loop instead of 38, for 2 KB more.
    # mtime=0 keeps the bytes the same on every replica. Each encoding has
    # its own strong tag: the two are different bytes (RFC 9110 8.8.3).
    digest = hashlib.sha256(data).hexdigest()[:32]
    bundle = _Bundle(
        body=data,
        gzipped=gzip.compress(data, compresslevel=6, mtime=0),
        etag=f'"{digest}"',
        gzipped_etag=f'"{digest}-gzip"',
    )
    # Drop stale entries for THIS path (older mtimes); keep other bundles cached.
    for existing in [k for k in _bundle_cache if k[0] == str(bundle_path)]:
        del _bundle_cache[existing]
    _bundle_cache[key] = bundle
    return bundle


def _quality(params: str) -> float:
    for param in params.split(";"):
        key, _, value = param.strip().partition("=")
        if key.strip().lower() == "q":
            try:
                return float(value.strip())
            except ValueError:
                return 0.0
    return 1.0


def _accepts_gzip(request: Request) -> bool:
    """Whether gzip is acceptable: its own entry decides, `*` only without one."""
    wildcard: float | None = None
    for part in request.headers.get("accept-encoding", "").split(","):
        name, _, params = part.strip().partition(";")
        name = name.strip().lower()
        if name in {"gzip", "x-gzip"}:
            return _quality(params) > 0
        if name == "*":
            wildcard = _quality(params)
    return wildcard is not None and wildcard > 0


# One entity tag in an If-None-Match list: commas may sit inside the quotes.
_ENTITY_TAG = re.compile(r'(?:W/)?("[^"]*")')


def _etag_matches(request: Request, etag: str) -> bool:
    header = request.headers.get("if-none-match")
    if not header:
        return False
    if header.strip() == "*":
        return True
    # A weak comparison is the one RFC 9110 asks of If-None-Match, so a tag a
    # proxy weakened (W/"...") still matches.
    return any(tag == etag for tag in _ENTITY_TAG.findall(header))


def _bundle_response(
    request: Request, bundle_path: Path | None, *, label: str
) -> Response:
    bundle = _load_bundle(bundle_path, label=label)
    gzipped = _accepts_gzip(request)
    etag = bundle.gzipped_etag if gzipped else bundle.etag
    headers = {"Cache-Control": _CACHE_CONTROL, "ETag": etag, "Vary": "Accept-Encoding"}
    if gzipped:
        headers["Content-Encoding"] = "gzip"
    if _etag_matches(request, etag):
        return Response(status_code=304, headers=headers)
    return Response(
        content=bundle.gzipped if gzipped else bundle.body,
        media_type="application/javascript",
        headers=headers,
    )


@router.get(
    "/lemma-client.js",
    operation_id="public.sdk.browser_client",
    summary="Get Browser SDK Bundle",
    include_in_schema=False,
)
async def get_browser_sdk(request: Request) -> Response:
    return _bundle_response(
        request, settings.resolve_browser_sdk_path(), label="Browser SDK bundle"
    )


@router.get(
    "/lemma-sdk.js",
    operation_id="public.sdk.browser_client_legacy",
    summary="Get Browser SDK Bundle (legacy alias)",
    include_in_schema=False,
)
async def get_browser_sdk_legacy(request: Request) -> Response:
    # Back-compat: conversation widgets historically loaded /public/sdk/lemma-sdk.js.
    # It serves the same unified bundle (which also exposes window.Lemma).
    return _bundle_response(
        request, settings.resolve_browser_sdk_path(), label="Browser SDK bundle"
    )


@router.get(
    "/lemma-ui.js",
    operation_id="public.sdk.browser_ui",
    summary="Get Browser UI Bundle (web components)",
    include_in_schema=False,
)
async def get_browser_ui(request: Request) -> Response:
    # Opt-in web components bundle for no-build HTML apps. Self-registers
    # <lemma-agent-task> / <lemma-agent-thread> on load; reuses window.LemmaClient
    # from the client bundle, so the app loads lemma-client.js first.
    return _bundle_response(
        request, settings.resolve_browser_ui_path(), label="Browser UI bundle"
    )
