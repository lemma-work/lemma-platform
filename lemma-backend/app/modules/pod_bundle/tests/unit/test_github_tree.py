"""One folder of a repository, fetched without downloading the repository.

A fake GitHub serves the commits, git trees and raw-file endpoints (and the
connector's three operations) from an in-memory repository, and records every
request, so the tests can say which bytes were never asked for.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import stat
from pathlib import Path
from zipfile import ZipFile

import httpx
import pytest

from app.modules.pod_bundle.config import pod_bundle_settings
from app.modules.pod_bundle.domain.errors import GithubImportError
from app.modules.pod_bundle.infrastructure.github_fetcher import GithubBundleFetcher
from app.modules.pod_bundle.infrastructure.github_folder import bundle_in_folder

pytestmark = pytest.mark.unit

_API = "https://api.example.test"
_RAW = "https://raw.example.test"
_COMMIT = "c0ffee" + "0" * 34
_CAP = 4_000


def _sha(kind: str, path: str) -> str:
    return hashlib.sha1(f"{kind}:{path}".encode()).hexdigest()


class FakeGithub:
    """A repository as GitHub's REST API, raw host and connector see it."""

    def __init__(
        self,
        files: dict[str, bytes],
        *,
        symlinks: frozenset[str] = frozenset(),
        truncate_recursive: bool = False,
        truncate_levels: bool = False,
    ):
        self.files = files
        self.symlinks = symlinks
        self.truncate_recursive = truncate_recursive
        self.truncate_levels = truncate_levels
        self.requests: list[str] = []
        self.status: dict[str, int] = {}
        self.trees: dict[str, str] = {_sha("tree", ""): ""}
        self.blobs: dict[str, str] = {}
        for path in files:
            self.blobs[_sha("blob", path)] = path
            parts = path.split("/")[:-1]
            for depth in range(1, len(parts) + 1):
                folder = "/".join(parts[:depth])
                self.trees[_sha("tree", folder)] = folder

    def _children(self, folder: str) -> list[dict]:
        prefix = f"{folder}/" if folder else ""
        seen: dict[str, dict] = {}
        for path, content in self.files.items():
            if not path.startswith(prefix):
                continue
            rest = path[len(prefix) :]
            name = rest.split("/", 1)[0]
            if "/" in rest:
                child = f"{prefix}{name}"
                seen[name] = {
                    "path": name,
                    "type": "tree",
                    "mode": "040000",
                    "sha": _sha("tree", child),
                }
            else:
                seen[name] = {
                    "path": name,
                    "type": "blob",
                    "mode": "120000" if path in self.symlinks else "100644",
                    "sha": _sha("blob", path),
                    "size": len(content),
                }
        return list(seen.values())

    def tree(self, sha: str, *, recursive: bool) -> dict:
        folder = self.trees[sha]
        if not recursive and self.truncate_levels:
            return {"sha": sha, "tree": self._children(folder)[:1], "truncated": True}
        if not recursive:
            return {"sha": sha, "tree": self._children(folder), "truncated": False}
        if self.truncate_recursive:
            return {"sha": sha, "tree": self._children(folder)[:1], "truncated": True}
        entries: list[dict] = []
        pending = [(folder, "")]
        while pending:
            current, relative = pending.pop()
            for entry in self._children(current):
                path = f"{relative}{entry['path']}"
                entries.append({**entry, "path": path})
                if entry["type"] == "tree":
                    child = f"{current}/{entry['path']}" if current else entry["path"]
                    pending.append((child, f"{path}/"))
        return {"sha": sha, "tree": entries, "truncated": False}

    def commit(self) -> dict:
        return {"sha": _COMMIT, "commit": {"tree": {"sha": _sha("tree", "")}}}

    # --- over HTTP ----------------------------------------------------------

    def handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        for fragment, status in self.status.items():
            if fragment in url:
                return httpx.Response(status, headers={"x-ratelimit-remaining": "0"})
        path = request.url.path
        if url.startswith(_RAW):
            prefix = f"/acme/plugins/{_COMMIT}/"
            name = path.removeprefix(prefix)
            if not path.startswith(prefix) or name not in self.files:
                return httpx.Response(404)
            return httpx.Response(200, content=self.files[name])
        if path.startswith("/repos/acme/plugins/commits/"):
            return httpx.Response(200, json=self.commit())
        if path.startswith("/repos/acme/plugins/git/trees/"):
            sha = path.rsplit("/", 1)[1]
            if sha not in self.trees:
                return httpx.Response(404)
            recursive = "recursive" in request.url.params
            return httpx.Response(200, json=self.tree(sha, recursive=recursive))
        return httpx.Response(404)

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle))

    # --- through the connector ------------------------------------------------

    async def run(self, operation: str, payload: dict) -> dict:
        self.requests.append(f"{operation}:{json.dumps(payload, sort_keys=True)}")
        if operation == "repos_get_commit":
            return {"result": self.commit()}
        if operation == "git_get_tree":
            tree = self.tree(payload["tree_sha"], recursive="recursive" in payload)
            return {"result": tree}
        if operation == "git_get_blob":
            content = self.files[self.blobs[payload["file_sha"]]]
            return {
                "result": {
                    "content": base64.b64encode(content).decode(),
                    "encoding": "base64",
                    "sha": payload["file_sha"],
                    "size": len(content),
                }
            }
        raise AssertionError(f"unexpected operation {operation}")


