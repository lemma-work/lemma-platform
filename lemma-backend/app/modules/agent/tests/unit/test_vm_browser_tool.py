"""The `browser` tool: one `agent-browser` command where the browser is, never a shell.

The runtime is the seam, as it is for `exec_command`: a stand-in that records
which session was asked for and what ran in it.
"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import pytest

from app.modules.agent.infrastructure.tools.browser.placement import (
    host_browser_of_run,
)
from app.modules.agent.infrastructure.tools.browser.vm_browser import (
    BrowserCommandRequest,
    browser_argv,
    browser_command_internal,
)
from app.modules.agent.domain.context import ToolContext
from app.modules.agent.infrastructure.tools.file_access import _on_the_host
from app.modules.workspace.contracts.host_execution import HostWorkspace
from app.modules.workspace.services.host_browser.placement import HostBrowser

_MAC = UUID(int=7)


async def _in_the_vm(_ctx):
    return None


async def _on_this_mac(ctx):
    browser = HostBrowser(
        host_id=_MAC, cdp_port=4242, profile=Path("/p"), installed=True
    )
    return browser, ctx


class FakeSession:
    session_id = "shell"
    workspace_recreated = False

    def __init__(self) -> None:
        self.commands: list[str] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def exec_command(self, *, cmd, **_):
        self.commands.append(cmd)
        return {
            "success": True,
            "exit_code": 0,
            "stdout": "opened",
            "stderr": "",
            "completed": True,
        }


class FakeRuntime:
    def __init__(self) -> None:
        self.session = FakeSession()
        self.vm_sessions = 0
        self.host_sessions = 0

    async def get_session(self, **_):
        self.vm_sessions += 1
        return self.session

    async def get_host_session(self, **_):
        self.host_sessions += 1
        return self.session


def _host_ctx() -> ToolContext:
    return ToolContext(
        user_id=uuid4(),
        pod_id=uuid4(),
        conversation_id=uuid4(),
        workspace_cwd="/home/user/lemma/c/2026-09-25/abc",
        host_workspace=HostWorkspace(
            sandbox_id=uuid4(), root="/Users/o/p", host_id=_MAC
        ),
    )


async def test_with_the_browser_on_this_mac_it_runs_in_the_runs_own_workspace():
    runtime = FakeRuntime()

    result = await browser_command_internal(
        _host_ctx(),
        BrowserCommandRequest(args="screenshot shots/page.png"),
        runtime=runtime,
        place=_on_this_mac,
    )

    assert result.success, result.error
    assert runtime.host_sessions == 1 and runtime.vm_sessions == 0
    # No capture lock: `web_fetch` renders in its own tab there, and `flock`
    # is not a macOS command.
    assert runtime.session.commands == ["agent-browser screenshot shots/page.png"]


async def test_on_the_mac_it_is_still_not_a_shell():
    runtime = FakeRuntime()
    await browser_command_internal(
        _host_ctx(),
        BrowserCommandRequest(args="open x; rm -rf ~ && echo pwned"),
        runtime=runtime,
        place=_on_this_mac,
    )
    assert runtime.session.commands == [
        "agent-browser open 'x;' rm -rf '~' '&&' echo pwned"
    ]


async def test_it_runs_in_the_vm_even_on_a_host_run():
    runtime = FakeRuntime()

    result = await browser_command_internal(
        _host_ctx(),
        BrowserCommandRequest(args="open http://localhost:3000"),
        runtime=runtime,
        place=_in_the_vm,
    )

    assert result.success, result.error
    assert runtime.vm_sessions == 1 and runtime.host_sessions == 0
    assert runtime.session.commands == [
        (
            "flock -o -w 45 -E 75 /tmp/lemma-capture.lock "
            "agent-browser open http://localhost:3000"
        )
    ]


@pytest.mark.parametrize(
    ("args", "argv"),
    [
        ("snapshot -i", ["agent-browser", "snapshot", "-i"]),
        ("agent-browser click @e3", ["agent-browser", "click", "@e3"]),
        ('fill @e5 "two words"', ["agent-browser", "fill", "@e5", "two words"]),
    ],
)
def test_arguments_are_split_like_a_command_line(args, argv):
    assert browser_argv(args) == argv


async def test_it_is_not_a_shell():
    runtime = FakeRuntime()
    await browser_command_internal(
        _host_ctx(),
        BrowserCommandRequest(args="open x; rm -rf ~ && echo pwned"),
        runtime=runtime,
        place=_in_the_vm,
    )
    (command,) = runtime.session.commands
    assert command.endswith("agent-browser open 'x;' rm -rf '~' '&&' echo pwned")


@pytest.mark.parametrize("args", ["", "agent-browser", 'open "unterminated'])
async def test_bad_arguments_are_refused_before_anything_runs(args):
    runtime = FakeRuntime()
    result = await browser_command_internal(
        _host_ctx(), BrowserCommandRequest(args=args), runtime=runtime, place=_in_the_vm
    )
    assert not result.success and result.error
    assert runtime.session.commands == []


@pytest.fixture
def vm_on(monkeypatch):
    """Desktop with its Linux sandbox on, so a second filesystem exists."""
    from app.modules.workspace.config import workspace_settings

    monkeypatch.setattr(workspace_settings, "provider", "lemma_local")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", True)


@pytest.mark.parametrize(
    ("path", "on_the_mac"),
    [
        ("/home/user/shots/page.png", False),
        ("/home/user", False),
        ("chart.png", True),
        ("/Users/o/p/out.png", True),
        ("/tmp/x.png", True),
    ],
)
async def test_a_host_run_reads_images_from_the_mac_except_under_the_vm_home(
    path, on_the_mac, vm_on
):
    """With the browser in the Linux sandbox, its screenshots are the VM's."""
    assert await _on_the_host(_host_ctx(), path, place=_in_the_vm) is on_the_mac


