"""Releasing a machine whose Linux sandbox is switched off.

Desktop restarted without its VM and a machine's session was still open: the
machine stopped when the VM did, unobserved. Releasing it must end that
session where it was last seen running, not bill the stopped time since.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

# The lifecycle's imports register models whose relationships name other
# modules' (`Organization`, `Pod`); the ORM configures every mapper at once, so
# those are loaded as the app and the migrations load them.
from app.modules.identity.infrastructure import models as _identity  # noqa: F401
from app.modules.pod.infrastructure import models as _pod  # noqa: F401
from app.modules.schedule.infrastructure import models as _schedule  # noqa: F401
from app.modules.connectors.infrastructure import models as _connectors  # noqa: F401
from app.modules.agent.infrastructure import models as _agent  # noqa: F401
from app.modules.function.infrastructure import models as _function  # noqa: F401
from app.modules.workflow.infrastructure import models as _workflow  # noqa: F401
from app.modules.apps.infrastructure import models as _apps  # noqa: F401
from app.modules.datastore.infrastructure import models as _datastore  # noqa: F401
from app.modules.workspace.config import workspace_settings
from app.modules.workspace.domain.sandbox import SandboxKind, SandboxOwnerKind
from app.modules.workspace.infrastructure.machine_models import MachineSessionModel
from app.modules.workspace.infrastructure.models import SandboxModel
from app.modules.workspace.services.machine_lifecycle import MachineLifecycle
from app.modules.workspace.services.sandbox_service import SandboxService
from app.modules.workspace.tests.integration.test_sandbox_service import FakeProvider

pytestmark = pytest.mark.asyncio


async def _open_session(uow_factory, sandbox_id, *, last_metered: datetime) -> None:
    async with uow_factory() as uow:
        session: AsyncSession = uow.session
        await session.run_sync(
            lambda sync: MachineSessionModel.metadata.create_all(
                sync.connection(), tables=[MachineSessionModel.__table__]
            )
        )
        session.add(
            MachineSessionModel(
                sandbox_id=sandbox_id,
                size="small",
                compute_units_per_hour=1.0,
                billing_scope="user",
                # A user, so a closing slice would be written if one were asked
                # for -- and fail here, where the usage tables do not exist.
                user_id=uuid4(),
                started_at=last_metered - timedelta(hours=1),
                metered_until=last_metered,
            )
        )


async def test_a_machine_whose_vm_is_off_is_released_without_billing_the_gap(
    sandbox_uow_factory, monkeypatch
) -> None:
    SandboxService._inflight.clear()
    SandboxService._recent.clear()
    service = SandboxService(provider=FakeProvider(), uow_factory=sandbox_uow_factory)
    sandbox = await service.resolve(
        kind=SandboxKind.WORKSPACE, owner_kind=SandboxOwnerKind.USER, owner_id=uuid4()
    )
    last_metered = datetime.now(timezone.utc) - timedelta(hours=3)
    await _open_session(sandbox_uow_factory, sandbox.id, last_metered=last_metered)

    monkeypatch.setattr(workspace_settings, "provider", "lemma_local")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", False)
    await MachineLifecycle(sandbox_uow_factory).release(
        SimpleNamespace(id=sandbox.id), acting_user=uuid4()
    )

    async with sandbox_uow_factory() as uow:
        ended = (
            await uow.session.scalars(
                select(MachineSessionModel.ended_at).where(
                    MachineSessionModel.sandbox_id == sandbox.id
                )
            )
        ).one()
        desired = (
            await uow.session.scalars(
                select(SandboxModel.desired_state).where(SandboxModel.id == sandbox.id)
            )
        ).one()
    assert ended == last_metered, "the stopped time since was billed"
    assert desired == "released"