def _manifest(name: str) -> bytes:
    return json.dumps({"name": name, "format_version": 3}).encode()


def _templates(media_bytes: int = 50_000) -> dict[str, bytes]:
    """Templates in folders, beside media far bigger than the archive cap."""
    return {
        "README.md": b"# Templates",
        "mail/pod.json": _manifest("Mail"),
        "mail/tables/threads/threads.json": b'{"name": "threads"}',
        "mail/.lemma/moments/intro.txt": b"a short caption",
        "meetings/pod.json": _manifest("Meetings"),
        "meetings/.lemma/moments/demo.mp4": b"\x00" * media_bytes,
        "crm/.lemma/moments/demo.webm": b"\x01" * media_bytes,
    }


@pytest.fixture(autouse=True)
def _github(monkeypatch):
    # Literals, the same as _API, _RAW and _CAP: settings are data to arrange.
    settings = pod_bundle_settings
    monkeypatch.setattr(
        settings, "pod_bundle_github_api_base", "https://api.example.test"
    )
    monkeypatch.setattr(
        settings, "pod_bundle_github_raw_base", "https://raw.example.test"
    )
    monkeypatch.setattr(settings, "pod_bundle_github_token", None)
    monkeypatch.setattr(settings, "pod_bundle_max_archive_bytes", 4_000)
    assert (
        settings.pod_bundle_github_api_base,
        settings.pod_bundle_github_raw_base,
        settings.pod_bundle_max_archive_bytes,
    ) == (_API, _RAW, _CAP)


def _narrowed(archive: bytes, path: str) -> dict[str, bytes]:
    narrowed = bundle_in_folder(
        archive, path, repository="acme/plugins", max_uncompressed_bytes=10**7
    )
    with ZipFile(io.BytesIO(narrowed)) as opened:
        return {
            info.filename: opened.read(info)
            for info in opened.infolist()
            if not info.is_dir()
        }


async def test_a_folder_installs_from_a_repository_past_the_archive_cap():
    github = FakeGithub(_templates())
    assert sum(map(len, github.files.values())) > _CAP

    archive = await GithubBundleFetcher(client=github.client()).fetch_folder(
        owner="acme", repo="plugins", path="mail"
    )

    assert _narrowed(archive, "mail") == {
        "pod.json": _manifest("Mail"),
        "tables/threads/threads.json": b'{"name": "threads"}',
        ".lemma/moments/intro.txt": b"a short caption",
    }
    assert not any("zipball" in url for url in github.requests)
    downloaded = [url for url in github.requests if url.startswith(_RAW)]
    assert downloaded and all(f"/{_COMMIT}/mail/" in url for url in downloaded)