async def test_a_mac_that_reports_no_browser_reads_screenshots_from_the_vm(
    vm_on, monkeypatch
):
    """The setting says the Mac, but an Agent Host that reports no browser
    sends the browser tool to the VM: a screenshot it took is the VM's, so it
    is read where the browser tool put it, not by what the setting says."""
    from app.modules.workspace.config import workspace_settings

    monkeypatch.setattr(workspace_settings, "browser_in_linux_sandbox", False)
    assert (
        await _on_the_host(_host_ctx(), "/home/user/shots/page.png", place=_in_the_vm)
        is False
    )


@pytest.mark.parametrize(
    "path", ["/home/user/shots/page.png", "chart.png", "/tmp/x.png"]
)
async def test_with_the_browser_on_the_mac_every_path_of_a_host_run_is_the_macs(
    path, vm_on
):
    """No VM holds anything the browser made, so a `/home/user/` path is read
    from the Mac and fails as missing there."""
    assert await _on_the_host(_host_ctx(), path, place=_on_this_mac) is True


async def test_with_no_linux_sandbox_every_path_of_a_host_run_is_the_macs(
    monkeypatch,
):
    """With the Linux sandbox off there is no guest to reach for at all."""
    from app.modules.workspace.config import workspace_settings

    monkeypatch.setattr(workspace_settings, "provider", "lemma_local")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", False)
    assert await _on_the_host(_host_ctx(), "/home/user/x.png", place=_in_the_vm) is True


async def test_a_vm_run_always_reads_from_the_vm():
    ctx = _host_ctx().model_copy(update={"host_workspace": None})
    assert await _on_the_host(ctx, "chart.png", place=_on_this_mac) is False


async def test_it_waits_for_a_capture_in_progress_rather_than_switching_its_tab():
    """`save-webpage` holds this lock for a capture; a command run without it
    rebinds the shared session's tab and the capture saves the wrong page."""
    runtime = FakeRuntime()
    await browser_command_internal(
        _host_ctx(),
        BrowserCommandRequest(args="click @e2", timeout_seconds=20),
        runtime=runtime,
        place=_in_the_vm,
    )

    (command,) = runtime.session.commands
    # The wait fits inside the call's own 20 s, so a queued click cannot land
    # after the agent has stopped waiting for it.
    assert command.startswith("flock -o -w 10 -E 75 /tmp/lemma-capture.lock ")


async def test_a_browser_busy_for_the_whole_wait_says_so():
    runtime = FakeRuntime()

    async def busy(*, cmd, **_):
        runtime.session.commands.append(cmd)
        return {
            "success": False,
            "exit_code": 75,
            "stdout": "",
            "stderr": "",
            "completed": True,
        }

    runtime.session.exec_command = busy
    result = await browser_command_internal(
        _host_ctx(),
        BrowserCommandRequest(args="snapshot -i"),
        runtime=runtime,
        place=_in_the_vm,
    )

    assert not result.success
    assert "busy" in (result.error or "")


@pytest.mark.parametrize(
    ("browser_host", "run_host", "on_the_mac"),
    [
        (_MAC, _MAC, True),
        (_MAC, None, True),
        (UUID(int=8), _MAC, False),
        (None, _MAC, False),
    ],
)
async def test_a_run_uses_the_macs_browser_only_on_its_own_mac(
    browser_host, run_host, on_the_mac
):
    async def find(_user_id):
        if browser_host is None:
            return None
        return HostBrowser(
            host_id=browser_host, cdp_port=4242, profile=None, installed=True
        )

    ctx = _host_ctx()
    ctx = ctx.model_copy(
        update={
            "host_workspace": HostWorkspace(
                sandbox_id=uuid4(), root="/Users/o/p", host_id=run_host
            )
        }
    )
    found = await host_browser_of_run(ctx, find=find)
    assert (found is not None) is on_the_mac


