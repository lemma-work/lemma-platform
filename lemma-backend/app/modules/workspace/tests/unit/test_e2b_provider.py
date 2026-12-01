from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from sandbox_runtime.protocol import (
    ByteRange,
    EnvironmentVariable,
    StartProcessRequest,
    TerminalSize,
)

from sandbox_runtime.errors import (
    SandboxPathNotFound,
    SandboxUnavailable,
)
from sandbox_runtime.paths import WORKSPACE_ROOT
from app.modules.workspace.domain.sandbox import SandboxKind
from app.modules.workspace.providers import naming
from app.modules.workspace.providers.base import (
    ProviderCreateSpec,
    ProviderFailed,
    ProviderGone,
    ProviderInstance,
    ProviderRejected,
)
from app.modules.workspace.providers.e2b import (
    E2BProviderConfig,
    E2BSandboxProvider,
)
from app.modules.workspace.providers.e2b_common import (
    DEFAULT_METADATA_NAMESPACE,
    META_EPOCH,
    META_PROFILE_DIGEST,
    META_SANDBOX_ID,
    META_TEMPLATE,
)
from app.modules.workspace.testing.fake_e2b import (
    AuthenticationException,
    FakeE2B,
    FakeSandboxSdk,
    NotFoundException,
    RateLimitException,
    envd_client_class,
)

pytestmark = pytest.mark.asyncio


def _deadline() -> datetime:
    return datetime.now(timezone.utc) + timedelta(seconds=30)


def _expiring_deadline() -> datetime:
    """A deadline for the tests that assert on giving up.

    `wait_ready` now spends the caller's whole budget polling, so a test of
    the never-answers path spends it too -- in real seconds. The 30s
    `_deadline` made one of these the slowest test in the unit suite at 20s
    (its poll capped at `ensure_serving`'s old default), and honouring the
    deadline would have made it 30. What these two assert is the shape of
    the giving-up, not how long a caller is willing to wait for it, so they
    ask for the shortest budget that still gets a poll.
    """
    return datetime.now(timezone.utc) + timedelta(milliseconds=50)


@pytest.fixture
def world() -> FakeE2B:
    return FakeE2B()


@pytest.fixture
def provider(world: FakeE2B, monkeypatch) -> E2BSandboxProvider:
    return _provider(world, monkeypatch)


def _provider(world: FakeE2B, monkeypatch, **seams) -> E2BSandboxProvider:
    instance = E2BSandboxProvider(
        E2BProviderConfig(
            api_key="test-key",
            workspace_template="lemma-workspace",
            function_template="lemma-function",
            # Stated, because the config no longer supplies one. The META_*
            # constants this module asserts against are built from this same
            # value, so the pair has to be named together or the assertions
            # would be checking the fixture against itself.
            metadata_namespace=DEFAULT_METADATA_NAMESPACE,
        ),
        **seams,
    )
    # Reading a file no longer goes through the SDK: it is an HTTP GET to
    # envd, so that the byte range asked for is the byte range transferred.
    # The client is built per call against a signed per-file URL, so the
    # substitution is at the class and the provider's own request code runs.
    monkeypatch.setattr(
        "app.modules.workspace.providers.e2b_ranged_read.httpx.AsyncClient",
        envd_client_class(world),
    )
    # Only the SDK is substituted. The query type comes through the SDK itself,
    # so this one patch is enough and the real e2b package is never imported.
    monkeypatch.setattr(
        type(instance), "_sdk", property(lambda self: world.sandbox_class())
    )
    return instance


def _spec(sandbox_id, *, epoch: int = 1, **overrides) -> ProviderCreateSpec:
    defaults = {
        "sandbox_id": sandbox_id,
        "kind": SandboxKind.WORKSPACE,
        "epoch": epoch,
        "name": naming.container_name(sandbox_id, SandboxKind.WORKSPACE, epoch),
        "image": "",
        "profile_name": "workspace",
        "profile_digest": "sha256:" + "a" * 64,
        "deadline_at": _deadline(),
    }
    defaults.update(overrides)
    return ProviderCreateSpec(**defaults)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Identity, which E2B carries in metadata rather than in a name
# ---------------------------------------------------------------------------


