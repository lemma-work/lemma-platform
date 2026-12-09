"""Opening a paired user's host workspace, and the plumbing the host provider needs.

See docs/architecture/desktop-host-execution.md. The selection itself -- is
this run the owner's, is their Mac there -- belongs to the agent module, which
knows about runs. This module is told the answer and does what a workspace
does with it: make the sandbox row, open it on that host, and hand back the
root the host chose. The run records both (``control/run_records``); nothing
here stores which host a sandbox is on or which folder it opened.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from uuid import UUID

from app.core.infrastructure.db.session import async_session_maker
from app.core.infrastructure.db.uow_factory import SessionUnitOfWorkFactory
from app.core.log.log import get_logger
from app.modules.workspace.services.host_environment import host_cli_root
from app.modules.workspace.domain.host_execution import (
    MY_MAC_SLUG,
    HostFolder,
    HostTarget,
    HostWorkspace,
    conversation_of_host_sandbox_slug,
    host_sandbox_id,
    host_sandbox_slug,
    pinned_host_for,
)
from app.modules.workspace.domain.sandbox import SandboxKind, SandboxOwnerKind
from app.modules.workspace.infrastructure.sandbox_repository import (
    SandboxRepository,
)
from app.modules.workspace.providers.agent_host import (
    AgentHostSandboxProvider,
    HostOpRefused,
    sandbox_error,
)

logger = get_logger(__name__)

_OPEN_SECONDS = 30.0


class LinkTransport:
    """The Agent Host link client, speaking the provider's error vocabulary."""

    def __init__(self, client=None) -> None:
        self._client = client

    def _link(self):
        if self._client is None:
            from app.modules.agent.contracts.host_execution import AgentHostOpClient

            self._client = AgentHostOpClient()
        return self._client

    async def request(
        self,
        *,
        host_id: UUID,
        workspace: UUID,
        method: str,
        params: dict[str, object],
        deadline_at: datetime,
    ) -> dict[str, object]:
        return await self._refusing(
            self._link().request(
                host_id=host_id,
                workspace=workspace,
                method=method,
                params=params,
                deadline_at=deadline_at,
            )
        )

    async def send(
        self,
        *,
        host_id: UUID,
        workspace: UUID,
        method: str,
        params: dict[str, object],
        data: bytes,
        deadline_at: datetime,
    ) -> dict[str, object]:
        return await self._refusing(
            self._link().send(
                host_id=host_id,
                workspace=workspace,
                method=method,
                params=params,
                data=data,
                deadline_at=deadline_at,
            )
        )

    async def receive(
        self,
        *,
        host_id: UUID,
        workspace: UUID,
        method: str,
        params: dict[str, object],
        max_bytes: int,
        deadline_at: datetime,
    ) -> tuple[dict[str, object], bytes]:
        return await self._refusing(
            self._link().receive(
                host_id=host_id,
                workspace=workspace,
                method=method,
                params=params,
                max_bytes=max_bytes,
                deadline_at=deadline_at,
            )
        )

    async def _refusing[T](self, call: Awaitable[T]) -> T:
        from app.modules.agent.contracts.host_execution import AgentHostOpError

        try:
            return await call
        except AgentHostOpError as exc:
            raise HostOpRefused(exc.kind, exc.message, retryable=exc.retryable) from exc


