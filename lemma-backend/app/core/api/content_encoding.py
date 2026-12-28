"""Gzip for the bodies this API serves whole, and the entity tags that go with it.

Nothing between the API and a browser compresses for it: the load balancer
passes a body through as it was written. So what is worth compressing is
compressed here, by the routes that serve files. Not by a middleware, which
would also meet the streams, sockets and downloads that must not be buffered.

Gzip and identity are different bytes, so one strong entity tag cannot name both
(RFC 9110 8.8.3). A gzipped body's tag is the file's own with ``-gzip`` inside
the quotes.
"""

from __future__ import annotations

import gzip
import re

from starlette.requests import Request

_GZIP_TAG_END = re.compile(r'-gzip"')

#: Under this a body already fits the packets its headers need.
_MIN_GZIP_BYTES = 1024
#: 6, not 9: about a third of the time, for a body barely larger.
_GZIP_LEVEL = 6

#: What shrinks, beyond ``text/*`` and the ``+json`` and ``+xml`` families.
#: Images, video, archives and WOFF fonts are compressed already.
_COMPRESSIBLE_TYPES = frozenset(
    {
        "application/javascript",
        "application/json",
        "application/wasm",
        "application/xml",
        "font/otf",
        "font/ttf",
    }
)


def _quality(params: str) -> float:
    for param in params.split(";"):
        key, _, value = param.strip().partition("=")
        if key.strip().lower() == "q":
            try:
                return float(value.strip())
            except ValueError:
                return 0.0
    return 1.0


def accepts_gzip(request: Request) -> bool:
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


def worth_gzipping(media_type: str, body: bytes) -> bool:
    kind = media_type.partition(";")[0].strip().lower()
    return len(body) >= _MIN_GZIP_BYTES and (
        kind.startswith("text/")
        or kind.endswith(("+json", "+xml"))
        or kind in _COMPRESSIBLE_TYPES
    )


def gzip_body(body: bytes) -> bytes:
    """The same bytes for the same body on every replica (``mtime=0``)."""
    return gzip.compress(body, compresslevel=_GZIP_LEVEL, mtime=0)


def gzip_etag(etag: str) -> str:
    """The tag of the gzipped form of what the quoted ``etag`` names."""
    return f'{etag[:-1]}-gzip"'


def file_if_none_match(request: Request) -> str | None:
    """``If-None-Match`` with each gzipped tag read as the file's own.

    The routes compare tags before they read a file, when nothing has said yet
    whether it will be compressed. A caller that refuses gzip keeps the header
    as sent, so a gzipped copy it could not use is never confirmed to it.
    """
    header = request.headers.get("if-none-match")
    if header is None or not accepts_gzip(request):
        return header
    return _GZIP_TAG_END.sub('"', header)


def confirmed_etag(request: Request, etag: str) -> str:
    """The tag a 304 carries: the one naming the copy the caller holds."""
    gzipped = gzip_etag(etag)
    held = request.headers.get("if-none-match", "")
    return gzipped if accepts_gzip(request) and gzipped in held else etag