async def test_a_sandbox_is_labelled_with_the_identity_it_belongs_to(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    sandbox_id = uuid4()
    await provider.create(_spec(sandbox_id, epoch=3))

    metadata = world.created[0]["metadata"]
    assert metadata[META_SANDBOX_ID] == str(sandbox_id)
    assert metadata[META_EPOCH] == "3"


async def test_creating_twice_yields_one_sandbox(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """Same property as the deterministic container name on Docker, reached by
    a metadata query instead: a retry finds what a lost response left behind."""
    sandbox_id = uuid4()

    first = await provider.create(_spec(sandbox_id))
    second = await provider.create(_spec(sandbox_id))

    assert first.provider_id == second.provider_id
    assert len(world.created) == 1


async def test_a_new_epoch_adopts_the_same_sandbox(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """Deliberately unlike Docker, and this is the important difference.

    On Docker a new epoch means a new container while the volume persists. Here
    the sandbox *is* the disk, so making a second one for a new epoch would
    leave the user's files in the first. Identity alone decides; the fence is
    the E2B sandbox id, which only changes when the sandbox really is new.
    """
    sandbox_id = uuid4()
    first = await provider.create(_spec(sandbox_id, epoch=1))
    second = await provider.create(
        _spec(
            sandbox_id,
            epoch=2,
            name=naming.container_name(sandbox_id, SandboxKind.WORKSPACE, 2),
        )
    )

    assert first.provider_id == second.provider_id
    assert len(world.created) == 1
    assert first.storage_adopted is False, "the first provision made the disk"
    assert second.storage_adopted is True, "the second adopted it"


async def test_another_sandboxes_metadata_is_never_matched(
    provider: E2BSandboxProvider,
) -> None:
    await provider.create(_spec(uuid4()))
    assert (
        await provider.inspect(
            naming.container_name(uuid4(), SandboxKind.WORKSPACE, 1),
            deadline_at=_deadline(),
        )
        is None
    )


async def test_a_foreign_name_is_not_looked_up_at_all(
    provider: E2BSandboxProvider,
) -> None:
    assert await provider.inspect("postgres", deadline_at=_deadline()) is None


# ---------------------------------------------------------------------------
# Suspend, which E2B supports natively
# ---------------------------------------------------------------------------


async def test_release_pauses_rather_than_destroying(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """Pausing keeps the filesystem, so a released workspace resumes with the
    user's files intact instead of being rebuilt."""
    instance = await provider.create(_spec(uuid4()))

    await provider.release(
        instance, kind=SandboxKind.WORKSPACE, deadline_at=_deadline()
    )

    assert world.paused == [instance.provider_id]
    assert world.killed == []
    assert instance.provider_id in world.sandboxes


async def test_a_paused_sandbox_is_found_and_resumed(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    sandbox_id = uuid4()
    instance = await provider.create(_spec(sandbox_id))
    await provider.release(
        instance, kind=SandboxKind.WORKSPACE, deadline_at=_deadline()
    )

    found = await provider.inspect(
        naming.container_name(sandbox_id, SandboxKind.WORKSPACE, 1),
        deadline_at=_deadline(),
    )
    assert found is not None and found.provider_id == instance.provider_id

    await provider.wait_ready(
        found, kind=SandboxKind.WORKSPACE, deadline_at=_deadline()
    )
    assert world.sandboxes[instance.provider_id].state == "running"
    # Resuming must not create a second sandbox.
    assert len(world.created) == 1


async def test_destroying_something_already_gone_is_success(
    provider: E2BSandboxProvider,
) -> None:
    await provider.destroy(
        naming.container_name(uuid4(), SandboxKind.WORKSPACE, 1),
        deadline_at=_deadline(),
    )


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------


async def test_storage_is_the_sandbox_not_a_volume(
    provider: E2BSandboxProvider,
) -> None:
    """Production holds zero volumes: every workspace's files live inside a
    paused sandbox. Reporting a volume would send the service looking for a
    disk that does not exist, and creating one would leave the real files
    behind."""
    from app.modules.workspace.providers.base import ProviderStorageKind

    assert provider.storage_kind is ProviderStorageKind.SANDBOX_NATIVE
    assert (
        await provider.find_volume(sandbox_id=uuid4(), deadline_at=_deadline()) is None
    )
    with pytest.raises(ProviderRejected):
        await provider.ensure_volume(
            sandbox_id=uuid4(), name="lemma-vol-x-1", deadline_at=_deadline()
        )


async def test_a_sandbox_is_made_from_the_template_not_from_an_image(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """On E2B the image settings are inert, and operators need to know it.

    `WORKSPACE_IMAGE` and `FUNCTION_IMAGE` describe an OCI artifact, which is
    what the Docker and lemma_local providers pull. E2B is made from a
    template instead, so a deployment on E2B that carefully pins an image is
    pinning nothing. Passing a deliberately wrong image here proves the
    provider never consults it.
    """
    sandbox_id = uuid4()

    await provider.create(_spec(sandbox_id, image="wrong-registry/nope@sha256:bad"))

    assert world.created[0]["template"] == "lemma-workspace"


async def test_a_function_sandbox_uses_the_function_template(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    await provider.create(_spec(uuid4(), kind=SandboxKind.FUNCTION))

    assert world.created[0]["template"] == "lemma-function"


async def test_a_sandbox_from_the_same_template_build_is_adopted(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """The fence must not cost E2B its whole reason for adopting: the paused
    sandbox holding the user's files has to come back."""
    from app.modules.workspace.testing.fake_e2b import FakeSandboxInfo

    sandbox_id = uuid4()
    spec = _spec(sandbox_id)
    world.sandboxes["paused-with-files"] = FakeSandboxInfo(
        sandbox_id="paused-with-files",
        state="paused",
        metadata={
            META_SANDBOX_ID: str(sandbox_id),
            META_PROFILE_DIGEST: spec.profile_digest,
            META_TEMPLATE: "lemma-workspace",
        },
    )

    instance = await provider.create(spec)

    assert instance.provider_id == "paused-with-files"
    assert instance.storage_adopted is True
    assert world.created == [], "a second sandbox would strand the real one"
    assert world.killed == []


async def test_a_workspace_on_a_different_template_keeps_its_disk(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """A published template must reach existing workspaces without killing them.

    This test asserted the opposite, and the reasoning was sound at the time.
    Adoption compared only `profile_digest`, a hand-maintained environment
    variable sitting at its default, so a workspace stayed on whatever template
    it was first created on for as long as it lived -- hundreds of sandboxes
    across several older templates, through releases each meant to fix the
    workspaces that were failing. Replacing them was the only way to reach them.

    It was also the only way to destroy them, because here the sandbox is the
    disk. So publishing a template and wiping the fleet were the same act. The
    first-party code that forced nearly every publication is now installed into
    a running sandbox instead, which means repairing a workspace no longer
    requires replacing it -- and this stops.
    """
    from app.modules.workspace.testing.fake_e2b import FakeSandboxInfo

    sandbox_id = uuid4()
    spec = _spec(sandbox_id)
    world.sandboxes["on-last-months-template"] = FakeSandboxInfo(
        sandbox_id="on-last-months-template",
        state="paused",
        metadata={
            META_SANDBOX_ID: str(sandbox_id),
            META_PROFILE_DIGEST: spec.profile_digest,
            META_TEMPLATE: "lemma-workspace-but-older",
        },
    )

    instance = await provider.create(spec)

    assert world.killed == []
    assert world.created == []
    assert instance.provider_id == "on-last-months-template"
    assert instance.storage_adopted is True
    # Still answerable: tolerating drift is not the same as forgetting it, and
    # the base image is what a later migration has to find these by.
    assert instance.template == "lemma-workspace-but-older"


async def test_a_workspace_with_no_recorded_template_keeps_its_disk(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """Unstamped means "created before anything recorded this", so it is at least
    one template behind by construction -- and it is still not a reason to delete
    somebody's files. It reports as drifted and is adopted."""
    from app.modules.workspace.testing.fake_e2b import FakeSandboxInfo

    sandbox_id = uuid4()
    spec = _spec(sandbox_id)
    world.sandboxes["unstamped"] = FakeSandboxInfo(
        sandbox_id="unstamped",
        state="paused",
        metadata={
            META_SANDBOX_ID: str(sandbox_id),
            META_PROFILE_DIGEST: spec.profile_digest,
        },
    )

    instance = await provider.create(spec)

    assert world.killed == []
    assert instance.storage_adopted is True
    assert instance.template is None


async def test_a_function_on_a_different_template_is_still_replaced(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """The asymmetry between the two kinds is the whole policy, so pin it.

    A function sandbox owns no durable disk -- it refetches an immutable
    artifact -- so replacing it costs a cold start and nothing else, and leaving
    it stale has already cost a P0: a runtime the backend could no longer talk
    to answered 502 for 100 minutes. A workspace is the disk, so the same drift
    gets the opposite answer. Nothing may flatten these two rules together.
    """
    from app.modules.workspace.testing.fake_e2b import FakeSandboxInfo

    sandbox_id = uuid4()
    spec = _spec(sandbox_id, kind=SandboxKind.FUNCTION)
    world.sandboxes["old-function"] = FakeSandboxInfo(
        sandbox_id="old-function",
        state="paused",
        metadata={
            META_SANDBOX_ID: str(sandbox_id),
            META_PROFILE_DIGEST: spec.profile_digest,
            META_TEMPLATE: "lemma-function-but-older",
        },
    )

    instance = await provider.create(spec)

    assert world.killed == ["old-function"]
    assert instance.storage_adopted is False


async def test_a_created_sandbox_records_the_template_it_was_built_from(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """More load-bearing now, not less.

    It used to feed a fence that killed. It now feeds the only record of what a
    workspace is actually running, which is what a non-destructive migration
    would have to select on.
    """
    await provider.create(_spec(uuid4()))

    assert world.created[0]["metadata"][META_TEMPLATE] == "lemma-workspace"


async def test_a_workspace_from_an_older_template_build_keeps_its_disk(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """Drift is tolerated for workspaces, because here the sandbox is the disk.

    This branch used to kill the sandbox to adopt the new digest -- and the
    digest comes from `WORKSPACE_PROFILE_DIGEST`, an environment variable. So
    editing one env var and deploying wiped every workspace in the fleet on the
    first ensure after rollout, with nothing to restore from. `Sandbox fabric`
    README section 6 already stated the intent: "While a workspace owns a disk
    it keeps running the profile it was created with, no generation fence is
    raised, and nothing is replaced." The accepted cost, stated there too, is
    that a workspace may run an N-1 template until it is next created from
    scratch.
    """
    from app.modules.workspace.testing.fake_e2b import FakeSandboxInfo

    sandbox_id = uuid4()
    world.sandboxes["older-build"] = FakeSandboxInfo(
        sandbox_id="older-build",
        state="paused",
        metadata={
            META_SANDBOX_ID: str(sandbox_id),
            META_PROFILE_DIGEST: "sha256:" + "b" * 64,
            # On the configured template, so this isolates the digest rule
            # from template drift. Both are tolerated for a workspace now, and
            # this test is what pins the digest half of that.
            META_TEMPLATE: "lemma-workspace",
        },
    )

    instance = await provider.create(_spec(sandbox_id))

    assert world.killed == [], "a workspace's files must survive a digest bump"
    assert instance.provider_id == "older-build", "and it keeps serving them"


async def test_a_function_from_an_older_template_build_is_replaced(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """Functions own no durable disk, so adopting a new digest costs a restart."""
    from app.modules.workspace.testing.fake_e2b import FakeSandboxInfo

    sandbox_id = uuid4()
    world.sandboxes["older-build"] = FakeSandboxInfo(
        sandbox_id="older-build",
        state="paused",
        metadata={
            META_SANDBOX_ID: str(sandbox_id),
            META_PROFILE_DIGEST: "sha256:" + "b" * 64,
        },
    )

    instance = await provider.create(_spec(sandbox_id, kind=SandboxKind.FUNCTION))

    assert world.killed == ["older-build"]
    assert instance.provider_id != "older-build"
    assert instance.storage_adopted is False
    assert len(world.created) == 1


async def test_a_running_match_is_preferred_over_a_paused_duplicate(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """An earlier failure can leave two sandboxes for one identity; the one
    actually serving must not be shadowed by the stale one."""
    from app.modules.workspace.testing.fake_e2b import FakeSandboxInfo

    sandbox_id = uuid4()
    spec = _spec(sandbox_id)
    for name, state in (("stale", "paused"), ("live", "running")):
        world.sandboxes[name] = FakeSandboxInfo(
            sandbox_id=name,
            state=state,
            # Both satisfy the reuse fences -- current profile digest, current
            # template -- so this exercises the ordering rule on its own.
            metadata={
                META_SANDBOX_ID: str(sandbox_id),
                META_PROFILE_DIGEST: spec.profile_digest,
                META_TEMPLATE: "lemma-workspace",
            },
        )

    instance = await provider.create(spec)
    assert instance.provider_id == "live"


# ---------------------------------------------------------------------------
# Processes: streaming callbacks become a resumable cursor
# ---------------------------------------------------------------------------


async def test_streamed_output_becomes_a_readable_cursor(
    provider: E2BSandboxProvider, monkeypatch
) -> None:
    """The core adaptation. E2B pushes output; every caller above pulls it."""
    from app.modules.workspace.testing.fake_output_buffer import InMemoryOutputBuffer

    buffer = InMemoryOutputBuffer()
    monkeypatch.setattr(provider, "_output", buffer)
    monkeypatch.setattr(provider, "_remember_pid", buffer.remember_pid)
    monkeypatch.setattr(provider, "_recall_pid", buffer.recall_pid)

    instance = await provider.create(_spec(uuid4()))
    operation_id = uuid4()
    process_id = await provider.start_process(
        instance,
        StartProcessRequest(
            operation_id=operation_id,
            shell_command="echo hi",
            argv=None,
            cwd=WORKSPACE_ROOT,
            environment=(EnvironmentVariable(name="A", value="1"),),
            tty=None,
            output_limit_bytes=1024,
            deadline_at=_deadline(),
            initial_input=None,
        ),
        deadline_at=_deadline(),
    )

    assert process_id == str(operation_id), "the caller's id is the handle"

    snapshot = await provider.read_process_output(
        instance,
        process_id=process_id,
        after_sequence=0,
        wait_seconds=0,
        deadline_at=_deadline(),
    )
    assert b"echo hi" in b"".join(chunk.data for chunk in snapshot.chunks)

    # A second read from the delivered position returns nothing new, which is
    # what makes polling cheap instead of re-delivering the whole buffer.
    again = await provider.read_process_output(
        instance,
        process_id=process_id,
        after_sequence=snapshot.next_sequence,
        wait_seconds=0,
        deadline_at=_deadline(),
    )
    assert again.chunks == ()


async def test_a_tty_process_streams_on_the_pty_channel(
    provider: E2BSandboxProvider, monkeypatch
) -> None:
    from app.modules.workspace.testing.fake_output_buffer import InMemoryOutputBuffer

    buffer = InMemoryOutputBuffer()
    monkeypatch.setattr(provider, "_output", buffer)
    monkeypatch.setattr(provider, "_remember_pid", buffer.remember_pid)
    monkeypatch.setattr(provider, "_recall_pid", buffer.recall_pid)

    instance = await provider.create(_spec(uuid4()))
    await provider.start_process(
        instance,
        StartProcessRequest(
            operation_id=uuid4(),
            shell_command="bash",
            argv=None,
            cwd=WORKSPACE_ROOT,
            environment=(),
            tty=TerminalSize(rows=24, cols=80),
            output_limit_bytes=1024,
            deadline_at=_deadline(),
            initial_input=None,
        ),
        deadline_at=_deadline(),
    )

    channels = {chunk.channel.value for chunk in buffer.all_chunks()}
    assert "pty" in channels


# ---------------------------------------------------------------------------
# Process lifetime, which E2B enforces and defaults to one minute
# ---------------------------------------------------------------------------


@pytest.fixture
def buffered_provider(provider: E2BSandboxProvider, monkeypatch) -> E2BSandboxProvider:
    from app.modules.workspace.testing.fake_output_buffer import InMemoryOutputBuffer

    buffer = InMemoryOutputBuffer()
    monkeypatch.setattr(provider, "_output", buffer)
    monkeypatch.setattr(provider, "_remember_pid", buffer.remember_pid)
    monkeypatch.setattr(provider, "_recall_pid", buffer.recall_pid)
    return provider


async def _start(provider: E2BSandboxProvider, *, deadline_at, tty=None) -> None:
    instance = await provider.create(_spec(uuid4()))
    await provider.start_process(
        instance,
        StartProcessRequest(
            operation_id=uuid4(),
            shell_command="npm run build",
            argv=None,
            cwd=WORKSPACE_ROOT,
            environment=(),
            tty=tty,
            output_limit_bytes=1024,
            deadline_at=deadline_at,
            initial_input=None,
        ),
        deadline_at=deadline_at,
    )


@pytest.mark.parametrize("tty", [None, TerminalSize(rows=24, cols=80)])
async def test_a_process_lives_as_long_as_its_deadline_says(
    buffered_provider: E2BSandboxProvider, world: FakeE2B, tty
) -> None:
    """The regression that cost every long build its last 59 minutes.

    E2B kills a command at `timeout` and defaults that to 60 seconds. This
    provider accepted a `deadline_at` on every operation and passed it to
    nothing, so a build given an hour was killed after a minute — mid-flight,
    while the agent was still polling it. Both process kinds are checked
    because they are started through different SDK calls with the same default.
    """
    await _start(
        buffered_provider,
        deadline_at=datetime.now(timezone.utc) + timedelta(hours=1),
        tty=tty,
    )

    assert world.process_timeouts, "no process was started"
    granted = world.process_timeouts[-1]
    assert granted is not None, "no lifetime passed: E2B would apply its 60s default"
    assert granted == pytest.approx(3600, abs=5)


async def test_an_expired_deadline_does_not_become_an_immortal_process(
    buffered_provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """E2B reads a non-positive timeout as "no timeout"."""
    await _start(
        buffered_provider,
        deadline_at=datetime.now(timezone.utc) - timedelta(minutes=5),
    )

    granted = world.process_timeouts[-1]
    assert granted is not None and granted > 0


# ---------------------------------------------------------------------------
# Filesystem
# ---------------------------------------------------------------------------


async def test_files_round_trip(provider: E2BSandboxProvider) -> None:
    instance = await provider.create(_spec(uuid4()))

    async def payload():
        yield b"contents"

    stat = await provider.write_file(
        instance,
        path=f"{WORKSPACE_ROOT}/a.txt",
        data=payload(),
        expected_sha256=None,
        deadline_at=_deadline(),
    )
    assert stat.path == f"{WORKSPACE_ROOT}/a.txt"
    # E2B's write answer has no size; the reply says what was written.
    assert stat.size_bytes == len(b"contents")

    chunks = [
        chunk
        async for chunk in provider.open_file(
            instance,
            path=f"{WORKSPACE_ROOT}/a.txt",
            byte_range=ByteRange(offset=0, length=None),
            deadline_at=_deadline(),
        )
    ]
    assert b"".join(chunks) == b"contents"


async def test_a_range_transfers_only_that_range(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """The reason this stopped going through `files.read`.

    That call has no notion of a range: it returned the whole file and the
    provider sliced it afterwards. The workspace file API caps a response at
    8 MiB and its clients read anything larger as a series of ranges, so a
    1 GiB download was 128 requests of 1 GiB each -- 128 GiB over the wire,
    and a gigabyte resident in this process every time.
    """
    instance = await provider.create(_spec(uuid4()))
    world.files[f"{WORKSPACE_ROOT}/big.bin"] = bytes(range(256)) * 64

    chunks = [
        chunk
        async for chunk in provider.open_file(
            instance,
            path=f"{WORKSPACE_ROOT}/big.bin",
            byte_range=ByteRange(offset=1000, length=500),
            deadline_at=_deadline(),
        )
    ]

    body = b"".join(chunks)
    assert body == (bytes(range(256)) * 64)[1000:1500]
    assert len(body) == 500


async def test_a_range_past_the_end_is_empty_rather_than_an_error(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """envd answers 416, which is a fact about the range and not a failure of
    the read. The layer above turns it into the caller's 416."""
    instance = await provider.create(_spec(uuid4()))
    world.files[f"{WORKSPACE_ROOT}/small.txt"] = b"twelve chars"

    chunks = [
        chunk
        async for chunk in provider.open_file(
            instance,
            path=f"{WORKSPACE_ROOT}/small.txt",
            byte_range=ByteRange(offset=9999, length=10),
            deadline_at=_deadline(),
        )
    ]

    assert chunks == []


async def test_reading_a_missing_file_says_so(
    provider: E2BSandboxProvider,
) -> None:
    """A 404 from envd is a missing file, not a missing sandbox -- the same
    distinction `sdk_errors(path)` makes for the SDK calls."""
    instance = await provider.create(_spec(uuid4()))

    with pytest.raises(SandboxPathNotFound):
        async for _chunk in provider.open_file(
            instance,
            path=f"{WORKSPACE_ROOT}/nope.bin",
            byte_range=ByteRange(offset=0, length=None),
            deadline_at=_deadline(),
        ):
            pass


async def test_a_missing_file_is_definitively_missing(
    provider: E2BSandboxProvider,
) -> None:
    """Not a transient failure, or a caller would retry a file that will never
    appear."""
    instance = await provider.create(_spec(uuid4()))
    with pytest.raises(SandboxPathNotFound):
        await provider.stat_file(
            instance, path=f"{WORKSPACE_ROOT}/nope.txt", deadline_at=_deadline()
        )


async def test_deleting_a_missing_file_reports_that_nothing_was_removed(
    provider: E2BSandboxProvider,
) -> None:
    instance = await provider.create(_spec(uuid4()))
    assert (
        await provider.delete_file(
            instance,
            path=f"{WORKSPACE_ROOT}/nope.txt",
            recursive=False,
            deadline_at=_deadline(),
        )
        is False
    )


async def test_the_digest_is_a_precondition_on_what_is_already_there(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """`expected_sha256` means "replace the bytes I read", on every fabric.

    It used to hash the *outgoing* payload here and the *existing* file
    everywhere else, so the same argument asked opposite questions: on E2B "am
    I sending what I think I am", and on Docker and Desktop "is the file I am
    about to replace the one I read". Passing it therefore satisfied E2B and
    made a first install impossible on the other two, which is why the one
    caller that wants this stopped passing it at all.
    """
    import hashlib

    from sandbox_runtime.errors import SandboxPathConflict

    instance = await provider.create(_spec(uuid4()))
    path = f"{WORKSPACE_ROOT}/a.txt"

    async def payload():
        yield b"replacement"

    # Nothing is there, so there is nothing whose content can match.
    with pytest.raises(SandboxPathConflict):
        await provider.write_file(
            instance,
            path=path,
            data=payload(),
            expected_sha256="sha256:" + hashlib.sha256(b"original").hexdigest(),
            deadline_at=_deadline(),
        )
    assert path not in world.files

    await provider.write_file(
        instance,
        path=path,
        data=_stream(b"original"),
        expected_sha256=None,
        deadline_at=_deadline(),
    )

    # The wrong existing content is refused.
    with pytest.raises(SandboxPathConflict):
        await provider.write_file(
            instance,
            path=path,
            data=_stream(b"replacement"),
            expected_sha256="sha256:" + hashlib.sha256(b"something else").hexdigest(),
            deadline_at=_deadline(),
        )
    assert world.files[path] == b"original"

    # The right existing content goes through.
    await provider.write_file(
        instance,
        path=path,
        data=_stream(b"replacement"),
        expected_sha256="sha256:" + hashlib.sha256(b"original").hexdigest(),
        deadline_at=_deadline(),
    )
    assert world.files[path] == b"replacement"


async def _stream(payload: bytes):
    yield payload


# ---------------------------------------------------------------------------
# Error classification
# ---------------------------------------------------------------------------


async def test_a_missing_sandbox_is_definitively_gone(
    provider: E2BSandboxProvider, world: FakeE2B, monkeypatch
) -> None:
    """A caller must re-ensure rather than retry the same dead handle."""
    instance = await provider.create(_spec(uuid4()))
    world.sandboxes.clear()

    with pytest.raises(ProviderGone):
        await provider.stat_file(
            instance, path=f"{WORKSPACE_ROOT}/a.txt", deadline_at=_deadline()
        )


@pytest.mark.parametrize(
    "error,expected",
    [
        (RateLimitException("429 too many requests"), SandboxUnavailable),
        (AuthenticationException("401 unauthorized"), ProviderRejected),
        (NotFoundException("sandbox not found"), ProviderGone),
        (RuntimeError("connection reset by peer"), SandboxUnavailable),
    ],
)
async def test_sdk_failures_are_classified_not_swallowed(
    provider: E2BSandboxProvider, monkeypatch, error, expected
) -> None:
    """The provider says what happened; whether to wait is the service's call,
    because only it knows the caller's deadline."""

    class _Exploding(FakeSandboxSdk):
        @staticmethod
        def list(query=None, **_kwargs):
            raise error

    monkeypatch.setattr(type(provider), "_sdk", property(lambda self: _Exploding))

    with pytest.raises(expected):
        await provider.create(_spec(uuid4()))


async def test_rate_limiting_carries_a_retry_hint(
    provider: E2BSandboxProvider, monkeypatch
) -> None:
    class _Limited(FakeSandboxSdk):
        @staticmethod
        def list(query=None, **_kwargs):
            raise RateLimitException("429")

    monkeypatch.setattr(type(provider), "_sdk", property(lambda self: _Limited))

    with pytest.raises(SandboxUnavailable) as raised:
        await provider.create(_spec(uuid4()))
    assert raised.value.retry_after_ms and raised.value.retry_after_ms > 0


# ---------------------------------------------------------------------------
# Ports and reclamation
# ---------------------------------------------------------------------------


async def test_a_published_port_resolves_to_a_sandbox_host(
    provider: E2BSandboxProvider,
) -> None:
    instance = await provider.create(_spec(uuid4()))
    endpoint = await provider.reach_port(instance, port=4848, deadline_at=_deadline())
    assert endpoint.url.startswith("https://4848-")
    # An E2B host is a name on the internet. With no traffic token in front of
    # it, `public` is the only thing telling a caller so.
    assert endpoint.public is True


async def test_the_sweep_only_claims_sandboxes_carrying_our_metadata(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """The E2B account may be shared with something else entirely."""
    sandbox_id = uuid4()
    await provider.create(_spec(sandbox_id))
    world.sandboxes["someone-else"] = type(next(iter(world.sandboxes.values())))(
        sandbox_id="someone-else", metadata={"team": "other"}
    )

    objects = await provider.list_objects(deadline_at=_deadline())

    assert {obj.sandbox_id for obj in objects} == {sandbox_id}


async def test_a_pause_discards_memory(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """The SDK default is `keep_memory=True`, and this call used to pass nothing.

    So every workspace pause preserved resident memory while both architecture
    documents said the opposite -- "running processes and interpreter state do
    not [persist], and callers must not treat them as recoverable" -- and
    auto-resume was already disabled here, which E2B only requires *because* of
    filesystem-only snapshots. The design was built around a property the one
    call that decides it never asked for.

    That is what made a leaked browser invisible: a memory-preserving pause
    snapshots whatever is running and restores it into the next conversation,
    so a headed Chrome came back at 63 processes and 2123 MB without ever being
    started again. The disk is the only thing a workspace promises to keep.
    """
    instance = await provider.create(_spec(uuid4()))

    await provider.release(
        instance, kind=SandboxKind.WORKSPACE, deadline_at=_deadline()
    )

    assert world.paused == [instance.provider_id]
    assert world.pause_kept_memory == [False], (
        "a workspace pause is filesystem-only; see lifecycle-state-model.md"
    )


async def test_a_workspace_release_closes_the_browser_before_pausing(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """A filesystem-only pause is power loss, and the profile is written on close.

    `agent-browser` runs Chrome on a throwaway profile and copies it to the
    configured one only when it is closed cleanly, so somebody who signed in
    to a site and had their sandbox released a moment later came back signed
    out. Measured on a real E2B sandbox: sign in, pause immediately, resume,
    and the cookie is gone; close the browser first and it is there.

    Docker gets this from quiesce, which sheds the browser before stopping the
    container. The E2B path has no quiesce -- `sandbox_runtime.workspace` is
    not even shipped into the template -- so the close goes through the
    daemon's own command, which the image does have.
    """
    instance = await provider.create(_spec(uuid4()))

    await provider.release(
        instance, kind=SandboxKind.WORKSPACE, deadline_at=_deadline()
    )

    assert "agent-browser close --all" in world.commands
    assert world.paused == [instance.provider_id]


async def test_a_browser_that_will_not_close_does_not_block_the_release(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """A sandbox whose browser cannot be reached is the one most in need of
    being released. Same rule as Docker's quiesce, which is documented as
    never allowed to fail a release."""
    instance = await provider.create(_spec(uuid4()))
    world.agent_answers = False

    await provider.release(
        instance, kind=SandboxKind.WORKSPACE, deadline_at=_deadline()
    )

    assert world.paused == [instance.provider_id]


async def test_a_function_release_has_no_browser_to_close(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """A function sandbox contains the runner and the SDK and nothing else --
    there is no Chrome in that template, so the command would only be a failed
    round trip on every release."""
    instance = await provider.create(_spec(uuid4(), kind=SandboxKind.FUNCTION))

    await provider.release(instance, kind=SandboxKind.FUNCTION, deadline_at=_deadline())

    assert "agent-browser close --all" not in world.commands


async def test_a_function_sandbox_pause_keeps_memory(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """Functions must resume with their runtime; workspaces must not.

    This used to assert the opposite, on the reasoning that both kinds should
    pause the same way. Measured against the real service, filesystem-only is
    what produced the P0: a resumed function sandbox came back with zero runtime
    processes and answered 502, because nothing re-runs the image CMD on resume.
    A workspace has a user session worth dropping; a function has only the
    runtime a cold start would rebuild.
    """
    instance = await provider.create(_spec(uuid4(), kind=SandboxKind.FUNCTION))

    await provider.release(instance, kind=SandboxKind.FUNCTION, deadline_at=_deadline())

    assert world.pause_kept_memory == [True]


async def test_an_object_named_by_its_e2b_id_is_actually_destroyed(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """The sweep names objects the way E2B reports them, and must still kill them.

    `list_objects` names every object by its E2B sandbox id, because that is
    what E2B returns. `inspect` only understands container names -- it parses
    one back into a metadata query -- so `destroy(obj.name)` parsed to nothing,
    read that as "already gone", and returned having killed nothing. The orphan
    sweep therefore logged eighteen reclaims every five minutes for hours
    against the same eighteen ids while the account's count never moved: not
    because paused sandboxes resist being killed, but because the destroy was a
    no-op for exactly the objects the sweep discovers.
    """
    instance = await provider.create(_spec(uuid4()))
    objects = await provider.list_objects(deadline_at=_deadline())
    assert [obj.name for obj in objects] == [instance.provider_id], (
        "the sweep sees E2B ids, not container names"
    )

    await provider.destroy(objects[0].name, deadline_at=_deadline())

    assert world.killed == [instance.provider_id]


async def test_a_container_name_that_resolves_to_nothing_is_left_alone(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """Parsing to an identity with no sandbox behind it really is already gone."""
    await provider.destroy(
        naming.container_name(uuid4(), SandboxKind.WORKSPACE, 1),
        deadline_at=_deadline(),
    )

    assert world.killed == []


# ---------------------------------------------------------------------------
# The lease: what E2B does when a sandbox's timeout runs out
# ---------------------------------------------------------------------------


async def test_a_created_sandbox_pauses_on_timeout_rather_than_being_killed(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """The default is `kill`, and here killing the sandbox deletes the disk.

    This call passed no lifecycle at all, so every workspace was created already
    scheduled for deletion thirty minutes out. Nothing recorded it and nothing
    told the user; the only reason it was not a daily event is that the idle
    sweep usually paused the sandbox first, which stops the clock. A five-minute
    cron was all that stood between a long session and losing every file.
    """
    await provider.create(_spec(uuid4()))

    lifecycle = world.created[0]["lifecycle"]
    assert lifecycle is not None, "no lifecycle means E2B kills it on timeout"
    assert lifecycle["on_timeout"]["action"] == "pause"


async def test_the_timeout_pause_keeps_only_the_filesystem(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """A memory-preserving snapshot restores whatever was running.

    That is how a browser which had exhausted the sandbox became permanent: the
    pause captured the exhaustion and every later resume restored it, so the
    sandbox could never recover on its own. `release` already pauses this way and
    the timeout has to agree with it, or the fleet gets both behaviours depending
    on which one happened to fire.
    """
    await provider.create(_spec(uuid4()))

    assert world.created[0]["lifecycle"]["on_timeout"]["keep_memory"] is False


async def test_resuming_a_sandbox_re_arms_its_lease(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """Connecting is what extends the lease, and it must say by how much.

    The SDK's rule is that the timeout updates "only if the new timeout is longer
    than the existing one" -- so passing nothing is not "leave it alone", it is
    "five minutes", the SDK's default. A workspace resumed after days came back
    with a five-minute lease, and every process inside it died together when it
    elapsed. From outside that looks like three tool calls returning 502 at the
    same instant, minutes into a turn that was working.
    """
    from app.modules.workspace.testing.fake_e2b import FakeSandboxInfo

    sandbox_id = uuid4()
    spec = _spec(sandbox_id)
    world.sandboxes["paused"] = FakeSandboxInfo(
        sandbox_id="paused",
        state="paused",
        metadata={
            META_SANDBOX_ID: str(sandbox_id),
            META_PROFILE_DIGEST: spec.profile_digest,
            META_TEMPLATE: "lemma-workspace",
        },
    )
    instance = await provider.create(spec)

    await provider.wait_ready(
        instance, kind=SandboxKind.WORKSPACE, deadline_at=_deadline()
    )

    assert world.connect_timeouts, "wait_ready never connected"
    assert all(timeout is not None for timeout in world.connect_timeouts), (
        "a connect with no timeout hands the sandbox a five-minute lease"
    )


# ---------------------------------------------------------------------------
# Listings, which are paginated and which this module used to read once
# ---------------------------------------------------------------------------


async def test_the_sweep_sees_every_page_of_the_account(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """Orphan reclamation reads a listing that is filtered only by kind.

    So unlike adoption -- whose query names one sandbox id and comes back with
    one result -- this one matches the whole fleet, and reading `next_items()`
    once meant the sweep only ever considered the first page of it. Everything
    past that was invisible: never reclaimed, and billed for as long as it
    existed. The account this was found in held 249 sandboxes.
    """
    made = [uuid4() for _ in range(world.list_page_size * 2 + 1)]
    for sandbox_id in made:
        await provider.create(_spec(sandbox_id))

    objects = await provider.list_objects(deadline_at=_deadline())

    assert {obj.sandbox_id for obj in objects} == set(made)


async def test_the_sweep_lists_function_sandboxes_too(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """ "Every sandbox carrying this platform's metadata" has to mean every kind.

    The query was hardcoded to workspaces, so a function sandbox the control
    plane had forgotten was invisible to orphan reclamation and billed forever
    -- which is the single thing that sweep exists to stop.
    """
    workspace_id = uuid4()
    function_id = uuid4()
    await provider.create(_spec(workspace_id))
    await provider.create(
        _spec(
            function_id,
            kind=SandboxKind.FUNCTION,
            name=naming.container_name(function_id, SandboxKind.FUNCTION, 1),
        )
    )

    objects = await provider.list_objects(deadline_at=_deadline())

    assert {obj.sandbox_id for obj in objects} == {workspace_id, function_id}


async def test_a_sandbox_whose_runtime_died_is_not_ready(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """Readiness must ask the runtime, not the VM.

    This is the 2026-08-16 P0 in miniature. A function sandbox whose runtime
    process had died still reported `running`, so `wait_ready` passed, adoption
    accepted it, and every dispatch got 502 for 100 minutes. Measured against
    the real service: healthy answers 404 (route absent, port listening), dead
    answers 502.
    """
    instance = await provider.create(_spec(uuid4(), kind=SandboxKind.FUNCTION))
    world.runtime_status = 502

    with pytest.raises(ProviderFailed) as failure:
        await provider.wait_ready(
            instance, kind=SandboxKind.FUNCTION, deadline_at=_expiring_deadline()
        )

    assert "502" in str(failure.value)
    # The VM is still up -- that is the whole trap.
    assert world.sandboxes[instance.provider_id].state == "running"


async def test_a_serving_sandbox_is_ready(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """404 from the runtime port means serving, and must not read as failure."""
    instance = await provider.create(_spec(uuid4(), kind=SandboxKind.FUNCTION))

    await provider.wait_ready(
        instance, kind=SandboxKind.FUNCTION, deadline_at=_deadline()
    )


async def test_a_workspace_is_ready_when_its_agent_answers(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """Workspace readiness is a command through the agent, not a port probe.

    The workspace template starts no listener on the profile port, so E2B's
    edge answers 502 for it forever -- the port probe that catches a dead
    function runtime failed every healthy workspace's first ensure.
    """
    instance = await provider.create(_spec(uuid4()))

    await provider.wait_ready(
        instance, kind=SandboxKind.WORKSPACE, deadline_at=_deadline()
    )

    assert "true" in world.commands


async def test_a_workspace_whose_agent_died_is_not_ready(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    instance = await provider.create(_spec(uuid4()))
    world.agent_answers = False

    with pytest.raises(ProviderFailed):
        await provider.wait_ready(
            instance, kind=SandboxKind.WORKSPACE, deadline_at=_expiring_deadline()
        )


async def test_python_and_the_shell_are_given_the_same_directory(
    provider: E2BSandboxProvider, world: FakeE2B, monkeypatch
) -> None:
    """One conversation, one directory -- whichever tool the agent reaches for.

    `start_process` was told the conversation's cwd and `execute_python` was
    told nothing, so the interpreter started in whatever the image defaults to.
    The two tools reported different answers for `pwd`, and a file written by
    relative path in one was invisible to the other: the exact failure an agent
    reads as "my files disappeared".
    """
    from app.modules.workspace.testing.fake_output_buffer import InMemoryOutputBuffer
    from app.modules.workspace.services.local_sandbox_files import (
        LocalPythonSessionRef,
    )
    from sandbox_runtime.protocol import ExecutePythonRequest

    buffer = InMemoryOutputBuffer()
    monkeypatch.setattr(provider, "_output", buffer)
    monkeypatch.setattr(provider, "_remember_pid", buffer.remember_pid)
    monkeypatch.setattr(provider, "_recall_pid", buffer.recall_pid)

    cwd = f"{WORKSPACE_ROOT}/c/2026-08-21/0d8y15k6"
    instance = await provider.create(_spec(uuid4()))
    world.command_cwds.clear()

    await provider.start_process(
        instance,
        StartProcessRequest(
            operation_id=uuid4(),
            shell_command="pwd",
            argv=None,
            cwd=cwd,
            environment=(),
            tty=None,
            output_limit_bytes=1024,
            deadline_at=_deadline(),
            initial_input=None,
        ),
        deadline_at=_deadline(),
    )
    await provider.execute_python(
        instance,
        # The reference production actually hands this provider, not a
        # stand-in shaped to whatever the assertion needs.
        LocalPythonSessionRef(session_id=uuid4(), cwd=cwd),
        ExecutePythonRequest(
            operation_id=uuid4(),
            code="import os\nprint(os.getcwd())",
            environment=(),
            output_limit_bytes=64 * 1024,
            deadline_at=_deadline(),
        ),
    )

    # The interpreter is run by a shell command of its own, so every command
    # this provider started -- the shell's and the runner's alike -- must name
    # the one directory. Writing the file and the runner does not count: those
    # go to absolute paths under /tmp.
    assert world.command_cwds, "no command reached the sandbox"
    assert set(world.command_cwds) == {cwd}, world.command_cwds


async def test_execute_python_is_visible_to_the_idle_sweep(
    provider: E2BSandboxProvider, world: FakeE2B, monkeypatch
) -> None:
    """A long `execute_python` had no protection from being reclaimed.

    The idle sweep decides what to release from the provider's process index,
    and `execute_python` never wrote to it -- so a ten-minute analysis was
    invisible to the busy check while it ran. The comment on its own timeout
    argued the opposite, reasoning that the sweeper "will not release a sandbox
    with live processes": true of `exec_command`, never true of this call.
    """
    from sandbox_runtime.protocol import ExecutePythonRequest, ProcessState

    from app.modules.workspace.services.local_sandbox_files import (
        LocalPythonSessionRef,
    )
    from app.modules.workspace.testing.fake_output_buffer import InMemoryOutputBuffer

    buffer = InMemoryOutputBuffer()
    monkeypatch.setattr(provider, "_output", buffer)
    monkeypatch.setattr(provider, "_remember_pid", buffer.remember_pid)
    monkeypatch.setattr(provider, "_recall_pid", buffer.recall_pid)

    cwd = f"{WORKSPACE_ROOT}/c/2026-08-30/rkil98cd"
    instance = await provider.create(_spec(uuid4()))
    operation_id = uuid4()

    await provider.execute_python(
        instance,
        LocalPythonSessionRef(session_id=uuid4(), cwd=cwd),
        ExecutePythonRequest(
            operation_id=operation_id,
            code="print(1)",
            environment=(),
            output_limit_bytes=64 * 1024,
            deadline_at=_deadline(),
        ),
    )

    tracked = str(operation_id)
    assert tracked in buffer.pids, "execute_python never entered the process index"
    assert buffer.directories[tracked] == cwd
    assert buffer.deadlines[tracked] > 0
    # And it does not stay busy once it has returned.
    state, _exit_code = buffer.states[tracked]
    assert state in {ProcessState.SUCCEEDED, ProcessState.FAILED}


async def test_an_exception_in_the_agents_code_is_a_failed_result_not_an_outage(
    provider: E2BSandboxProvider, world: FakeE2B, monkeypatch
) -> None:
    """A `KeyError` in one line of agent code cost a minute, twice in one turn.

    E2B raises a non-zero exit as an exception, and `classify` sorted it by
    sniffing the message -- the traceback. One named the runner's UUID path,
    which contained "403", so it came back as "e2b rejected the credentials";
    the next matched nothing and became `SandboxUnavailable`, which the session
    retried, re-running the broken code, until the deadline. The exit is the
    answer: a FAILED result carrying the traceback, at once.
    """
    from sandbox_runtime.protocol import ExecutePythonRequest, PythonExecutionState

    from app.modules.workspace.services.local_sandbox_files import (
        LocalPythonSessionRef,
    )
    from app.modules.workspace.testing.fake_output_buffer import InMemoryOutputBuffer

    buffer = InMemoryOutputBuffer()
    monkeypatch.setattr(provider, "_output", buffer)
    monkeypatch.setattr(provider, "_remember_pid", buffer.remember_pid)
    monkeypatch.setattr(provider, "_recall_pid", buffer.recall_pid)

    instance = await provider.create(_spec(uuid4()))
    traceback = (
        "Traceback (most recent call last):\n"
        '  File "/tmp/lemma-python-792b51a8-7395-403e-9761-65282caf112b.py", '
        "line 46, in <module>\nKeyError: 't'\n"
    )
    world.python_raises = traceback

    result = await provider.execute_python(
        instance,
        LocalPythonSessionRef(session_id=uuid4(), cwd=f"{WORKSPACE_ROOT}/c"),
        ExecutePythonRequest(
            operation_id=uuid4(),
            code="print(rows[0]['t'])",
            environment=(),
            output_limit_bytes=64 * 1024,
            deadline_at=_deadline(),
        ),
    )

    assert result.state == PythonExecutionState.FAILED
    assert "KeyError: 't'" in (result.error_message or "")
    assert "credentials" not in (result.error_message or "")


@pytest.mark.parametrize(
    "stderr",
    [
        "KeyError: 'p'",
        "File \"/tmp/lemma-python-792b51a8-7395-403e-9761.py\"\nKeyError: 't'",
        "TimeoutError: the agent's own request timed out",
    ],
)
async def test_a_command_exit_is_classified_by_type_not_by_its_stderr(
    stderr: str,
) -> None:
    """Whatever the stderr says, a command that exited is not an outage."""
    from app.modules.workspace.providers.e2b_common import CommandExited, classify
    from app.modules.workspace.testing.fake_e2b import CommandExitException

    exc = CommandExitException(exit_code=1, stdout="", stderr=stderr)

    classified = classify(exc)

    assert isinstance(classified, CommandExited)
    assert isinstance(classified, ProviderRejected)
    assert not isinstance(classified, SandboxUnavailable)
    assert classified.result is exc


# ---------------------------------------------------------------------------
# A function sandbox whose disk has filled is replaced, not resumed
# ---------------------------------------------------------------------------

_DF_HEADER = "Filesystem 1024-blocks Used Available Capacity Mounted on\n"
_RUNS_PROBE = "find /tmp -maxdepth 1 -name 'lemma-run-*'"


def _soon():
    from datetime import datetime, timedelta, timezone

    return datetime.now(timezone.utc) + timedelta(seconds=30)


def _paused_function(world: FakeE2B, spec: ProviderCreateSpec, sandbox_id) -> None:
    from app.modules.workspace.testing.fake_e2b import FakeSandboxInfo

    world.sandboxes["fn-sandbox"] = FakeSandboxInfo(
        sandbox_id="fn-sandbox",
        state="paused",
        metadata={
            META_SANDBOX_ID: str(sandbox_id),
            META_PROFILE_DIGEST: spec.profile_digest,
            META_TEMPLATE: "lemma-function",
        },
    )


async def test_a_function_sandbox_with_a_full_disk_is_replaced(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """Paused with its memory and resumed, a function sandbox kept everything
    every run left in /tmp until imports failed. It owns no durable disk, so a
    full one costs a cold start rather than every run after it."""
    sandbox_id = uuid4()
    spec = _spec(sandbox_id, kind=SandboxKind.FUNCTION)
    _paused_function(world, spec, sandbox_id)
    world.command_stdout["df -P /tmp"] = _DF_HEADER + "/dev/root 1000 950 50 95% /\n"
    world.command_stdout[_RUNS_PROBE] = ""

    instance = await provider.create(spec)

    assert "df -P /tmp" in world.commands
    assert world.killed == ["fn-sandbox"]
    assert instance.storage_adopted is False


async def test_a_full_function_sandbox_with_a_run_in_progress_is_kept(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """Replacing it would kill the run; it is replaced once it is idle."""
    sandbox_id = uuid4()
    spec = _spec(sandbox_id, kind=SandboxKind.FUNCTION)
    _paused_function(world, spec, sandbox_id)
    world.command_stdout["df -P /tmp"] = _DF_HEADER + "/dev/root 1000 950 50 95% /\n"
    run = uuid4()
    world.command_stdout[_RUNS_PROBE] = (
        f"/tmp/lemma-run-{run}-k2j3h4\n"
        f"/tmp/lemma-run-log-{run}.stdout\n"
        f"/tmp/lemma-run-log-{run}.stderr\n"
    )

    instance = await provider.create(spec)

    assert world.killed == []
    assert instance.provider_id == "fn-sandbox"


async def test_a_resumed_or_reused_function_sandbox_is_checked_too(
    world: FakeE2B, monkeypatch
) -> None:
    """The check `create` makes, for sandboxes that never reach `create`;
    at most once an interval per sandbox."""
    due = [True, False]

    async def _due(_sandbox_id):
        return due.pop(0)

    provider = _provider(world, monkeypatch, disk_check_due=_due)
    sandbox_id = uuid4()
    spec = _spec(sandbox_id, kind=SandboxKind.FUNCTION)
    _paused_function(world, spec, sandbox_id)
    world.command_stdout["df -P /tmp"] = _DF_HEADER + "/dev/root 1000 950 50 95% /\n"
    world.command_stdout[_RUNS_PROBE] = ""
    existing = ProviderInstance(provider_id="fn-sandbox", name=spec.name)

    first = await provider.needs_replacement(
        existing, sandbox_id=sandbox_id, kind=SandboxKind.FUNCTION, deadline_at=_soon()
    )
    probes = world.commands.count("df -P /tmp")
    second = await provider.needs_replacement(
        existing, sandbox_id=sandbox_id, kind=SandboxKind.FUNCTION, deadline_at=_soon()
    )

    assert first is True
    assert second is False
    assert world.commands.count("df -P /tmp") == probes == 1
    # It only answers; provisioning replaces it.
    assert world.killed == []


async def test_a_workspace_is_never_checked_on_reuse(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    existing = ProviderInstance(provider_id="ws", name="ws")

    replace = await provider.needs_replacement(
        existing, sandbox_id=uuid4(), kind=SandboxKind.WORKSPACE, deadline_at=_soon()
    )

    assert replace is False
    assert world.commands == []


def test_runs_in_progress_are_counted_once_each() -> None:
    from app.modules.workspace.providers.e2b_disk import runs_in_progress

    a, b = uuid4(), uuid4()
    listing = (
        f"/tmp/lemma-run-{a}-x1\n/tmp/lemma-run-log-{a}.stdout\n"
        f"/tmp/lemma-run-log-{b}.stderr\nran: something else\n"
    )
    assert runs_in_progress(listing) == 2
    assert runs_in_progress("") == 0


async def test_a_function_sandbox_with_room_is_resumed(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    sandbox_id = uuid4()
    spec = _spec(sandbox_id, kind=SandboxKind.FUNCTION)
    _paused_function(world, spec, sandbox_id)
    world.command_stdout["df -P /tmp"] = _DF_HEADER + "/dev/root 1000 400 600 40% /\n"

    instance = await provider.create(spec)

    assert world.killed == []
    assert instance.provider_id == "fn-sandbox"


async def test_a_workspace_disk_is_never_probed_for_recycling(
    provider: E2BSandboxProvider, world: FakeE2B
) -> None:
    """A workspace *is* its disk: however full, it is never replaced here."""
    from app.modules.workspace.testing.fake_e2b import FakeSandboxInfo

    sandbox_id = uuid4()
    spec = _spec(sandbox_id)
    world.sandboxes["ws"] = FakeSandboxInfo(
        sandbox_id="ws",
        state="paused",
        metadata={
            META_SANDBOX_ID: str(sandbox_id),
            META_PROFILE_DIGEST: spec.profile_digest,
            META_TEMPLATE: "lemma-workspace",
        },
    )
    world.command_stdout["df -P /tmp"] = _DF_HEADER + "/dev/root 1000 999 1 99% /\n"

    await provider.create(spec)

    assert "df -P /tmp" not in world.commands
    assert world.killed == []


def test_df_output_is_read_as_used_over_used_plus_available() -> None:
    from app.modules.workspace.providers.e2b_disk import disk_used_fraction

    assert disk_used_fraction(_DF_HEADER + "/dev/root 100 90 10 90% /\n") == 0.9
    assert disk_used_fraction("garbage") is None
    assert disk_used_fraction(_DF_HEADER + "/dev/root 0 0 0 - /\n") is None