async def test_the_cap_is_the_folders_total_and_refused_before_downloading():
    github = FakeGithub(_templates(media_bytes=_CAP))

    with pytest.raises(GithubImportError) as refused:
        await GithubBundleFetcher(client=github.client()).fetch_folder(
            owner="acme", repo="plugins", path="meetings"
        )

    assert refused.value.code == "GITHUB_ARCHIVE_TOO_LARGE"
    assert refused.value.status_code == 413
    assert "'meetings'" in str(refused.value)
    assert not any(url.startswith(_RAW) for url in github.requests)


async def test_a_blob_bigger_than_its_tree_entry_said_is_still_capped():
    class Understating(FakeGithub):
        """A tree whose entries all claim one byte."""

        def tree(self, sha: str, *, recursive: bool) -> dict:
            body = super().tree(sha, recursive=recursive)
            for entry in body["tree"]:
                entry["size"] = 1
            return body

    github = Understating({**_templates(), "mail/big.bin": b"\x02" * (_CAP + 1)})

    with pytest.raises(GithubImportError) as refused:
        await GithubBundleFetcher(client=github.client()).fetch_folder(
            owner="acme", repo="plugins", path="mail"
        )

    assert refused.value.code == "GITHUB_ARCHIVE_TOO_LARGE"


async def test_a_truncated_listing_is_walked_one_subtree_at_a_time():
    github = FakeGithub(_templates(), truncate_recursive=True)

    archive = await GithubBundleFetcher(client=github.client()).fetch_folder(
        owner="acme", repo="plugins", path="mail"
    )

    assert set(_narrowed(archive, "mail")) == {
        "pod.json",
        "tables/threads/threads.json",
        ".lemma/moments/intro.txt",
    }


async def test_a_nested_folder_and_a_ref_are_followed():
    github = FakeGithub({"install/mail/pod.json": _manifest("Mail"), "x.md": b"x"})

    archive = await GithubBundleFetcher(client=github.client()).fetch_folder(
        owner="acme", repo="plugins", path="install/mail", ref="release/v2"
    )

    assert _narrowed(archive, "install/mail") == {"pod.json": _manifest("Mail")}
    assert f"{_API}/repos/acme/plugins/commits/release/v2?per_page=1" in github.requests


async def test_a_missing_folder_is_not_found():
    github = FakeGithub(_templates())

    with pytest.raises(GithubImportError) as missing:
        await GithubBundleFetcher(client=github.client()).fetch_folder(
            owner="acme", repo="plugins", path="calendar"
        )

    assert missing.value.code == "GITHUB_PATH_NOT_FOUND"
    assert missing.value.status_code == 404


async def test_a_folder_missing_from_a_truncated_listing_is_not_called_missing():
    github = FakeGithub(_templates(), truncate_levels=True)

    with pytest.raises(GithubImportError) as refused:
        await GithubBundleFetcher(client=github.client()).fetch_folder(
            owner="acme", repo="plugins", path="crm"
        )

    assert refused.value.code == "GITHUB_ARCHIVE_TOO_LARGE"


def _lfs_pointer(spec: str) -> bytes:
    return f"version {spec}\noid sha256:{'a' * 64}\nsize 52428800\n".encode()


@pytest.mark.parametrize(
    "spec",
    ["https://git-lfs.github.com/spec/v1", "https://hawser.github.com/spec/v1"],
)
@pytest.mark.parametrize("through_connector", [False, True])
async def test_an_lfs_pointer_is_refused_not_installed(spec, through_connector):
    github = FakeGithub(
        {"mail/pod.json": _manifest("Mail"), "mail/media/demo.mp4": _lfs_pointer(spec)}
    )
    fetcher = GithubBundleFetcher(
        client=github.client(),
        operation_runner=github.run if through_connector else None,
    )

    with pytest.raises(GithubImportError) as refused:
        await fetcher.fetch_folder(owner="acme", repo="plugins", path="mail")

    assert refused.value.code == "GITHUB_LFS_UNSUPPORTED"
    assert refused.value.details == {"path": "mail/media/demo.mp4"}
    assert fetcher.used_anonymous_access is not through_connector


