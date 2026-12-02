"""An optional nullable body left out is sent as no body, not as ``UNSET``.

The generator writes ``_kwargs["json"] = body`` for these endpoints, so before
the transport settled it, an omitted body reached httpx as the sentinel and
failed to serialise -- ``lemma workflows run`` crashed before any request.
These go through the real generated modules and a real transport; only the
network is replaced.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

import httpx

from lemma_sdk.resources.orgs import Orgs
from lemma_sdk.resources.workflows import PodWorkflows
from lemma_sdk.transport import LemmaTransport

POD = uuid4()
ORG = uuid4()
RUN = str(uuid4())


def _wired(
    seen: list[httpx.Request], respond: Callable[[httpx.Request], httpx.Response]
) -> LemmaTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return respond(request)

    transport = LemmaTransport(base_url="https://api.test", token="tok", max_retries=0)
    transport.generated.set_httpx_client(
        httpx.Client(
            base_url="https://api.test", transport=httpx.MockTransport(handler)
        )
    )
    return transport


def _run(_: httpx.Request) -> httpx.Response:
    return httpx.Response(
        201,
        json={
            "id": RUN,
            "user_id": str(uuid4()),
            "workflow_id": str(uuid4()),
            "workflow_name": "triage",
            "status": "RUNNING",
            "pod_id": str(POD),
        },
    )


def test_create_run_without_about_sends_no_body() -> None:
    seen: list[httpx.Request] = []
    workflows = PodWorkflows(_wired(seen, _run), pod_id=POD)

    workflows.create_run("triage")

    assert len(seen) == 1
    assert seen[0].method == "POST"
    assert seen[0].url.path == f"/pods/{POD}/workflows/triage/runs"
    assert seen[0].content == b""


def test_create_run_with_about_still_sends_it() -> None:
    seen: list[httpx.Request] = []
    workflows = PodWorkflows(_wired(seen, _run), pod_id=POD)
    record = uuid4()

    workflows.create_run("triage", about=("tickets", str(record)))

    assert json.loads(seen[0].content) == {
        "about": {"table": "tickets", "record_id": str(record)}
    }


def _seen(_: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"seen_at": datetime.now(timezone.utc).isoformat()})


def test_mark_home_seen_without_a_time_sends_no_body() -> None:
    seen: list[httpx.Request] = []
    orgs = Orgs(_wired(seen, _seen))

    orgs.mark_home_seen(str(ORG))

    assert seen[0].method == "PUT"
    assert seen[0].content == b""
