"""Carrying out an upgrade's DELETE step."""

import pytest

from app.core.domain.errors import DomainError
from app.modules.pod_bundle.domain.errors import PartKeptError
from app.modules.pod_bundle.domain.state import PlanStep, StepAction, StepKind
from app.modules.pod_bundle.infrastructure.install_record import (
    TABLE_DETACHED,
    apply_removal,
)


class FakeRemover:
    def __init__(self, error=None):
        self.removed = []
        self._error = error

    async def remove(self, kind, name):
        if self._error is not None:
            raise self._error
        self.removed.append((kind, name))


def _delete(kind, name):
    return PlanStep(index=0, kind=kind, name=name, action=StepAction.DELETE)


async def test_a_table_is_detached_unless_the_apply_confirmed_losing_its_rows():
    remover = FakeRemover()
    step = _delete(StepKind.TABLE, "orders")
    with pytest.raises(PartKeptError, match=TABLE_DETACHED):
        await apply_removal(step, remover=remover, drop_data=False)
    assert remover.removed == []
    assert step.detail["detached"] is True

    await apply_removal(
        _delete(StepKind.TABLE, "orders"), remover=remover, drop_data=True
    )
    assert remover.removed == [(StepKind.TABLE, "orders")]


async def test_a_part_already_gone_counts_as_removed():
    gone = FakeRemover(DomainError("not found", code="X", status_code=404))
    await apply_removal(_delete(StepKind.FUNCTION, "f"), remover=gone, drop_data=False)

    refused = FakeRemover(DomainError("no", code="Y", status_code=403))
    with pytest.raises(DomainError):
        await apply_removal(
            _delete(StepKind.FUNCTION, "f"), remover=refused, drop_data=False
        )