async def test_a_file_named_like_the_folder_is_not_the_folder():
    github = FakeGithub({"mail": b"not a folder", "x/pod.json": _manifest("X")})

    with pytest.raises(GithubImportError) as missing:
        await GithubBundleFetcher(client=github.client()).fetch_folder(
            owner="acme", repo="plugins", path="mail"
        )

    assert missing.value.code == "GITHUB_PATH_NOT_FOUND"


@pytest.mark.parametrize(
    ("fragment", "status", "code"),
    [
        ("/git/trees/", 403, "GITHUB_RATE_LIMITED"),
        ("/commits/", 404, "GITHUB_REPOSITORY_NOT_FOUND"),
        (_RAW, 503, "GITHUB_IMPORT_TRANSIENT"),
        (_RAW, 429, "GITHUB_RATE_LIMITED"),
    ],
)
async def test_github_failures_map_as_the_zipball_fetch_maps_them(
    fragment, status, code
):
    github = FakeGithub(_templates())
    github.status[fragment] = status

    with pytest.raises(GithubImportError) as failed:
        await GithubBundleFetcher(client=github.client()).fetch_folder(
            owner="acme", repo="plugins", path="mail"
        )

    assert failed.value.code == code


async def test_a_symlink_keeps_its_mode_so_extraction_refuses_it():
    files = {"mail/pod.json": _manifest("Mail"), "mail/link": b"../../etc/passwd"}
    github = FakeGithub(files, symlinks=frozenset({"mail/link"}))

    archive = await GithubBundleFetcher(client=github.client()).fetch_folder(
        owner="acme", repo="plugins", path="mail"
    )

    narrowed = bundle_in_folder(
        archive, "mail", repository="acme/plugins", max_uncompressed_bytes=10**7
    )
    with ZipFile(io.BytesIO(narrowed)) as opened:
        assert stat.S_ISLNK(opened.getinfo("link").external_attr >> 16)


async def test_the_connector_fetches_the_folder_when_it_can():
    github = FakeGithub(_templates())

    fetcher = GithubBundleFetcher(client=github.client(), operation_runner=github.run)
    archive = await fetcher.fetch_folder(owner="acme", repo="plugins", path="mail")

    assert set(_narrowed(archive, "mail")) == {
        "pod.json",
        "tables/threads/threads.json",
        ".lemma/moments/intro.txt",
    }
    assert fetcher.used_anonymous_access is False
    blobs = [r for r in github.requests if r.startswith("git_get_blob:")]
    assert len(blobs) == 3
    assert not any(r.startswith("http") for r in github.requests)


async def test_a_connector_refusal_falls_back_to_anonymous_access():
    from app.modules.connectors.contracts.pod_connectors import (
        ConnectionRequiredError,
    )

    github = FakeGithub(_templates())

    async def refusing(operation: str, payload: dict) -> dict:
        raise ConnectionRequiredError(
            slug="github", connector_id="github", connect_url="https://x.test/c"
        )

    fetcher = GithubBundleFetcher(client=github.client(), operation_runner=refusing)
    archive = await fetcher.fetch_folder(owner="acme", repo="plugins", path="mail")

    assert "pod.json" in _narrowed(archive, "mail")
    assert fetcher.used_anonymous_access is True


def test_the_github_connector_offers_the_operations_a_folder_fetch_calls():
    config = Path(__file__).resolve().parents[5] / "scripts" / "lemma_apps_config.json"
    apps = json.loads(config.read_text(encoding="utf-8"))
    github = next(app for app in apps if app["name"] == "github")
    names = {op["name"] for op in github["static_operations"]}
    assert {"repos_get_commit", "git_get_tree", "git_get_blob"} <= names
