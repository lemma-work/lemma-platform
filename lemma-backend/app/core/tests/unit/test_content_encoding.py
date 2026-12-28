"""Gzip negotiation for the routes that serve files whole."""

from __future__ import annotations

import pytest
from starlette.requests import Request

from app.core.api.content_encoding import (
    accepts_gzip,
    confirmed_etag,
    file_if_none_match,
    worth_gzipping,
)


def _request(**headers: str) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [
                (name.replace("_", "-").encode(), value.encode())
                for name, value in headers.items()
            ],
        }
    )


@pytest.mark.parametrize(
    ("accept_encoding", "accepted"),
    [
        ("gzip, deflate, br, zstd", True),
        ("*;q=1, gzip;q=0", False),
        ("gzip;q=0, *;q=1", False),
        ("gzip;q=0.000", False),
        ("gzip; q=0.5", True),
        ("gzip;q=nonsense", False),
        ("br, *", True),
        ("*;q=0", False),
        ("identity", False),
    ],
)
def test_gzip_follows_its_own_quality_before_the_wildcard(accept_encoding, accepted):
    assert accepts_gzip(_request(accept_encoding=accept_encoding)) is accepted


def test_no_accept_encoding_is_not_gzip():
    assert accepts_gzip(_request()) is False


@pytest.mark.parametrize(
    ("media_type", "size", "worth"),
    [
        ("application/javascript", 4096, True),
        ("text/html; charset=utf-8", 4096, True),
        ("application/manifest+json", 4096, True),
        ("image/svg+xml", 4096, True),
        ("application/javascript", 100, False),
        ("image/png", 4096, False),
        ("font/woff2", 4096, False),
        ("application/octet-stream", 4096, False),
    ],
)
def test_only_text_big_enough_to_shrink_is_compressed(media_type, size, worth):
    assert worth_gzipping(media_type, b"a" * size) is worth


def test_a_gzipped_tag_is_read_as_the_files_own():
    held = _request(
        accept_encoding="gzip", if_none_match='"other", W/"v1-gzip", "v2-gzip"'
    )

    assert file_if_none_match(held) == '"other", W/"v1", "v2"'
    assert file_if_none_match(_request(accept_encoding="gzip")) is None


def test_a_caller_refusing_gzip_is_not_told_its_gzipped_copy_is_good():
    held = _request(accept_encoding="identity", if_none_match='"v1-gzip"')

    assert file_if_none_match(held) == '"v1-gzip"'
    assert confirmed_etag(held, '"v1"') == '"v1"'


def test_a_304_names_the_copy_the_caller_holds():
    gzipped = _request(accept_encoding="gzip", if_none_match='W/"v1-gzip"')
    plain = _request(accept_encoding="gzip", if_none_match='"v1"')

    assert confirmed_etag(gzipped, '"v1"') == '"v1-gzip"'
    assert confirmed_etag(plain, '"v1"') == '"v1"'
