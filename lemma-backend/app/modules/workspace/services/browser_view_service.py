"""Turning "this person wants to see their browser" into a live connection.

The whole of the fabric-specific work lives below this: ensure the sandbox is
up, hand its relay the token, find the browser (starting it and steering it to
an origin if asked), and produce the socket URL to attach to.

Ownership is not checked here, because there is nothing to check. A workspace
sandbox is keyed by user id, so resolving *this person's* sandbox is what makes
the view theirs -- there is no identifier a caller could pass to reach somebody
else's. That is worth stating, because the previous design took a sandbox id
from the request and had to defend it.
"""

from __future__ import annotations

import asyncio

from contextlib import suppress
from uuid import UUID


import httpx

from app.core.log.log import get_logger
from app.modules.workspace.domain.sandbox import SandboxKind, SandboxOwnerKind
from app.modules.workspace.services.browser_relay_client import (
    BrowserRelayClient,
    BrowserRelayNotServed,
    BrowserRelayUnavailable,
    ProfileCookies,
)
from app.modules.workspace.services.workspace_sandbox_service import (
    WorkspaceSandboxService,
)
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from app.modules.workspace.services.host_browser.relay import (
        HostBrowserRelay,
        ViewHandler,
    )

from app.modules.workspace.contracts.browser import host_of
from app.modules.workspace.services.host_browser.placement import host_browser_for
from app.modules.workspace.services.linux_sandbox import linux_sandbox_off
from app.modules.workspace.domain.linux_sandbox import (
    NO_BROWSER_WITHOUT_LINUX_SANDBOX,
    LinuxSandboxOff,
)
from app.modules.workspace.providers.base import ProviderGone
from sandbox_runtime.errors import SandboxCapabilityUnsupported, SandboxUnavailable

logger = get_logger(__name__)


def _engine_error() -> type[Exception]:
    """Docker's own failure type, named when it is caught rather than at import.

    Naming it at module scope pulls the engine client and the runtime client
    into the API's import graph for every process that merely registers these
    routes, and this is an `except` clause.
    """
    from app.modules.workspace.providers.docker_engine import DockerEngineError

    return DockerEngineError


class ViewUpstream(NamedTuple):
    """Where a viewer's socket is carried to, and which machine that is."""

    url: str
    headers: dict[str, str]
    #: Names the machine in a WebRTC ticket; see `browser_stream`.
    provider_id: str
    #: Serves the viewer here instead of carrying its socket to `url`: the
    #: agent's browser on the person's Mac, whose picture this process makes
    #: (`host_browser.rfb`).
    local: ViewHandler | None = None


#: What a viewer may ask to do. Watching is the default everywhere; driving is
#: only ever offered to the person whose sandbox it is.
MODE_VIEW = "view"
MODE_CONTROL = "control"


async def machine_row(service, key: UUID):
    """The machine ``key`` names: a machine id, or a user's default machine.

    The service's methods still call it ``user_id``: a default machine's id is
    its user's, and the `/machines` routes pass the machine's own id.
    """
    existing = await service.get(key)
    if existing is not None and existing.kind is SandboxKind.WORKSPACE:
        return existing
    return await service.resolve(
        kind=SandboxKind.WORKSPACE,
        owner_kind=SandboxOwnerKind.USER,
        owner_id=key,
    )