class SqlHostTargets:
    """A host sandbox's host, derived rather than stored.

    The sandbox row names the conversation (its slug) and the user (its
    owner); the agent module answers which of that user's hosts the
    conversation's runs chose. See ``agent.contracts.host_execution``.
    """

    def __init__(
        self,
        uow_factory=None,
        *,
        conversation_host: Callable[..., Awaitable[tuple[UUID | None, str | None]]]
        | None = None,
        connected_host: Callable[[UUID], Awaitable[UUID | None]] | None = None,
    ) -> None:
        self._uow_factory = uow_factory or SessionUnitOfWorkFactory(async_session_maker)
        #: ``host_for_host_sandbox``; injectable so a test states the answer.
        self._conversation_host = conversation_host
        #: ``host_execution_host_id``, for My machine's own sandbox; likewise.
        self._connected_host = connected_host

    async def target(self, sandbox_id: UUID) -> HostTarget | None:
        host_for_host_sandbox = self._conversation_host
        if host_for_host_sandbox is None:
            from app.modules.agent.contracts.host_execution import (
                host_for_host_sandbox,
            )

        async with self._uow_factory() as uow:
            sandbox = await SandboxRepository(uow).get(sandbox_id)
        if sandbox is not None and sandbox.slug == MY_MAC_SLUG:
            return await self._my_mac(sandbox.owner_id)
        conversation_id = (
            conversation_of_host_sandbox_slug(sandbox.slug) if sandbox else None
        )
        if sandbox is None or conversation_id is None:
            return None
        pin = pinned_host_for(sandbox_id)
        if pin is not None:
            # The calling run's own record: a run never follows the
            # conversation to a Mac another run chose.
            return HostTarget(
                host_id=pin.host_id, conversation_id=conversation_id, root=pin.root
            )
        host_id, root = await host_for_host_sandbox(
            conversation_id=conversation_id, user_id=sandbox.owner_id
        )
        if host_id is None:
            return None
        return HostTarget(host_id=host_id, conversation_id=conversation_id, root=root)

    async def _my_mac(self, user_id: UUID) -> HostTarget | None:
        """My machine's own sandbox goes to the Mac its owner's runs would:
        the host a new run of theirs would be sent to, if one is connected."""
        connected_host = self._connected_host
        if connected_host is None:
            from app.modules.agent.contracts.host_execution import (
                host_execution_host_id as connected_host,
            )
        host_id = await connected_host(user_id)
        if host_id is None:
            return None
        return HostTarget(host_id=host_id, conversation_id=None)

    async def folder(self, conversation_id: UUID) -> HostFolder | None:
        from app.modules.agent.contracts.host_execution import host_folder_for

        return await host_folder_for(conversation_id)


def build_host_provider(*, lemma_cli: str | None = None) -> AgentHostSandboxProvider:
    return AgentHostSandboxProvider(
        LinkTransport(),
        SqlHostTargets(),
        lemma_cli=lemma_cli or host_cli_root(),
    )


def host_provider_of(service) -> AgentHostSandboxProvider | None:
    """The host provider behind a sandbox service, when this install has one."""
    host = getattr(getattr(service, "_provider", None), "host", None)
    return host if isinstance(host, AgentHostSandboxProvider) else None


async def open_host_workspace(
    *,
    owner_id: UUID,
    conversation_id: UUID,
    host_id: UUID,
    day: str,
    slug: str,
    root_hint: str | None,
    service=None,
) -> HostWorkspace:
    """Make a conversation's host sandbox, open it on this host, name its root.

    Raises a ``sandbox_runtime`` error when the Mac cannot open it -- which,
    at selection time, is the caller's cue to run in the VM instead: nothing
    has run anywhere yet, so nothing moves.
    """
    from app.modules.workspace.services.sandbox_composition import (
        get_sandbox_service,
    )

    service = service or get_sandbox_service()
    provider = host_provider_of(service)
    if provider is None:
        from sandbox_runtime.errors import SandboxRejected

        raise SandboxRejected("this installation does not run commands on a host")
    sandbox_id = host_sandbox_id(conversation_id)
    await service.resolve(
        kind=SandboxKind.WORKSPACE,
        owner_kind=SandboxOwnerKind.USER,
        owner_id=owner_id,
        slug=host_sandbox_slug(conversation_id),
        sandbox_id=sandbox_id,
    )
    handle = await service.ensure(sandbox_id)
    root = await provider.open_workspace(
        handle.sandbox_id,
        host_id=host_id,
        conversation_id=conversation_id,
        folder=HostFolder(day=day, slug=slug, root_hint=root_hint),
        deadline_at=datetime.now(timezone.utc) + timedelta(seconds=_OPEN_SECONDS),
    )
    logger.info(
        "workspace.host_workspace.opened",
        sandbox_id=str(sandbox_id),
        host_id=str(host_id),
        bound_folder=root_hint is not None,
    )
    return HostWorkspace(sandbox_id=sandbox_id, root=root)


__all__ = [
    "HostOpRefused",
    "LinkTransport",
    "SqlHostTargets",
    "build_host_provider",
    "host_provider_of",
    "open_host_workspace",
    "sandbox_error",
]