async def test_a_run_in_the_vm_never_asks_for_the_macs_browser():
    async def find(_user_id):
        raise AssertionError("asked")

    ctx = _host_ctx().model_copy(update={"host_workspace": None})
    assert await host_browser_of_run(ctx, find=find) is None


async def test_a_coding_agent_run_drives_it_from_its_conversations_workspace_on_that_mac():
    opened: list[UUID] = []

    async def find(_user_id):
        return HostBrowser(host_id=_MAC, cdp_port=4242, profile=None, installed=True)

    async def open_workspace(_ctx, host_id):
        opened.append(host_id)
        return HostWorkspace(
            sandbox_id=uuid4(), root="/Users/o/lemma/c/x", host_id=host_id
        )

    ctx = _host_ctx().model_copy(
        update={"host_workspace": None, "host_runs_native_commands": True}
    )
    placed = await host_browser_of_run(ctx, find=find, open_workspace=open_workspace)

    assert placed is not None
    _browser, browser_ctx = placed
    assert opened == [_MAC]
    assert browser_ctx.host_workspace.root == "/Users/o/lemma/c/x"
    assert ctx.host_workspace is None, "the run's own context is not changed"


async def test_an_agents_own_machine_does_not_pull_the_macs_browser_elsewhere():
    async def find(_user_id):
        return HostBrowser(host_id=_MAC, cdp_port=4242, profile=None, installed=True)

    ctx = _host_ctx().model_copy(update={"machine": "me"})
    placed = await host_browser_of_run(ctx, find=find)

    assert placed is not None
    _browser, browser_ctx = placed
    assert browser_ctx.machine is None
    assert browser_ctx.host_workspace == ctx.host_workspace
    assert ctx.machine == "me", "the run's own context is not changed"


async def test_a_coding_agent_pinned_to_a_machine_reads_its_mac_files_there(
    monkeypatch,
):
    """`machine:` routes a session to that machine, and with the VM off there
    is none: the copy that opens the Mac folder drops it, as the browser's
    does, so `view_image` reads the screenshot from the Mac."""
    from app.modules.agent.infrastructure.tools import file_access

    host = HostWorkspace(sandbox_id=uuid4(), root="/Users/o/p", host_id=_MAC)

    async def opened(ctx, **_):
        return ctx.model_copy(update={"host_workspace": host})

    ctx = ToolContext(
        user_id=uuid4(),
        pod_id=uuid4(),
        conversation_id=uuid4(),
        machine="me",
        host_runs_native_commands=True,
    )

    moved = await file_access._where_its_files_are(ctx, open_mac=opened)

    assert moved.host_workspace == host
    assert moved.machine is None
    assert ctx.machine == "me"


async def test_a_run_with_no_mac_folder_keeps_its_machine(monkeypatch):
    from app.modules.agent.infrastructure.tools import file_access

    async def unchanged(ctx, **_):
        return ctx

    ctx = ToolContext(
        user_id=uuid4(),
        pod_id=uuid4(),
        conversation_id=uuid4(),
        machine="me",
        host_runs_native_commands=True,
    )

    assert (
        await file_access._where_its_files_are(ctx, open_mac=unchanged)
    ).machine == "me"


@pytest.mark.parametrize(
    ("vm_enabled", "says"), [(True, "`browser` tool"), (False, "Linux sandbox")]
)
async def test_a_mac_run_with_no_mac_browser_does_not_render_in_its_mac_session(
    monkeypatch, vm_enabled, says
):
    """`save-webpage` is the VM image's: a run whose session is the Mac's and
    whose browser is not cannot render there, and each page says why rather
    than failing as "no readable article"."""
    from app.modules.agent.infrastructure.tools.web import web_fetch
    from app.modules.workspace.config import workspace_settings

    monkeypatch.setattr(workspace_settings, "provider", "lemma_local")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", bool(vm_enabled))
    pages: dict = {}

    renders, browser, _ = await web_fetch._where_to_render(
        _host_ctx(), ["https://example.com/app"], pages, place=_in_the_vm
    )

    assert (renders, browser) == (False, None)
    page = pages["https://example.com/app"]
    assert not page.success and says in page.error


async def test_a_mac_run_with_the_macs_browser_renders_there(monkeypatch):
    from app.modules.agent.infrastructure.tools.web import web_fetch

    pages: dict = {}

    ctx = _host_ctx()
    renders, browser, render_ctx = await web_fetch._where_to_render(
        ctx, ["https://example.com/app"], pages, place=_on_this_mac
    )

    assert renders and browser is not None and browser.host_id == _MAC
    assert render_ctx is ctx
    assert pages == {}


