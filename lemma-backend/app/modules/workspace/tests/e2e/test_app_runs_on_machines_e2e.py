"""A private app's page working on a real machine, the way a browser sends it.

A cookie and the app's ``Origin``, no bearer token: a bearer is the person, not
an app, so a page that works under ``vite dev`` says nothing about the deployed
one. Who may is ``core/authorization/tests/e2e/test_app_machine_access_e2e``;
this is that the ones who may can: run a program, type into it over its
socket, and leave with no more of the viewer than the app's pod -- by itself
or through what the viewer has open on the same machine.
"""

from __future__ import annotations

import asyncio
import json
import re
from uuid import UUID, uuid4

import jwt
import pytest
from fastapi import status
from httpx import AsyncClient

from app.core.authorization.tests.e2e import test_app_limits_e2e as limits
from app.core.authorization.tests.e2e import test_app_machine_access_e2e as access
from app.core.authorization.tests.e2e import test_app_pin_e2e as pin
from app.modules.identity.contracts.app_sessions import session_is_live_for
from app.modules.test_support.e2e.waiters import eventually
from app.modules.workspace.api.controllers import machine_socket_auth
from app.modules.workspace.api.controllers.machine_socket_auth import CLOSE_NOT_FOUND

pytestmark = [pytest.mark.e2e, pytest.mark.workspace, pytest.mark.timeout(900)]

app_hosts = pin.app_hosts
browser = pin.browser
world = pin.world

_DONE = {"succeeded", "failed", "cancelled", "timed_out"}


@pytest.fixture
async def page(
    local_sandbox_server,
    backend_server,
    configure_workspace_api_url,
    browser: AsyncClient,
    world,
):
    """The editor's app, open in front of the owner, whose machine is up."""
    del local_sandbox_server, configure_workspace_api_url
    headers = pin._from_app(world["origin"], world["owner"])

    async def probe():
        return await browser.post(
            "/machines/me/processes", headers=headers, json={"command": "true"}
        )

    await eventually(
        label="the viewer's machine answering their app",
        probe=probe,
        done=lambda r: r.status_code == status.HTTP_201_CREATED,
        timeout_seconds=300,
        interval_seconds=2.0,
    )
    return {"headers": headers, "server": backend_server}


async def _run(browser: AsyncClient, headers: dict[str, str], command: str) -> str:
    started = await browser.post(
        "/machines/me/processes", headers=headers, json={"command": command}
    )
    assert started.status_code == status.HTTP_201_CREATED, started.text
    text, after = "", 0
    for _ in range(60):
        read = await browser.get(
            f"/machines/me/processes/{started.json()['id']}/output",
            headers=headers,
            params={"after": after, "wait_seconds": 2},
        )
        assert read.status_code == status.HTTP_200_OK, read.text
        body = read.json()
        text += "".join(chunk["data"] for chunk in body["chunks"])
        after = body["next_sequence"]
        if body["state"] in _DONE:
            return text
    raise AssertionError(f"{command!r} never finished: {text}")


async def test_an_app_keeps_a_program_open_and_types_into_it(page, browser) -> None:
    """One process, kept open and sent jobs over its socket: how an app that
    runs a person's code avoids a cold start for every run."""
    import websockets

    started = await browser.post(
        "/machines/me/processes",
        headers=page["headers"],
        json={
            "command": 'exec python3 -uc \'import sys\nprint("ready")\n'
            'for line in sys.stdin: print("ran", eval(line))\'',
            "tty": {"cols": 80, "rows": 24},
        },
    )
    assert started.status_code == status.HTTP_201_CREATED, started.text
    url = (
        page["server"]["host_base_url"].replace("http://", "ws://")
        + f"/machines/me/processes/{started.json()['id']}/stream"
    )
    seen, asked = "", False
    async with websockets.connect(url, additional_headers=page["headers"]) as socket:
        async with asyncio.timeout(60):
            async for raw in socket:
                message = json.loads(raw)
                if message["type"] != "output":
                    break
                seen += message["data"]
                if "ready" in seen and not asked:
                    asked = True
                    await socket.send(json.dumps({"type": "input", "data": "6*7\n"}))
                if "ran 42" in seen:
                    break
    assert "ran 42" in seen, seen

    stopped = await browser.delete(
        f"/machines/me/processes/{started.json()['id']}", headers=page["headers"]
    )
    assert stopped.status_code == status.HTTP_204_NO_CONTENT, stopped.text


