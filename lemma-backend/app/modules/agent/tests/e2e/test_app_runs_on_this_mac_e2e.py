"""A private app's page working on the person's own Mac, through the real host.

On Desktop with the Linux sandbox off, `me` is the Mac: the same routes, sent
by a browser on the app's address, reach the real ``lemma-agent-host`` and run
under its Seatbelt profile. An app is held to the same rule there as in a
sandbox (``workspace/domain/machine_access.AppStanding``); what bounds it on
the Mac is what bounds every command Lemma runs there. The sandbox's side of
this is ``workspace/tests/e2e/test_app_runs_on_machines_e2e``.
"""

from __future__ import annotations

import asyncio
import json
import os
import platform
import shutil
from collections.abc import AsyncIterator
from functools import partial
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from pydantic import SecretStr
from starlette import status
from websockets.asyncio.client import connect

from app.core.authorization.tests.e2e import test_app_pin_e2e as pin
from app.core.config import settings
from app.modules.agent.agent_host.control.host_execution import host_execution_host_id
from app.modules.agent.tests.e2e import test_host_execution_binary_e2e as host
from app.modules.identity.config import identity_settings
from app.modules.test_support.e2e.live_socket import ws_url
from app.modules.test_support.e2e.waiters import eventually
from app.modules.workspace.config import workspace_settings
from app.modules.workspace.services.sandbox_composition import reset_sandbox_service

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.local_cli,
    pytest.mark.skipif(
        platform.system() != "Darwin" or shutil.which("sandbox-exec") is None,
        reason="host execution runs under Seatbelt, which only macOS has",
    ),
]

app_hosts = pin.app_hosts
browser = pin.browser
world = pin.world


@pytest_asyncio.fixture
async def page(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    backend_server: dict[str, str],
    authenticated_client: AsyncClient,
    world,
) -> AsyncIterator[dict]:
    """The editor's app open in front of the owner, whose machine is this Mac.

    Configured as Desktop configures it with its VM off: callbacks named by the
    address only the VM resolves, and the Mac's own beside it.
    """
    base_url = backend_server["host_base_url"]
    for target, name, value in (
        (identity_settings, "deployment_kind", "desktop"),
        (workspace_settings, "provider", "lemma_local"),
        (workspace_settings, "local_vm_enabled", False),
        (workspace_settings, "local_runtime_cli", "/usr/bin/false"),
        (workspace_settings, "runtime_credential_key", "k" * 32),
        (
            workspace_settings,
            "workspace_callback_api_url",
            "http://host.lemma.internal:8711",
        ),
        (settings, "cli_api_url", base_url),
    ):
        monkeypatch.setattr(target, name, value)
    await reset_sandbox_service()
    minted = await authenticated_client.post(
        "/me/runtime/agent-host-pairings", json={"display_name": "this mac"}
    )
    assert minted.is_success, minted.text
    async with host._running_host(
        tmp_path, base_url, SecretStr(minted.json()["pairing_code"])
    ) as (root, _process):
        await eventually(
            label="host_execution reported by the real host",
            probe=partial(host_execution_host_id, UUID(world["owner"]["id"])),
            done=lambda found: found is not None,
            timeout_seconds=60,
        )
        yield {
            "headers": pin._from_app(world["origin"], world["owner"]),
            "server": backend_server,
            "root": root,
        }
    await reset_sandbox_service()


async def _start(browser: AsyncClient, page: dict, command: str, **extra) -> str:
    started = await browser.post(
        "/machines/me/processes",
        headers=page["headers"],
        json={"command": command, **extra},
    )
    assert started.status_code == status.HTTP_201_CREATED, started.text
    return started.json()["id"]


async def _run(browser: AsyncClient, page: dict, command: str) -> str:
    process_id, text, after = await _start(browser, page, command), "", 0
    for _ in range(30):
        read = await browser.get(
            f"/machines/me/processes/{process_id}/output",
            headers=page["headers"],
            params={"after": after, "wait_seconds": 2},
        )
        assert read.status_code == status.HTTP_200_OK, read.text
        body = read.json()
        text += "".join(chunk["data"] for chunk in body["chunks"])
        after = body["next_sequence"]
        if body["exit_code"] is not None:
            return text
    raise AssertionError(f"{command!r} never finished: {text}")


async def test_an_app_runs_and_types_into_a_program_on_the_mac(page, browser) -> None:
    assert "Darwin" in await _run(browser, page, "uname && echo hi > from-app.txt")
    assert (page["root"] / "from-app.txt").read_text() == "hi\n"

    process_id = await _start(
        browser,
        page,
        "echo ready; while read line; do echo ran $((line)); done",
        tty={"cols": 80, "rows": 24},
    )
    # Typed once it is listening: a shell still starting up drops what comes first.
    seen, typed = "", False
    async with connect(
        ws_url(page["server"], f"/machines/me/processes/{process_id}/stream"),
        additional_headers=page["headers"],
    ) as socket:
        while "ran 42" not in seen:
            try:
                message = json.loads(await asyncio.wait_for(socket.recv(), 30))
            except TimeoutError:
                raise AssertionError(f"no answer to what was typed: {seen!r}") from None
            assert message["type"] == "output", (message, seen)
            seen += message["data"]
            if "ready" in seen and not typed:
                typed = True
                await socket.send(json.dumps({"type": "input", "data": "6*7\n"}))

    stopped = await browser.delete(
        f"/machines/me/processes/{process_id}", headers=page["headers"]
    )
    assert stopped.status_code == status.HTTP_204_NO_CONTENT, stopped.text


async def test_an_apps_program_on_the_mac_writes_only_in_lemmas_folder(
    page, browser
) -> None:
    """The profile every command on the Mac runs under, an app's included."""
    escapee = Path(os.environ["HOME"]) / f"lemma-app-e2e-{uuid4().hex}"
    try:
        answered = await _run(browser, page, f"touch '{escapee}' 2>&1; echo done")
        assert "not permitted" in answered, answered
        assert not escapee.exists()
    finally:
        escapee.unlink(missing_ok=True)


async def test_an_apps_program_on_the_mac_reaches_its_pod_and_no_other(
    page, browser, world
) -> None:
    ask = (
        "curl -s -m 10 -o /dev/null -w '%{http_code} ' "
        '-H "Authorization: Bearer $LEMMA_TOKEN" "$LEMMA_BASE_URL"'
    )
    answered = await _run(
        browser,
        page,
        "; ".join(
            f"{ask}/pods/{pod_id}"
            for pod_id in (world["pod_id"], world["other_pod_id"])
        ),
    )

    assert answered.split()[:2] == ["200", "403"], answered


async def test_an_app_open_to_every_account_runs_nothing_on_the_mac(
    page, browser, authenticated_client, world
) -> None:
    listed = await authenticated_client.get(f"/pods/{world['pod_id']}/apps")
    for app in listed.json()["items"]:
        opened = await authenticated_client.patch(
            f"/pods/{world['pod_id']}/apps/{app['name']}", json={"visibility": "PUBLIC"}
        )
        assert opened.status_code == status.HTTP_200_OK, opened.text

    refused = await browser.post(
        "/machines/me/processes",
        headers=page["headers"],
        json={"command": "touch from-public-app.txt"},
    )

    assert refused.status_code == status.HTTP_403_FORBIDDEN, refused.text
    assert pin._code(refused) == "MACHINE_PRIVATE_APPS_ONLY", refused.text
    assert not (page["root"] / "from-public-app.txt").exists()
