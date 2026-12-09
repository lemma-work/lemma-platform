from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
from uuid import uuid4
import zipfile

import pytest

from sandbox_runtime.function import runner


pytestmark = pytest.mark.asyncio


def _artifact(extra: dict[str, str] | None = None) -> bytes:
    payload = BytesIO()
    with zipfile.ZipFile(payload, mode="w") as archive:
        archive.writestr(
            "manifest.json",
            json.dumps(
                {
                    "format_version": 1,
                    "runtime_abi": "lemma-function-python-3.14-linux-x86_64-1",
                    "builder_digest": f"sha256:{'b' * 64}",
                    "source_path": "function.py",
                    "input_model": "Input",
                    "output_model": "Output",
                    "entrypoint": "execute",
                }
            ),
        )
        archive.writestr("function.py", "def execute(ctx, data): return data\n")
        for name, content in (extra or {}).items():
            archive.writestr(name, content)
    return payload.getvalue()


class _Gateway:
    def __init__(self, artifact: bytes) -> None:
        self._artifact = artifact
        self.downloads = 0

    async def artifact(self, _token, **_kwargs) -> bytes:
        self.downloads += 1
        await asyncio.sleep(0.05)
        return self._artifact


async def _resolve(gateway, artifact):
    return await runner._resolve_artifact_root(
        gateway,
        "delegated-function-token",
        function_id=uuid4(),
        revision_hash=f"sha256:{hashlib.sha256(artifact).hexdigest()}",
        deadline_at=datetime.now(timezone.utc) + timedelta(seconds=10),
    )


async def test_warm_revision_skips_artifact_download(tmp_path, monkeypatch) -> None:
    artifact = _artifact()
    gateway = _Gateway(artifact)
    monkeypatch.setattr(runner, "_CACHE_ROOT", tmp_path)

    first = await _resolve(gateway, artifact)
    second = await _resolve(gateway, artifact)

    assert first == second
    assert gateway.downloads == 1
    assert (first / "manifest.json").is_file()


async def test_concurrent_cold_revision_downloads_once(tmp_path, monkeypatch) -> None:
    artifact = _artifact()
    gateway = _Gateway(artifact)
    monkeypatch.setattr(runner, "_CACHE_ROOT", tmp_path)

    roots = await asyncio.gather(
        _resolve(gateway, artifact),
        _resolve(gateway, artifact),
        _resolve(gateway, artifact),
    )

    assert roots[0] == roots[1] == roots[2]
    assert gateway.downloads == 1


async def test_invalid_cache_entry_is_replaced(tmp_path, monkeypatch) -> None:
    artifact = _artifact()
    digest = hashlib.sha256(artifact).hexdigest()
    target = tmp_path / digest
    target.mkdir()
    (target / ".ready").write_text(digest, encoding="utf-8")
    gateway = _Gateway(artifact)
    monkeypatch.setattr(runner, "_CACHE_ROOT", tmp_path)

    root = await _resolve(gateway, artifact)

    assert gateway.downloads == 1
    assert (root / "manifest.json").is_file()


async def test_entry_missing_its_source_is_fetched_again(tmp_path, monkeypatch) -> None:
    """An age-based /tmp cleaner deletes a source no worker has re-read.

    `.ready` and `manifest.json` are read on every run, so they outlive the
    source a warm worker loaded once. An entry that still passed the check
    then failed every new worker with "source path is invalid", forever.
    """

    artifact = _artifact()
    gateway = _Gateway(artifact)
    monkeypatch.setattr(runner, "_CACHE_ROOT", tmp_path)
    root = await _resolve(gateway, artifact)

    (root / "function.py").unlink()
    repaired = await _resolve(gateway, artifact)

    assert gateway.downloads == 2
    assert (repaired / "function.py").is_file()


async def test_entry_missing_a_dependency_file_is_fetched_again(
    tmp_path, monkeypatch
) -> None:
    artifact = _artifact(extra={"deps/package/module.py": "VALUE = 1\n"})
    gateway = _Gateway(artifact)
    monkeypatch.setattr(runner, "_CACHE_ROOT", tmp_path)
    root = await _resolve(gateway, artifact)

    (root / "deps" / "package" / "module.py").unlink()
    repaired = await _resolve(gateway, artifact)

    assert gateway.downloads == 2
    assert (repaired / "deps" / "package" / "module.py").is_file()


async def test_cache_root_is_outside_tmp_by_default(monkeypatch) -> None:
    """systemd-tmpfiles ages /tmp out after ten days in the E2B template."""

    monkeypatch.delenv("LEMMA_FUNCTION_CACHE_ROOT", raising=False)
    monkeypatch.setenv("HOME", "/home/user")

    assert runner._default_cache_root() == Path(
        "/home/user/.cache/lemma-function-cache"
    )