async def test_an_open_terminal_ends_when_the_app_is_opened_to_everyone(
    page, browser, world, authenticated_client
) -> None:
    """Opened while the app was private. Left alone it would go on typing into
    the viewer's machine for as long as the page stayed open."""
    import websockets

    started = await browser.post(
        "/machines/me/processes",
        headers=page["headers"],
        json={"command": "exec cat", "tty": {"cols": 80, "rows": 24}},
    )
    assert started.status_code == status.HTTP_201_CREATED, started.text
    url = (
        page["server"]["host_base_url"].replace("http://", "ws://")
        + f"/machines/me/processes/{started.json()['id']}/stream"
    )
    async with websockets.connect(url, additional_headers=page["headers"]) as socket:
        await socket.send(json.dumps({"type": "input", "data": "hello\n"}))
        seen = ""
        async with asyncio.timeout(30):
            while "hello" not in seen:
                seen += json.loads(await socket.recv())["data"]

        await access._open_to_everyone(authenticated_client, world["pod_id"])
        # The very next thing it types, not only what comes some seconds later.
        await socket.send(json.dumps({"type": "input", "data": "too late\n"}))

        after = ""
        with pytest.raises(websockets.ConnectionClosed) as closed:
            async with asyncio.timeout(30):
                while True:
                    after += json.loads(await socket.recv()).get("data", "")
    assert "too late" not in after, "it reached the machine"
    assert closed.value.rcvd is not None
    assert closed.value.rcvd.code == CLOSE_NOT_FOUND


async def test_an_open_terminal_ends_when_its_viewer_signs_out(
    page, browser, world, monkeypatch
) -> None:
    """Every request of theirs is refused from then on. Nothing on an open
    socket presents the session again, so it has to be asked about."""
    import websockets

    monkeypatch.setattr(machine_socket_auth, "APP_SIGN_IN_RECHECK_SECONDS", 0.5)
    viewer = world["owner"]
    session = jwt.decode(viewer["token"], options={"verify_signature": False})
    handle, who = session["sessionHandle"], UUID(viewer["id"])
    started = await browser.post(
        "/machines/me/processes",
        headers=page["headers"],
        json={"command": "exec cat", "tty": {"cols": 80, "rows": 24}},
    )
    assert started.status_code == status.HTTP_201_CREATED, started.text
    url = (
        page["server"]["host_base_url"].replace("http://", "ws://")
        + f"/machines/me/processes/{started.json()['id']}/stream"
    )
    async with websockets.connect(url, additional_headers=page["headers"]) as socket:
        # What the stream asks, of the session it was opened with. That a yes
        # keeps it open is ``core/tests/unit/test_live_sessions``.
        assert await session_is_live_for(handle, who)
        await socket.send(json.dumps({"type": "input", "data": "hello\n"}))
        seen = ""
        async with asyncio.timeout(30):
            while "hello" not in seen:
                seen += json.loads(await socket.recv())["data"]

        cookie = {k: v for k, v in page["headers"].items() if k != "Origin"}
        left = await browser.post("/st/auth/signout", headers=cookie)
        assert left.status_code == status.HTTP_200_OK, left.text
        assert not await session_is_live_for(handle, who)

        with pytest.raises(websockets.ConnectionClosed) as closed:
            async with asyncio.timeout(30):
                while True:
                    await socket.recv()
    assert closed.value.rcvd is not None
    assert closed.value.rcvd.code == machine_socket_auth.CLOSE_UNAUTHENTICATED


def _asking(token: str, world) -> str:
    """A shell line saying how this pod, another and the organization answer."""
    paths = (
        f"/pods/{world['pod_id']}",
        f"/pods/{world['other_pod_id']}",
        f"/organizations/{world['org_id']}/invitations",
    )
    return "; ".join(
        "curl -s -o /dev/null -w '%{http_code} ' "
        f'-H "Authorization: Bearer {token}" "$LEMMA_BASE_URL"{path}'
        for path in paths
    )


