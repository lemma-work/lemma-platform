from __future__ import annotations

import asyncio
from dataclasses import dataclass
import hashlib
import keyword
import os
from pathlib import Path
import shutil
import tempfile
from uuid import UUID, uuid7
import zipfile

from sandbox_runtime.function.runtime_models import (
    LINUX_RUNTIME_ABI,
    MACOS_ARM64_RUNTIME_ABI,
)

from app.modules.function.config import function_settings
from app.modules.function.domain.entities import (
    FunctionArtifact,
    FunctionArtifactManifest,
)
from app.modules.function.domain.errors import FunctionValidationError
from app.modules.function.domain.ports import FunctionStorageFactoryPort
from app.modules.workspace.contracts.function_runtime import functions_run_on_host
from app.core.concurrency.offload import run_blocking


FUNCTION_PYTHON_VERSION = "3.14"
FUNCTION_PYTHON_PLATFORM = "x86_64-manylinux_2_28"
#: Apple Silicon, at uv's default floor of the oldest macOS still supported.
HOST_FUNCTION_PYTHON_PLATFORM = "aarch64-apple-darwin"
_COPY_CHUNK_BYTES = 1024 * 1024
#: How uv says a package publishes nothing installable for the target, with
#: builds from source turned off (`--no-build`).
_NO_PLATFORM_BUILD = (
    "no wheels with a matching platform tag",
    "has no usable wheels",
    "building from source is disabled",
)


@dataclass(frozen=True, slots=True)
class BuildTarget:
    """What an artifact's dependencies are built for, and the runtime it is for.

    Both are hashed into the revision (the ABI through the manifest), so the
    same source built for the Mac and for the Linux sandbox are two revisions.
    """

    python_platform: str
    runtime_abi: str


def build_target() -> BuildTarget:
    """The platform of wherever functions run now (``function_runtime_target``)."""
    if functions_run_on_host():
        return BuildTarget(
            python_platform=HOST_FUNCTION_PYTHON_PLATFORM,
            runtime_abi=MACOS_ARM64_RUNTIME_ABI,
        )
    return BuildTarget(
        python_platform=(
            function_settings.function_builder_python_platform
            or FUNCTION_PYTHON_PLATFORM
        ),
        runtime_abi=LINUX_RUNTIME_ABI,
    )


@dataclass(frozen=True, slots=True)
class FunctionRuntimeHeader:
    input_model: str
    output_model: str
    entrypoint: str
    config_model: str | None


