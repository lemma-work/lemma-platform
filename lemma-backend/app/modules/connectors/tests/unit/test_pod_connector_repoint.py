"""Moving a pod connector: what counts as the same connector, and the lock
that keeps a schedule from being bound to it while it moves.

The lock itself is Postgres's; these pin that both sides take the same one,
and that the move takes it before it looks for listening schedules -- the
order that makes "no schedule listens" still true when the move commits.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from app.modules.connectors.contracts import app_connectors
from app.modules.connectors.domain.auth_config import AuthConfigEntity
from app.modules.connectors.domain.connector import ConnectorKind
from app.modules.connectors.domain.pod_connector import (
    PodConnectorEntity,
    PodConnectorMode,
)
from app.modules.connectors.services import pod_connector_repoint
from app.modules.connectors.services.pod_connector_repoint import (
    repointed,
    same_connector,
)

pytestmark = pytest.mark.unit

ORG = uuid4()


def _install(
    connector_id: str = "crm",
    kind: ConnectorKind = ConnectorKind.HTTP,
    server_url: str | None = None,
) -> AuthConfigEntity:
    return AuthConfigEntity(
        id=uuid4(),
        organization_id=ORG,
        connector_id=connector_id,
        kind=kind,
        name=f"{connector_id}-{uuid4().hex[:4]}",
        config={"server_url": server_url} if server_url else None,
    )


@pytest.mark.parametrize(
    ("current", "target", "same"),
    [
        (_install(), _install(), True),
        (_install(), _install("erp"), False),
        (_install(kind=ConnectorKind.HTTP), _install(kind=ConnectorKind.MCP), False),
        # A path fix on the same server is the same server.
        (
            _install(server_url="https://api.acme.test/v1"),
            _install(server_url="https://API.acme.test/v2"),
            True,
        ),
        (
            _install(server_url="https://api.acme.test"),
            _install(server_url="https://api.other.test"),
            False,
        ),
        (
            _install(kind=ConnectorKind.MCP, server_url="https://mcp.a.test"),
            _install(kind=ConnectorKind.MCP, server_url="https://mcp.b.test"),
            False,
        ),
        # Nothing but the catalog names what a Composio install talks to.
        (
            _install(kind=ConnectorKind.COMPOSIO, server_url="https://a.test"),
            _install(kind=ConnectorKind.COMPOSIO, server_url="https://b.test"),
            True,
        ),
    ],
)
def test_the_same_connector_is_the_same_id_kind_and_server(current, target, same):
    assert same_connector(current, target) is same


class _Configs:
    def __init__(self, *installs: AuthConfigEntity) -> None:
        self._by_id = {install.id: install for install in installs}

    async def get(self, auth_config_id: UUID) -> AuthConfigEntity | None:
        return self._by_id.get(auth_config_id)


class _Session:
    def __init__(self, stored: UUID | None) -> None:
        self._stored = stored

    async def scalar(self, _statement: object) -> UUID | None:
        return self._stored


@pytest.mark.asyncio
async def test_the_move_holds_the_binding_lock_before_it_looks_for_schedules() -> None:
    current, target = _install(), _install()
    connector = PodConnectorEntity(
        pod_id=uuid4(),
        slug="crm",
        auth_config_id=current.id,
        mode=PodConnectorMode.PER_MEMBER,
    )
    order: list[str] = []

    async def lock(_session: object, pod_id: UUID, slug: str) -> None:
        assert (pod_id, slug) == (connector.pod_id, connector.slug)
        order.append("lock")

    async def schedules(*_args: object, **_kwargs: object) -> list[object]:
        order.append("schedules")
        return []

    moved, _ = await repointed(
        _Session(current.id),  # type: ignore[arg-type]
        auth_configs=_Configs(current, target),  # type: ignore[arg-type]
        pod_accounts=None,  # type: ignore[arg-type]
        connector=connector,
        auth_config_id=target.id,
        lock=lock,
        listening_schedules=schedules,
    )

    assert order == ["lock", "schedules"]
    assert moved.auth_config_id == target.id


@pytest.mark.asyncio
async def test_the_move_starts_from_what_the_row_says_under_the_lock() -> None:
    """Another move committed while this one waited: this one is checked
    against where the connector is now, not where it was read."""
    stale, moved_to, target = _install(), _install(), _install()
    connector = PodConnectorEntity(
        pod_id=uuid4(),
        slug="crm",
        auth_config_id=stale.id,
        mode=PodConnectorMode.PER_MEMBER,
    )

    async def lock(*_args: object) -> None:
        return None

    async def schedules(*_args: object, **_kwargs: object) -> list[object]:
        return []

    # Moving to where it already is now changes nothing.
    unchanged, installed = await repointed(
        _Session(moved_to.id),  # type: ignore[arg-type]
        auth_configs=_Configs(stale, moved_to, target),  # type: ignore[arg-type]
        pod_accounts=None,  # type: ignore[arg-type]
        connector=connector,
        auth_config_id=moved_to.id,
        lock=lock,
        listening_schedules=schedules,
    )
    assert unchanged.auth_config_id == moved_to.id
    assert installed.id == moved_to.id


@pytest.mark.asyncio
async def test_binding_a_schedule_takes_the_same_lock_first() -> None:
    # One lock for both sides: binding takes the function the move takes.
    assert (
        app_connectors.lock_pod_connector_binding
        is pod_connector_repoint.lock_pod_connector_binding
    )
    pod_id = uuid4()
    order: list[object] = []

    async def lock(_session: object, locked_pod: UUID, slug: str) -> None:
        order.append(("lock", locked_pod, slug))

    async def resolve(_uow: object, _ctx: object, **kwargs: object) -> str:
        order.append(("resolve", kwargs["pod_id"], kwargs["slug"]))
        return "resolved"

    class _Uow:
        session = object()

    result = await app_connectors.bind_pod_connector_or_app(
        _Uow(),  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        pod_id=pod_id,
        slug="crm",
        lock=lock,
        resolve=resolve,
    )

    assert result == "resolved"
    assert order == [("lock", pod_id, "crm"), ("resolve", pod_id, "crm")]
