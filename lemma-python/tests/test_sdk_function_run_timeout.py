"""A synchronous function run waits longer than the transport's default."""

from __future__ import annotations

import httpx

from lemma_sdk.resources.functions import SYNC_RUN_TIMEOUT_SECONDS
from lemma_sdk.transport import LemmaTransport


class _Response:
    status_code = 200
    headers: dict[str, str] = {}
    parsed = "ok"
    content = b""


class _Endpoint:
    def __init__(self) -> None:
        self.timeouts: list[httpx.Timeout | None] = []

    def sync_detailed(
        self, *_args: object, client: object, **_kwargs: object
    ) -> _Response:
        self.timeouts.append(client.get_httpx_client().timeout)  # type: ignore[attr-defined]
        return _Response()


def test_a_long_request_timeout_applies_to_that_request_only() -> None:
    transport = LemmaTransport(base_url="http://lemma.test", token="t", timeout=30.0)
    endpoint = _Endpoint()

    transport.call(endpoint, request_timeout=SYNC_RUN_TIMEOUT_SECONDS)
    transport.call(endpoint)

    long_one, ordinary = endpoint.timeouts
    assert long_one is not None and long_one.read == SYNC_RUN_TIMEOUT_SECONDS
    assert ordinary is not None and ordinary.read == 30.0


def test_a_shorter_request_timeout_keeps_the_shared_client() -> None:
    transport = LemmaTransport(base_url="http://lemma.test", token="t", timeout=30.0)
    endpoint = _Endpoint()

    transport.call(endpoint, request_timeout=5.0)

    assert endpoint.timeouts[0] is not None and endpoint.timeouts[0].read == 30.0