def parse_runtime_header(code: str) -> FunctionRuntimeHeader:
    headers: dict[str, str] = {}
    for line in code.splitlines()[:8]:
        stripped = line.strip()
        if not stripped:
            continue
        if not stripped.startswith("#") or ":" not in stripped:
            break
        name, value = stripped[1:].split(":", 1)
        headers[name.strip()] = value.strip()
    required = {
        "input_type_name": headers.get("input_type_name"),
        "output_type_name": headers.get("output_type_name"),
        "function_name": headers.get("function_name"),
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise FunctionValidationError(
            f"Missing function code header(s): {', '.join(missing)}"
        )
    identifiers = {
        "input_type_name": required["input_type_name"],
        "output_type_name": required["output_type_name"],
        "function_name": required["function_name"],
        "config_type_name": headers.get("config_type_name"),
    }
    invalid = [
        name
        for name, value in identifiers.items()
        if value and (not value.isidentifier() or keyword.iskeyword(value))
    ]
    if invalid:
        raise FunctionValidationError(
            "Function code headers must contain plain Python identifiers; "
            f"invalid header(s): {', '.join(invalid)}"
        )
    return FunctionRuntimeHeader(
        input_model=required["input_type_name"] or "",
        output_model=required["output_type_name"] or "",
        entrypoint=required["function_name"] or "",
        config_model=headers.get("config_type_name") or None,
    )


class FunctionArtifactBuilder:
    """Build immutable artifacts, for wherever functions run, before a revision
    becomes READY."""

    def __init__(self, storage_factory: FunctionStorageFactoryPort) -> None:
        self._storage_factory = storage_factory
        self._uv = function_settings.function_builder_executable
        self._builder_digest = function_settings.function_builder_digest

    async def build(
        self,
        *,
        function_id: UUID,
        code: str,
        python_packages: tuple[str, ...],
    ) -> FunctionArtifact:
        header = parse_runtime_header(code)
        target = build_target()
        build_root = Path(await run_blocking(tempfile.mkdtemp, prefix="lemma-fn-"))
        try:
            dependency_lock = await self._build_dependencies(
                build_root, python_packages, target=target
            )
            manifest = FunctionArtifactManifest(
                runtime_abi=target.runtime_abi,
                builder_digest=self._builder_digest,
                dependency_lock=dependency_lock,
                input_model=header.input_model,
                output_model=header.output_model,
                entrypoint=header.entrypoint,
                config_model=header.config_model,
                dependency_path=("site-packages" if python_packages else None),
            )
            # The archive is built and hashed off the loop in one pass: files
            # stream into an on-disk zip that is read back once, so the bundle is only ever held once, as the bytes the
            # storage port needs.
            archive, digest = await run_blocking(
                self._archive,
                build_root,
                code,
                manifest,
            )
            revision_hash = f"sha256:{digest}"
            artifact = FunctionArtifact(revision_hash=revision_hash, generation=uuid7())
            await self._storage_factory(function_id).write_file(
                artifact.artifact_path, archive
            )
            return artifact
        finally:
            await run_blocking(shutil.rmtree, build_root, True)

    async def _build_dependencies(
        self, root: Path, packages: tuple[str, ...], *, target: BuildTarget
    ) -> tuple[str, ...]:
        if not packages:
            return ()
        requirements = root / "requirements.in"
        lock = root / "requirements.lock"
        await run_blocking(
            requirements.write_text,
            "\n".join(packages) + "\n",
            "utf-8",
        )
        await self._run_builder(
            target,
            "pip",
            "compile",
            str(requirements),
            "--output-file",
            str(lock),
            "--python-version",
            FUNCTION_PYTHON_VERSION,
            "--python-platform",
            target.python_platform,
            "--no-build",
            "--no-emit-index-url",
            "--no-header",
        )
        site_packages = root / "site-packages"
        await self._run_builder(
            target,
            "pip",
            "install",
            "--target",
            str(site_packages),
            "--requirements",
            str(lock),
            "--python-version",
            FUNCTION_PYTHON_VERSION,
            "--python-platform",
            target.python_platform,
            "--no-build",
            "--no-cache",
        )
        return tuple(
            line.strip()
            for line in (await run_blocking(lock.read_text, "utf-8")).splitlines()
            if line.strip() and not line.startswith("#")
        )

    async def _run_builder(self, target: BuildTarget, *arguments: str) -> None:
        try:
            process = await asyncio.create_subprocess_exec(
                self._uv,
                *arguments,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env={**os.environ, "UV_NO_PROGRESS": "1"},
            )
        except FileNotFoundError as exc:
            raise FunctionValidationError(
                "Function dependency builder is not installed"
            ) from exc
        stdout, stderr = await process.communicate()
        if process.returncode != 0:
            detail = (stderr or stdout).decode(errors="replace")[-2000:]
            if target.python_platform == HOST_FUNCTION_PYTHON_PLATFORM and any(
                marker in detail for marker in _NO_PLATFORM_BUILD
            ):
                raise FunctionValidationError(
                    "A dependency has no build for macOS on Apple Silicon. "
                    "Functions on this Mac can use only packages that publish "
                    "one (a macOS arm64 or pure-Python wheel); turn on the "
                    "Linux sandbox to run this function there instead. "
                    f"{detail}"
                )
            raise FunctionValidationError(
                f"Function dependencies could not be resolved: {detail}"
            )

    @staticmethod
    def _archive(
        root: Path,
        code: str,
        manifest: FunctionArtifactManifest,
    ) -> tuple[bytes, str]:
        """Zip ``root`` deterministically; return the archive and its sha256.

        Members are streamed from disk into a temp-file zip (never read whole),
        and the result is read back exactly once.
        """
        source = root / "function.py"
        manifest_path = root / "manifest.json"
        source.write_text(code, encoding="utf-8")
        manifest_path.write_text(manifest.model_dump_json(), encoding="utf-8")
        descriptor, output_name = tempfile.mkstemp(
            prefix="lemma-fn-artifact-", suffix=".zip"
        )
        os.close(descriptor)
        output = Path(output_name)
        try:
            with zipfile.ZipFile(
                output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
            ) as archive:
                paths = [source, manifest_path]
                dependencies = root / "site-packages"
                if dependencies.exists():
                    paths.extend(
                        path
                        for path in dependencies.rglob("*")
                        if path.is_file() and "__pycache__" not in path.parts
                    )
                for path in sorted(paths, key=lambda item: str(item.relative_to(root))):
                    relative = str(path.relative_to(root))
                    info = zipfile.ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.external_attr = 0o644 << 16
                    # Same header writestr() would produce: it sets file_size
                    # up front, which also decides the zip64 extra.
                    info.file_size = path.stat().st_size
                    with (
                        path.open("rb") as member_in,
                        archive.open(info, "w") as member_out,
                    ):
                        shutil.copyfileobj(member_in, member_out, _COPY_CHUNK_BYTES)
            # One read into one bytes object -- the storage port takes bytes.
            content = output.read_bytes()
            return content, hashlib.sha256(content).hexdigest()
        finally:
            output.unlink(missing_ok=True)
