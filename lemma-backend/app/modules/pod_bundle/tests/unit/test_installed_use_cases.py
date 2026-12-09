"""Uninstalling a bundle: each part is checked once more before it goes."""

from contextlib import asynccontextmanager
from uuid import uuid4

import pytest

from app.modules.pod_bundle.application.installed_use_cases import (
    CHANGED_SINCE_PLAN,
    InstalledBundleUseCases,
    RemovalStep,
)
from app.modules.pod_bundle.domain.errors import (
    BundleInstallPartHeldError,
    BundleInstallPartUnknownError,
)
from app.modules.pod_bundle.domain.install_parts import (
    PartOrigin,
    PlannedRemoval,
    RecordedPart,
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


class ClaimStore:
    """The install records, as a claim reads and writes them."""

    def __init__(self, parts, *, made_elsewhere=None):
        self._parts = parts
        self._elsewhere = made_elsewhere or {}
        self.claimed = []
        self.ensured = []

    async def get_install(self, bundle_key):
        from types import SimpleNamespace

        return SimpleNamespace(id=PART_ID)

    async def parts(self, install_id):
        from types import SimpleNamespace

        return [SimpleNamespace(part=part, created_at=None) for part in self._parts]

    async def made_elsewhere(self, bundle_key, kind, name):
        return self._elsewhere.get(name, [])

    async def ensure_install(self, bundle_key, *, version, digest, installed_by):
        self.ensured.append((bundle_key, version))
        return PART_ID

    async def claim_part(self, install_id, write):
        self.claimed.append((write.kind, write.name, write.origin))


class ClaimingUseCases(InstalledBundleUseCases):
    def __init__(self, store):
        super().__init__(uow_factory=None)
        self.store = store
        self.committed = False

    @asynccontextmanager
    async def _scope(self, pod_id, user_id):
        from types import SimpleNamespace

        async def commit():
            self.committed = True

        yield SimpleNamespace(
            uow=SimpleNamespace(commit=commit),
            ctx=None,
            store=self.store,
            fingerprints=PodParts(),
        )


class PodParts:
    """The pod holds every part but ``ghost``."""

    async def current(self, kind, name):
        return None if name == "ghost" else Fingerprint(PART_ID, V1)


async def _claim(use_cases, *, parts=(), every_adopted=False):
    return await use_cases.claim_parts(
        pod_id=uuid4(),
        user_id=uuid4(),
        bundle_key="shop",
        parts=list(parts),
        every_adopted=every_adopted,
    )


async def test_claiming_every_adopted_part_records_each_as_made():
    store = ClaimStore(
        [
            RecordedPart(StepKind.AGENT, "helper", PartOrigin.ADOPTED, V1),
            RecordedPart(StepKind.TABLE, "orders", PartOrigin.CREATED, V1),
        ]
    )
    use_cases = ClaimingUseCases(store)

    await _claim(use_cases, every_adopted=True)

    assert store.claimed == [(StepKind.AGENT, "helper", PartOrigin.CREATED)]
    assert store.ensured == [("shop", None)]
    assert use_cases.committed


async def test_a_claim_naming_a_part_the_pod_lacks_or_another_bundle_made_writes_nothing():
    lacking = ClaimingUseCases(ClaimStore([]))
    with pytest.raises(BundleInstallPartUnknownError):
        await _claim(lacking, parts=[(StepKind.AGENT, "ghost")])
    assert lacking.store.claimed == [] and not lacking.committed

    held = ClaimingUseCases(ClaimStore([], made_elsewhere={"orders": ["journal"]}))
    with pytest.raises(BundleInstallPartHeldError, match="journal"):
        await _claim(
            held, parts=[(StepKind.AGENT, "helper"), (StepKind.TABLE, "orders")]
        )
    assert held.store.claimed == [] and not held.committed