async def test_what_an_app_starts_reaches_the_apps_pod_and_no_other(
    page, browser, world
) -> None:
    """The viewer owns both pods and the organization."""
    answered = await _run(browser, page["headers"], _asking("$LEMMA_TOKEN", world))

    assert answered.split() == ["200", "403", "403"], answered


#: Every Lemma token in another process's environment, asked what it reaches.
_OTHERS_TOKENS = (
    "for t in $(for p in /proc/[0-9]*; do tr '\\0' '\\n' < $p/environ 2>/dev/null"
    " | grep ^LEMMA_TOKEN= ; done | cut -d= -f2- | sort -u"
    ' | grep -vxF "$LEMMA_TOKEN"); do %s; echo; done'
)


async def test_an_app_gets_no_further_through_its_viewers_open_terminal(
    page, browser, world
) -> None:
    """Everything on a machine is one Linux user, so the app can read the
    terminal's token and type into it. That has to be worth no more to it than
    its own: one pod, and nothing only its person may do."""
    owner = pin._cookie(world["owner"])
    opened = await browser.post(
        "/machines/me/processes",
        headers=owner,
        json={
            "command": "bash -l",
            "pod_id": world["pod_id"],
            "tty": {"cols": 200, "rows": 24},
        },
    )
    assert opened.status_code == status.HTTP_201_CREATED, opened.text
    terminal = f"/machines/me/processes/{opened.json()['id']}"
    editor = await limits._editors_membership(browser, world)

    read = await _run(browser, page["headers"], _OTHERS_TOKENS % _asking("$t", world))
    typed = await browser.post(
        f"{terminal}:input",
        headers=page["headers"],
        json={
            "data": "curl -s -w 'answered-%{http_code}\\n' -X PATCH "
            '-H "Authorization: Bearer $LEMMA_TOKEN" '
            "-H 'Content-Type: application/json' "
            """-d '{"roles":["POD_ADMIN"]}' """
            f'"$LEMMA_BASE_URL"{editor}/roles\n'
        },
    )

    assert read.split() == ["200", "403", "403"], read
    assert typed.is_success, typed.text

    async def screen() -> str:
        page_of = await browser.get(f"{terminal}/output", headers=owner)
        return "".join(chunk["data"] for chunk in page_of.json()["chunks"])

    seen = await eventually(
        label="what was typed into the terminal being answered",
        probe=screen,
        done=lambda text: re.search(r"answered-\d", text) is not None,
        timeout_seconds=30,
    )
    assert "answered-403" in seen, seen
    still = await browser.get(editor, headers=owner)
    assert still.json()["roles"] == ["POD_EDITOR"], still.text


async def test_a_person_names_the_pod_their_own_process_works_in(
    page, browser, world
) -> None:
    owner = pin._cookie(world["owner"])
    editor = pin._cookie(world["editor"])

    async def start(who: dict[str, str], **body):
        return await browser.post(
            "/machines/me/processes", headers=who, json={"command": "true", **body}
        )

    unnamed = await _run(browser, owner, 'echo "token:${LEMMA_TOKEN:+given}"')
    not_theirs = await start(editor, pod_id=world["other_pod_id"])
    not_there = await start(owner, pod_id=str(uuid4()))

    assert unnamed.strip() == "token:"
    for refused in (not_theirs, not_there):
        assert refused.status_code == status.HTTP_403_FORBIDDEN, refused.text
        assert refused.json()["code"] == "MACHINE_PROCESS_POD_REFUSED"


async def test_the_list_says_which_app_started_a_process(page, browser, world) -> None:
    owner = pin._cookie(world["owner"])
    for headers in (page["headers"], owner):
        started = await browser.post(
            "/machines/me/processes",
            headers=headers,
            json={"command": "exec sleep 60"},
        )
        assert started.status_code == status.HTTP_201_CREATED, started.text

    listed = await browser.get("/machines/me/processes", headers=owner)

    asleep = [
        one for one in listed.json()["processes"] if one["command"] == "exec sleep 60"
    ]
    assert {one["started_by"] for one in asleep} == {world["owner"]["id"]}
    apps = [one["app_id"] for one in asleep]
    assert len(apps) == 2 and apps.count(None) == 1, apps