async def test_a_mac_run_pinned_to_a_machine_renders_in_the_macs_session():
    """`machine:` routes the run's own session to that machine -- with the VM
    off, nowhere. The render is saved where the Mac's browser is: the
    session of the placed copy, which drops the machine."""
    from app.modules.agent.infrastructure.tools.web import web_fetch

    async def placed(ctx):
        browser, _ = await _on_this_mac(ctx)
        return browser, ctx.model_copy(update={"machine": None})

    ctx = _host_ctx().model_copy(update={"machine": "me"})
    renders, _, render_ctx = await web_fetch._where_to_render(
        ctx, ["https://example.com/app"], {}, place=placed
    )

    assert renders
    assert render_ctx.machine is None
    assert render_ctx.host_workspace == ctx.host_workspace
    assert ctx.machine == "me"


@pytest.mark.parametrize(("found", "on_mac"), [(True, True), (False, False)])
async def test_a_coding_agent_run_settles_its_browser_placement(found, on_mac):
    """A native run on a Mac whose Agent Host reports no browser sends the
    browser to the VM, and its guidance must say so; the answer is settled
    without opening the run's folder early."""
    from app.modules.agent.services.run_session import _browser_on_the_mac

    browser = HostBrowser(
        host_id=_MAC, cdp_port=4242, profile=Path("/p"), installed=True
    )

    async def find(_user_id):
        return browser if found else None

    ctx = ToolContext(
        user_id=uuid4(),
        pod_id=uuid4(),
        conversation_id=uuid4(),
        host_runs_native_commands=True,
    )

    assert await _browser_on_the_mac(ctx, find=find) is on_mac
    assert ctx.host_workspace is None


async def test_a_run_settled_on_the_macs_browser_never_saves_into_the_vm(vm_on):
    """The run was told its screenshots land on the Mac, and reads them
    there. A Mac browser that went away mid-run is said so, not swapped for
    the VM's, whose screenshot the run would then look for on the Mac."""
    runtime = FakeRuntime()
    ctx = _host_ctx().model_copy(update={"browser_on_the_mac": True})

    result = await browser_command_internal(
        ctx,
        BrowserCommandRequest(args="screenshot /home/user/shots/a.png"),
        runtime=runtime,
        place=_in_the_vm,
    )

    assert not result.success and "cannot be reached" in result.error
    assert runtime.vm_sessions == 0 and runtime.host_sessions == 0


def test_renders_for_a_pinned_run_come_back_inline_from_the_macs_session():
    """The run's own session goes to its pinned machine -- with the VM off,
    nowhere -- so it could not read the Mac's saved render: the text is
    returned inline, from the session the render was saved in."""
    from contextlib import AsyncExitStack

    from app.modules.agent.infrastructure.tools.web import web_fetch

    ctx = _host_ctx().model_copy(update={"machine": "me"})
    placed = ctx.model_copy(update={"machine": None})
    own = web_fetch._Workspace(ctx, AsyncExitStack())

    target, inline = web_fetch._render_target(own, placed, inline=False)
    assert target.ctx is placed and inline

    same, inline = web_fetch._render_target(own, ctx, inline=False)
    assert same is own and not inline


class _SavedPage:
    """The Mac session a render was saved in, as `_with_saved_text` reads it."""

    def __init__(self, text: str) -> None:
        self.text = text

    async def exec_command(self, *, cmd: str, timeout: int) -> dict:
        return {"stdout": self.text}


async def test_text_the_run_cannot_read_elsewhere_says_it_was_cut_and_why():
    from app.modules.agent.infrastructure.tools.web import web_fetch
    from app.modules.agent.infrastructure.tools.web.models import WebFetchPage

    page = WebFetchPage(
        url="https://a.example", success=True, files={"markdown": "a.md"}
    )
    whole = await web_fetch._with_saved_text(_SavedPage("short"), page, limit=10)
    assert whole.content == "short"

    cut = await web_fetch._with_saved_text(_SavedPage("x" * 25), page, limit=10)
    assert cut.content.startswith("x" * 10 + "\n")
    assert "not readable from this run" in cut.content


def test_the_reply_names_pages_whose_files_the_run_cannot_read():
    from app.modules.agent.infrastructure.tools.web import web_fetch

    batch = web_fetch._Batch(
        out_dir="research",
        formats=["markdown"],
        render=True,
        inline=False,
        inline_limit=8_000,
        can_render=True,
        deadline=0.0,
        rendered_inline={"https://a.example"},
    )
    message = web_fetch._message(batch, captured=2, total=2, cut_short=False)
    assert "1 of them rendered on this Mac" in message
    assert "their text is in `content`" in message
