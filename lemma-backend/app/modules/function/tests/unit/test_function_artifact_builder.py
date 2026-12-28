from __future__ import annotations

from io import BytesIO
import json
from uuid import uuid4
import zipfile

import pytest

from app.modules.function.application import function_artifact_builder as builder_module
from app.modules.workspace.config import workspace_settings
from app.modules.function.application.function_artifact_builder import (
    FunctionArtifactBuilder,
    parse_runtime_header,
)
from app.modules.function.domain.errors import FunctionValidationError


class MemoryStorage:
    def __init__(self) -> None:
        self.values: dict[str, bytes] = {}

    async def write_file(self, path: str, content: bytes | str):
        self.values[path] = content.encode() if isinstance(content, str) else content


def source(name: str = "increment") -> str:
    return f"""#input_type_name: Input
#output_type_name: Output
#function_name: {name}

from pydantic import BaseModel

class Input(BaseModel):
    value: int

class Output(BaseModel):
    value: int

async def {name}(ctx, data: Input) -> Output:
    return Output(value=data.value + 1)
"""


@pytest.mark.asyncio
async def test_builder_writes_deterministic_typed_artifact_before_ready() -> None:
    storage = MemoryStorage()
    builder = FunctionArtifactBuilder(lambda _function_id: storage)
    function_id = uuid4()

    first = await builder.build(
        function_id=function_id,
        code=source(),
        python_packages=(),
    )
    second = await builder.build(
        function_id=function_id,
        code=source(),
        python_packages=(),
    )

    assert first.revision_hash == second.revision_hash
    assert first.artifact_path != second.artifact_path
    assert storage.values[first.artifact_path] == storage.values[second.artifact_path]
    artifact = storage.values[first.artifact_path]
    with zipfile.ZipFile(BytesIO(artifact)) as archive:
        assert set(archive.namelist()) == {"function.py", "manifest.json"}
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["entrypoint"] == "increment"
        assert manifest["runtime_abi"] == "lemma-function-python-3.14-linux-x86_64-1"
        assert manifest["dependency_lock"] == []
        assert archive.read("function.py").decode() == source()


def test_runtime_header_requires_typed_entrypoint_contract() -> None:
    with pytest.raises(FunctionValidationError, match="output_type_name"):
        parse_runtime_header("#input_type_name: Input\n#function_name: run\n")


@pytest.mark.asyncio
async def test_builder_reports_a_friendly_error_when_uv_is_not_installed(
    monkeypatch,
) -> None:
    """``_run_builder`` only runs when a function declares ``#python_packages``,
    so it needs a package to compile a lockfile for -- the no-packages path
    never calls the subprocess at all."""

    def _missing_executable(*_args, **_kwargs):
        raise FileNotFoundError("uv")

    monkeypatch.setattr(
        builder_module.asyncio, "create_subprocess_exec", _missing_executable
    )
    storage = MemoryStorage()
    builder = FunctionArtifactBuilder(lambda _function_id: storage)

    with pytest.raises(FunctionValidationError, match="not installed"):
        await builder.build(
            function_id=uuid4(),
            code=source(),
            python_packages=("requests",),
        )


@pytest.mark.asyncio
async def test_builder_reports_truncated_stderr_on_a_nonzero_exit(
    monkeypatch,
) -> None:
    class _FailingProcess:
        returncode = 1

        async def communicate(self):
            # Far longer than the 2000-character tail the builder keeps, so
            # only the truncated tail should show up in the raised message.
            return b"", b"o" * 2100 + b"final failure reason"

    async def _fake_create_subprocess_exec(*_args, **_kwargs):
        return _FailingProcess()

    monkeypatch.setattr(
        builder_module.asyncio,
        "create_subprocess_exec",
        _fake_create_subprocess_exec,
    )
    storage = MemoryStorage()
    builder = FunctionArtifactBuilder(lambda _function_id: storage)

    with pytest.raises(
        FunctionValidationError, match="could not be resolved"
    ) as excinfo:
        await builder.build(
            function_id=uuid4(),
            code=source(),
            python_packages=("requests",),
        )

    message = str(excinfo.value)
    assert "final failure reason" in message
    assert "o" * 2100 not in message