class BrowserViewService:
    """One machine's browser, reachable from the API."""

    def __init__(
        self, workspace: WorkspaceSandboxService | None = None, *, placement=None
    ) -> None:
        self._workspace = workspace or WorkspaceSandboxService()
        #: ``host_browser_for``: which browser is this person's.
        self._placement = placement or host_browser_for

    async def close(self) -> None:
        await self._workspace.close()

    async def keep_awake(self, user_id: UUID) -> None:
        """Record that this person is still using their sandbox.

        Called on a timer for as long as a view socket is open. Watching is not
        a tool call, and the idle sweep measures from the last time somebody
        asked for the sandbox -- so a person reading a page, or typing a
        password slowly, looked idle the whole time and had their computer
        stopped underneath them after `idle_release_seconds`.

        Less costly than it was: quiesce used to delete the whole browser
        profile, so a slow sign-in was thrown away rather than paused. It now
        removes only the lock files that name a dead process, and the profile
        survives. The sandbox still goes away mid-keystroke without this,
        which is reason enough.

        Best effort: this keeps something alive, and failing to do so must not
        take down the socket that was working.
        """
        from app.modules.workspace.services.sandbox_composition import (
            get_sandbox_service,
        )

        if await host_browser_for(user_id) is not None or linux_sandbox_off():
            # The browser is on their Mac, or nowhere: there is no sandbox to
            # keep up for it, and waking the VM's would defeat the point.
            return
        with suppress(Exception):
            service = get_sandbox_service()
            sandbox = await machine_row(service, user_id)
            await service.touch(sandbox.id)
            # And the provider's own clock. E2B pauses a sandbox it has not
            # heard from for its timeout, with no clean browser close -- the
            # one pause that loses a login. An ensure reaches the provider,
            # which is what re-arms that timeout, so a person watching their
            # browser for an hour is never paused blind underneath it.
            await service.ensure(sandbox.id)

    async def _relay(
        self, user_id: UUID, *, start: bool, deliver: bool = True
    ) -> BrowserRelayClient | HostBrowserRelay:
        """The relay for this person's sandbox, with its token delivered.

        `start` is the difference between a pane rendering and a person
        arriving: rendering a status must not wake a paused sandbox, and
        somebody who clicked a link has asked for exactly that.

        `deliver` is the difference between arriving and asking a question.
        The two writes below are cheap next to an attach and are not cheap next
        to a poll: the sign-in pane asks `current_page_url` every 1.5 seconds
        for as long as it is open, and each delivery is a file written into the
        sandbox behind its own round trip. On Desktop those round trips are
        serialized through the guest's single vsock control channel and each
        one spawns an `inspect` in the guest, so a pane nobody was looking at
        held the channel every other second -- against the same channel every
        other sandbox operation on the machine has to wait for. A caller that
        is only reading passes `deliver=False`; its degradation when the token
        is genuinely missing is the one it already documents.
        """
        from app.modules.workspace.services.sandbox_composition import (
            get_sandbox_service,
        )

        # The one seam (`host_browser.placement`): on Desktop the browser is
        # the Mac's unless the Linux sandbox has it.
        host = await self._placement(user_id)
        if host is not None:
            # Imported here: the CDP client and the RFB server load only on
            # an install whose browser is the Mac's.
            from app.modules.workspace.services.host_browser.relay import (
                HostBrowserRelay,
            )

            return HostBrowserRelay(host)
        if linux_sandbox_off():
            raise LinuxSandboxOff(NO_BROWSER_WITHOUT_LINUX_SANDBOX)

        service = get_sandbox_service()
        sandbox = await machine_row(service, user_id)

        if not start:
            # Never provisions: a pane asking what to render must not be what
            # starts a container.
            info = await service.describe(sandbox.id)
            if info is None or info.status != "RUNNING":
                raise BrowserRelayUnavailable("this computer is not running")

        handle = await service.ensure(sandbox.id)
        provider, instance = service.reach(handle)
        relay = BrowserRelayClient(provider, instance)
        # Beside the token, and for the same reason: written on every use
        # rather than asked about. This is what makes withdrawing a proxy
        # server-side actually reach a sandbox -- it used to be baked in at
        # create and could never be taken back.
        #
        # Together, because they are two independent writes to two paths and
        # each is a round trip into the sandbox. Serially they put one more
        # of those in front of every single viewer attach, on a path where
        # the round trip is the cost: measured against a local Docker
        # fabric, one exec is ~50ms against ~22ms for the whole warm
        # display check the attach is actually here to run.
        if deliver:
            await asyncio.gather(
                relay.deliver_token(),
                relay.deliver_browser_proxy(sandbox.id, sandbox.kind),
                relay.deliver_stream_files(),
            )
        return relay

    async def status(
        self, user_id: UUID, *, viewer: UUID | None = None
    ) -> dict[str, object]:
        """What a pane can say without waking anything.

        Every failure here is a sentence rather than an exception, because this
        is what renders in a panel: "asleep" and "this kind of computer cannot
        do that" are answers, not errors.
        """
        try:
            relay = await self._relay(user_id, start=False)
        except (SandboxCapabilityUnsupported, LinuxSandboxOff) as exc:
            return {"state": "unsupported", "detail": str(exc)}
        except BrowserRelayUnavailable:
            return {"state": "asleep"}
        except (OSError, httpx.HTTPError, ProviderGone, _engine_error()) as exc:
            # A provider that cannot be reached, or a container that went away
            # between the two calls. This renders in a panel, so it answers with
            # a state rather than a traceback -- but only for failures meaning
            # "not right now". Anything else is a bug and must surface as one.
            logger.warning(
                "workspace.browser_view.status_failed.degraded",
                error_type=type(exc).__name__,
            )
            return {"state": "unavailable"}

        try:
            chrome = await relay.health(start=True)
        except BrowserRelayNotServed as exc:
            # Before its parent, and the same state with a different sentence
            # in the log: this sandbox does not publish the relay's port at
            # all, which is the fabric's answer rather than the relay's
            # silence, and the two are diagnosed in completely different
            # places. Reaching here untyped was a 500 on a route whose whole
            # job is to render a state.
            logger.warning(
                "workspace.browser_view.relay_not_served.degraded", reason=str(exc)
            )
            return {"state": "unavailable"}
        except BrowserRelayUnavailable:
            # The relay is not answering. On a sandbox that predates it that is
            # permanent until the image is replaced, which is a different
            # remedy from "wake it", so it gets its own state.
            logger.warning("workspace.browser_view.relay_absent.degraded")
            return {"state": "unavailable"}

        # Here, not at module scope: only a running browser has these to say.
        from app.modules.workspace.services.browser_stream_status import (
            stream_details,
        )

        # The rollout is the viewer's, not the machine's: two people watching
        # one pod machine may be on different transports.
        details = await stream_details(relay, viewer or user_id)
        return {"state": "running" if chrome == "running" else "stopped", **details}

    async def open_vnc_session(
        self,
        user_id: UUID,
        *,
        mode: str,
        origin: str | None = None,
        conversation_id: UUID | None = None,
        viewer: str | None = None,
        transport: str = "vnc",
    ) -> ViewUpstream:
        """Get a browser up, on the right page, and say where to attach a VNC view.

        Raises `BrowserRelayUnavailable` with a sentence when the browser will
        not start, and `SandboxCapabilityUnsupported` where this fabric cannot
        reach a port at all.

        `origin`, when given, steers the browser to that site first -- the
        "arrival repeats" self-heal that makes opening the sign-in page a
        second time land on the right site even if an earlier best-effort
        `ensure_for_sign_in` never ran or the browser had gone idle since.
        VNC shows the whole shared display rather than one CDP-picked tab, so
        there is no target to resolve the way the JSON stream this replaced
        needed -- but the session the steer actually landed in is still
        wanted, for the driving lease. See `vnc_socket_url`.

        `conversation_id` is carried for logging and for the keepalive, not
        to pick a browser: there is one per sandbox and everything shares it.
        It used to select `agent_session(conversation_id)`, a Chrome and
        profile of its own per conversation, which is what made a sign-in
        need carrying from one browser to another.

        `ensure_browser` is called either way, `origin` or not: it is what
        starts Xvfb, Chrome and the VNC pair -- through
        `lemma-ensure-display`, or `start-browser` in an image without it --
        none of which a mere port-forward through `deliver_token`
        brings up on its own. Skipping it for a plain watch/drive with no
        site to steer to was the first version of this method, and it left
        VNC connecting to a display nothing was running yet -- the browser
        used to start this way implicitly, through the JSON stream's own
        `ensure_browser` call, which VNC has no equivalent path for.
        """
        relay = await self._relay(user_id, start=True)
        # The same rule the state paths hold, on the path a person actually
        # uses. `forget_sites` and `ensure_for_sign_in` both refused a
        # sandbox the internet can reach; this one -- the socket somebody types
        # a password into -- did not, so the guard was on the two doors nobody
        # was walking through.
        await _require_private(relay, doing="watch or drive this browser")
        # No session is named, by any caller, ever. There is one browser in a
        # sandbox and it keeps its own profile, so a sign-in, an agent's
        # command and a person's pane are all looking at the same Chrome --
        # which is the point, and what removed the whole business of carrying
        # a captured login from one browser into another.
        found = await relay.ensure_browser(
            origin=origin,
            session=None,
            domain=host_of(origin) if origin else None,
        )
        if _is_host_relay(relay):
            # The Mac's: no socket to carry it to, the picture is made in
            # this process.
            return ViewUpstream(
                "", {}, relay.provider_id, relay.view_handler(mode=mode)
            )
        # The session the relay says it used, never one worked out again
        # here -- see the note on `vnc_socket_url` for why this matters even
        # though VNC does not scope the picture by it.
        session = str(found.get("session") or "") or None
        url, headers = await relay.vnc_socket_url(
            mode=mode, session=session, viewer=viewer, transport=transport
        )
        return ViewUpstream(url, headers, relay.provider_id)

    async def current_page_url(self, user_id: UUID, *, origin: str) -> str | None:
        """What page the browser signing in to `origin` is actually showing.

        VNC carries no navigation signal of its own -- it is pixels, not
        events -- so the anti-phishing host display on the sign-in page
        (`sign-in-to-site/[conversationId]/[toolCallId]/page.tsx`) polls
        this rather than reading it off the video the way the JSON stream's
        `onNavigated` used to. `None` when nothing can be read, which leaves
        that page showing the origin it was told about rather than breaking.
        """
        try:
            relay = await self._relay(user_id, start=False, deliver=False)
            found = await relay.targets(domain=host_of(origin))
        except SandboxCapabilityUnsupported:
            return None
        except SandboxUnavailable, BrowserRelayUnavailable:
            return None
        except OSError, httpx.HTTPError, ProviderGone, _engine_error():
            return None
        if not found:
            return None
        url = found[0].get("url")
        return str(url) if url else None

    async def resize_display(
        self, user_id: UUID, *, width: int, height: int, viewer: str | None = None
    ) -> str:
        """Fit the display to the pane somebody is watching it in.

        `start=False`: this follows a pane that is already open, so it must
        not be what wakes a sandbox. A resize with nothing to resize is not
        an error worth raising at a viewer -- the caller turns the refusal
        into "keep what you have", which is a worse fit rather than a broken
        picture.

        One display serves every session in the sandbox, so this is not
        session-scoped and the last request wins. `/vnc`'s docstring records
        per-session displays as the real answer.
        """
        relay = await self._relay(user_id, start=False)
        return await relay.resize_display(width=width, height=height, viewer=viewer)

    async def browser_command(
        self, user_id: UUID, action: dict[str, object]
    ) -> dict[str, object]:
        """One toolbar command, carried out by the relay; the tabs afterwards.

        `start=False`: the toolbar is above a screen that is already showing,
        and must not be what wakes a sandbox. The relay validates `action`
        against its own closed set again, so this side's validation is a
        courtesy to the caller and not the boundary.
        """
        # Delivered, unlike the polls: a toolbar can be the first thing to
        # reach a resumed sandbox's relay, which then has no token to check.
        relay = await self._relay(user_id, start=False)
        response = await relay.request(
            "POST", "/browser:command", json_body={"action": action}, timeout=40.0
        )
        if response.status_code != 200:
            raise BrowserRelayUnavailable(_relay_detail(response))
        body = response.json()
        return body if isinstance(body, dict) else {}

    async def viewers(self, user_id: UUID) -> int | None:
        """How many people the sandbox's own relay is serving.

        Asked of the relay rather than counted here: two viewers of one
        sandbox can arrive through different API workers, and a count local
        to one of them says zero while the other is still watching.
        """
        relay = await self._relay(user_id, start=False, deliver=False)
        return await relay.viewers()

    async def reset_display(self, user_id: UUID) -> str:
        """Put the display back to its resting size.

        Called when the last viewer disconnects. `start=False`, because a
        paused sandbox has no display to reset and waking one to tidy it up
        would be the opposite of the point.
        """
        relay = await self._relay(user_id, start=False)
        return await relay.reset_display()

    async def signed_in_sites(
        self, user_id: UUID, *, wake: bool = False
    ) -> ProfileCookies:
        """Which hosts the browser holds cookies for, and nothing else.

        `wake` off by default: rendering a settings page must not be what
        starts somebody's computer, so a paused sandbox answers
        `running: False` and an empty list instead. No cookie value crosses
        this boundary -- see `browser_relay/cookies.py`.
        """
        relay = await self._relay(user_id, start=wake)
        if wake:
            # Three things have to be up, and `wake` means all three: the
            # sandbox, the relay process inside it, and Chrome. Starting only
            # the first left this answering "asleep" about a machine that was
            # plainly running -- `_relay` delivers the token but starts
            # nothing, and `health(start=True)` is the only thing that runs
            # the relay's own start script.
            await relay.health(start=True)
        return await relay.profile_cookies(start=wake)

    async def forget_sites(
        self, user_id: UUID, *, domains: list[str], sites: list[str]
    ) -> int:
        """Drop the cookies for these hosts, and say how many went.

        Unlike the delete this replaces, which removed Lemma's encrypted copy
        and left the browser signed in, this signs the browser out.

        `sites` are the registrable domains those hosts roll up to. They go
        in the same call so the "they signed in here" mark leaves with the
        cookies rather than outliving them.
        """
        relay = await self._relay(user_id, start=True)
        await relay.health(start=True)
        await _require_private(relay, doing="forget a saved login")
        return await relay.forget_cookies(domains=domains, sites=sites)

    async def mark_signed_in(self, user_id: UUID, *, site: str) -> None:
        """Record that somebody said they signed in to this site.

        The one fact about a login that cannot be read back off the profile.
        Measured: `api.lemma.work`'s two session cookies and `youtube.com`'s
        six visitor cookies are indistinguishable by every flag CDP reports,
        so without this the list can only say "sites with cookies". See
        `sandbox_runtime/browser_relay/marks.py`.

        `start=False`: the browser has just been driven through a sign-in,
        so the relay is up -- and if it is not, a lost label must not be
        what fails a sign-in that worked.
        """
        relay = await self._relay(user_id, start=False)
        await relay.mark_signed_in(site=site)

    async def ensure_for_sign_in(
        self,
        user_id: UUID,
        *,
        origin: str,
        report: bool = False,
    ) -> dict[str, object] | None:
        """Put the site in front of the person before they arrive.

        Called when a sign-in is asked for, not when the person opens the link:
        by the time they arrive the browser may have retired for idleness, so
        this is a best effort that the arrival repeats. What it buys is the
        common case where they click straight away.

        `report` returns where the browser landed -- address and page title --
        which is how `already_signed_in` decides whether the person needs
        asking at all. Off by default because the other callers are opening a
        page for a person, not asking a question about it.
        """
        relay = await self._relay(user_id, start=True)
        await _require_private(relay, doing="sign in to a site")
        # The one browser, the one anybody watching is already looking at.
        # This used to open a Chrome named for the site, so that a capture
        # taken from it could only contain that site -- scoping by
        # construction, and the reason a sign-in then had to be carried into
        # the agent's own browser afterwards. Nothing is captured now.
        landed = await relay.ensure_browser(origin=origin, session=None, domain=None)
        return landed if report else None


