"""Uninstalling a bundle: each part is checked once more before it goes."""

from uuid import uuid4

from app.modules.pod_bundle.application.installed_use_cases import (
    CHANGED_SINCE_PLAN,
    InstalledBundleUseCases,
    RemovalStep,
)
from app.modules.pod_bundle.domain.install_parts import (
    PlannedRemoval,
    RemovalAction,
    content_hash,
)
from app.modules.pod_bundle.domain.state import StepKind
from app.modules.pod_bundle.infrastructure.part_fingerprints import Fingerprint

V1 = content_hash({"v": 1})
V2 = content_hash({"v": 2})
PART_ID = uuid4()


class FakeRemover:
    """The pod as it is when the removal runs: ``edited`` changed since."""

    def __init__(self, *, edited: set[str]):
        self._edited = edited
        self.removed: list[str] = []

    async def current(self, kind, name):
        return Fingerprint(
            resource_id=PART_ID, content_hash=V2 if name in self._edited else V1
        )

    async def remove(self, kind, name):
        self.removed.append(name)


class PlannedUninstall(InstalledBundleUseCases):
    """The use cases with the plan given and the forgetting noted."""

    def __init__(self, names, remover):
        super().__init__(uow_factory=None, remover=remover)
        self._names = names
        self.forgot: tuple[list[str], bool] | None = None

    async def _plan_uninstall(self, **_kwargs):
        return [
            RemovalStep(
                removal=PlannedRemoval(
                    StepKind.FUNCTION,
                    name,
                    RemovalAction.DELETE,
                    "created by this bundle and unchanged since",
                    content_hash=V1,
                    resource_id=PART_ID,
                )
            )
            for name in self._names
        ]

    async def _forget(self, *, handled, whole, **_kwargs):
        self.forgot = ([step.removal.name for step in handled], whole)


async def test_a_part_edited_after_the_plan_is_kept_by_the_uninstall():
    remover = FakeRemover(edited={"tuned"})
    use_cases = PlannedUninstall(["plain", "tuned"], remover)

    outcome = await use_cases.uninstall(
        pod_id=uuid4(),
        user_id=uuid4(),
        bundle_key="shop",
        drop_data=True,
        dry_run=False,
    )

    assert remover.removed == ["plain"]
    statuses = {step.removal.name: step.status for step in outcome.steps}
    assert statuses == {"plain": "DONE", "tuned": "KEPT"}
    assert any(CHANGED_SINCE_PLAN in warning for warning in outcome.warnings)
    assert outcome.completed is True
    assert use_cases.forgot == (["plain", "tuned"], True)