def test_archive_streams_members_with_writestr_identical_output(tmp_path) -> None:
    """Members are streamed from disk, but the zip must equal the writestr form.

    The revision hash is the archive's sha256, so any header drift (flags,
    zip64 extra, timestamps) would silently change every revision's identity.
    """
    import hashlib

    from app.modules.function.domain.entities import FunctionArtifactManifest

    deps = tmp_path / "site-packages" / "pkg"
    deps.mkdir(parents=True)
    (deps / "big.bin").write_bytes(bytes(range(256)) * 12_000)
    (deps / "empty").write_bytes(b"")
    (deps / "__pycache__").mkdir()
    (deps / "__pycache__" / "x.pyc").write_bytes(b"skip")
    manifest = FunctionArtifactManifest(
        runtime_abi=builder_module.LINUX_RUNTIME_ABI,
        builder_digest="digest",
        dependency_lock=(),
        input_model="Input",
        output_model="Output",
        entrypoint="increment",
        config_model=None,
        dependency_path="site-packages",
    )

    archive, digest = FunctionArtifactBuilder._archive(tmp_path, source(), manifest)

    expected_buffer = BytesIO()
    with zipfile.ZipFile(
        expected_buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as expected:
        for relative in sorted(
            [
                "function.py",
                "manifest.json",
                "site-packages/pkg/big.bin",
                "site-packages/pkg/empty",
            ]
        ):
            info = zipfile.ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            expected.writestr(info, (tmp_path / relative).read_bytes())
    assert archive == expected_buffer.getvalue()
    assert digest == hashlib.sha256(archive).hexdigest()


def test_the_build_target_follows_where_functions_run(monkeypatch) -> None:
    """Dependencies are built for the platform the runtime is on, and the
    manifest's ABI says which, so the same source on the Mac and in the Linux
    sandbox are two revisions."""
    monkeypatch.setattr(workspace_settings, "function_runtime_target", "host")
    host = builder_module.build_target()
    monkeypatch.setattr(workspace_settings, "function_runtime_target", "sandbox")
    sandbox = builder_module.build_target()

    assert host.python_platform == "aarch64-apple-darwin"
    assert host.runtime_abi == builder_module.MACOS_ARM64_RUNTIME_ABI
    assert sandbox.python_platform == builder_module.FUNCTION_PYTHON_PLATFORM
    assert sandbox.runtime_abi == builder_module.LINUX_RUNTIME_ABI


@pytest.mark.asyncio
@pytest.mark.parametrize("on_host", [True, False])
async def test_a_dependency_with_no_macos_build_is_named_as_such(
    monkeypatch, on_host: bool
) -> None:
    """uv's "no wheels with a matching platform tag" means, on the Mac, a
    package that publishes nothing for macOS arm64 -- said plainly, with the
    way out. In the Linux sandbox the same failure keeps its old message."""

    class _FailingProcess:
        returncode = 1

        async def communicate(self):
            return b"", (
                b"Because numpy-legacy==0.1 has no wheels with a matching "
                b"platform tag and building from source is disabled, ..."
            )

    async def _fake_create_subprocess_exec(*_args, **_kwargs):
        return _FailingProcess()

    monkeypatch.setattr(
        builder_module.asyncio, "create_subprocess_exec", _fake_create_subprocess_exec
    )
    monkeypatch.setattr(
        workspace_settings, "function_runtime_target", "host" if on_host else "sandbox"
    )
    builder = FunctionArtifactBuilder(lambda _function_id: MemoryStorage())

    with pytest.raises(FunctionValidationError) as excinfo:
        await builder.build(
            function_id=uuid4(),
            code=source(),
            python_packages=("numpy-legacy",),
        )

    message = str(excinfo.value)
    assert ("no build for macOS on Apple Silicon" in message) is on_host
    assert ("could not be resolved" in message) is not on_host
    assert "numpy-legacy" in message


@pytest.mark.asyncio
async def test_a_host_build_asks_uv_for_apple_silicon_wheels(monkeypatch) -> None:
    seen: list[tuple[str, ...]] = []

    class _FailingProcess:
        returncode = 1

        async def communicate(self):
            return b"", b"stop here"

    async def _record(*args, **_kwargs):
        seen.append(tuple(str(arg) for arg in args))
        return _FailingProcess()

    monkeypatch.setattr(builder_module.asyncio, "create_subprocess_exec", _record)
    monkeypatch.setattr(workspace_settings, "function_runtime_target", "host")
    builder = FunctionArtifactBuilder(lambda _function_id: MemoryStorage())

    with pytest.raises(FunctionValidationError):
        await builder.build(
            function_id=uuid4(), code=source(), python_packages=("orjson",)
        )

    (compile_call,) = seen
    platform = compile_call[compile_call.index("--python-platform") + 1]
    assert platform == "aarch64-apple-darwin"