def _is_host_relay(relay: object) -> bool:
    """Whether this is the Mac's browser, whose picture is made in-process."""
    from app.modules.workspace.services.host_browser.relay import HostBrowserRelay

    return isinstance(relay, HostBrowserRelay)


def _relay_detail(response: httpx.Response) -> str:
    """The relay's own sentence for a refusal, or its status if it gave none."""
    try:
        detail = response.json().get("detail")
    except ValueError, AttributeError:
        detail = None
    if isinstance(detail, str) and detail:
        return detail
    return f"the browser relay answered {response.status_code}"


async def _require_private(relay, *, doing: str) -> None:
    """Refuse to put anybody's session into a sandbox the internet can reach.

    On E2B every published port is a public name. New sandboxes are created
    with public traffic disabled and answer 403 without a per-sandbox token,
    but that flag is set at create and cannot be changed afterwards -- so a
    sandbox made before it existed stays open for its whole life. `reach_port`
    already reports which kind it is; until now nothing asked.

    It matters here more than anywhere else because of what is also in that
    sandbox: the agent-browser dashboard, republished on `0.0.0.0:4848` with
    nothing in front of it. It is not the passive viewer it was once described
    as -- it has a Storage panel that lists the browser's cookies and a console
    that evaluates script. Loading somebody's saved session into a browser
    behind that is handing their account to whoever finds the address.

    So all three paths into that browser refuse: loading a saved login, opening
    one for a sign-in, and attaching a viewer -- the last because attaching is
    also how somebody drives, and a password typed into a browser behind an
    open dashboard is the same exposure as a session loaded into one. An
    earlier draft of this argued that watching was safe because the viewer
    arrives over an authenticated socket. That is true of the socket and beside
    the point: what leaks is the sandbox's own address, which nothing about the
    viewer's credentials closes.
    """
    try:
        public = await relay.endpoint_is_public()
    except OSError, httpx.HTTPError, ProviderGone, _engine_error():
        # Cannot tell. Refusing on a failed probe would lock people out of a
        # working sandbox; this is the one place the safe answer is the
        # permissive one, because the *other* paths to this browser -- the ones
        # that could leak -- are gated by the same check when they run.
        return
    if not public:
        return
    logger.warning("workspace.browser_view.public_sandbox_refused.denied")
    raise BrowserRelayUnavailable(
        f"this computer's ports are reachable from the internet, so it will "
        f"not be used to {doing}. Restart it and try again -- a replacement is "
        f"created closed."
    )


__all__ = ["MODE_CONTROL", "MODE_VIEW", "BrowserViewService"]
