"""One folder of a GitHub repository, fetched without the rest of it.

A repository that holds several bundles can be far bigger than any one of
them: `lemma-work/awesome-lemma` keeps demo videos beside every template, so
its whole zipball is past the archive ceiling while one template's folder is a
tenth of it. An import that names a folder therefore never downloads the
repository. It resolves the ref to a commit, walks the git trees down to the
folder, lists the folder (recursively, or one subtree at a time when GitHub
truncates the listing), and downloads only that folder's blobs. The archive
ceiling is the folder's total.

What comes back is shaped like GitHub's own zipball -- one ``owner-repo-sha/``
wrapper, the folder at its own path below it, git's modes on every member -- so
`github_folder.bundle_in_folder` narrows it exactly as it narrows a zipball,
and the checks on the way in (`pod.json` present, ``..`` names, symlinks, the
uncompressed ceiling) are the same ones. A file stored with Git LFS is refused
(`GITHUB_LFS_UNSUPPORTED`): the raw host and git blobs both hand out its
pointer, never the object, and the pointer's text is not the file.

How each call reaches GitHub is a `TreeSource`: anonymously over HTTP, or
through the pod's `github` connector (`github_fetcher`).
"""

from __future__ import annotations

import asyncio
import io
import stat
from dataclasses import dataclass
from typing import Protocol
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from app.core.concurrency.offload import run_blocking
from app.modules.pod_bundle.domain.errors import GithubImportError

#: Blob downloads in flight at once; a template folder is a few hundred files.
_CONCURRENCY = 8
#: git's tree-entry modes, as the zipball records them on its members.
_SYMLINK_MODE = "120000"
_EXECUTABLE_MODE = "100755"
_ZIP_DATE = (1980, 1, 1, 0, 0, 0)
#: How a Git LFS pointer begins, the legacy ``hawser`` spelling included; the
#: spec keeps a pointer under 1024 bytes.
_LFS_POINTER = (
    b"version https://git-lfs.github.com/spec/v1\n",
    b"version https://hawser.github.com/spec/v1\n",
)
_LFS_POINTER_MAX = 1024

#: One object of a GitHub JSON response, read field by field.
type JsonObject = dict[str, object]


@dataclass(frozen=True)
class TreeListing:
    entries: list[JsonObject]
    truncated: bool


class TreeSource(Protocol):
    async def commit(self, ref: str | None) -> tuple[str, str]:
        """``(commit sha, root tree sha)`` of ``ref``, the default branch if none."""
        ...

    async def tree(self, sha: str, *, recursive: bool) -> TreeListing: ...

    async def blob(self, *, commit: str, path: str, sha: str, limit: int) -> bytes:
        """The blob's bytes, refused (413) once past ``limit``."""
        ...


@dataclass(frozen=True)
class _File:
    path: str
    mode: str
    sha: str
    size: int


async def fetch_folder_archive(
    source: TreeSource,
    *,
    owner: str,
    repo: str,
    ref: str | None,
    path: str,
    max_bytes: int,
) -> bytes:
    """A zipball holding only ``path`` of the repository at ``ref``."""
    repository = f"{owner}/{repo}"
    commit, root = await source.commit(ref)
    folder = await _descend(source, root, path, repository=repository)
    files, directories = await _list_folder(source, folder, label=f"'{path}'")

    declared = sum(file.size for file in files)
    if declared > max_bytes:
        raise _too_large(path, repository)

    contents = await _download(
        source,
        files,
        commit=commit,
        folder=path,
        max_bytes=max_bytes,
        repository=repository,
    )
    wrapper = f"{owner}-{repo}-{commit[:7]}/{path}/"
    return await run_blocking(
        _zipball, wrapper, files, directories, contents, limiter="cpu_bound"
    )


async def _descend(source: TreeSource, root: str, path: str, *, repository: str) -> str:
    """The tree sha of ``path``, one listing per segment."""
    sha = root
    for segment in path.split("/"):
        listing = await source.tree(sha, recursive=False)
        found = next(
            (
                entry
                for entry in listing.entries
                if entry.get("path") == segment and entry.get("type") == "tree"
            ),
            None,
        )
        if found is None and listing.truncated:
            # A truncated level does not say the folder is missing.
            raise _too_many_files(f"'{path}'")
        if found is None:
            raise GithubImportError(
                f"There is no folder '{path}' in {repository}.",
                code="GITHUB_PATH_NOT_FOUND",
                status_code=404,
                details={"path": path},
            )
        sha = str(found["sha"])
    return sha


async def _list_folder(
    source: TreeSource, sha: str, *, label: str
) -> tuple[list[_File], list[str]]:
    """Every blob and directory below the folder, paths relative to it.

    One recursive listing when GitHub returns it whole; when it is truncated,
    the folder is walked one subtree at a time, each listing complete.
    """
    listing = await source.tree(sha, recursive=True)
    if not listing.truncated:
        return _split(listing.entries, prefix="")
    files: list[_File] = []
    directories: list[str] = []
    pending = [(sha, "")]
    while pending:
        tree_sha, prefix = pending.pop()
        level = await source.tree(tree_sha, recursive=False)
        if level.truncated:
            raise _too_many_files(label)
        level_files, level_dirs = _split(level.entries, prefix=prefix)
        files.extend(level_files)
        directories.extend(level_dirs)
        pending.extend(
            (str(entry["sha"]), f"{prefix}{entry['path']}/")
            for entry in level.entries
            if entry.get("type") == "tree"
        )
    return files, directories


def _split(entries: list[JsonObject], *, prefix: str) -> tuple[list[_File], list[str]]:
    files: list[_File] = []
    directories: list[str] = []
    for entry in entries:
        name = f"{prefix}{entry.get('path', '')}"
        kind = entry.get("type")
        if kind == "blob":
            files.append(
                _File(
                    path=name,
                    mode=str(entry.get("mode", "100644")),
                    sha=str(entry["sha"]),
                    size=size if isinstance(size := entry.get("size"), int) else 0,
                )
            )
        elif kind in {"tree", "commit"}:
            # A submodule (``commit``) is an empty folder in a zipball too.
            directories.append(name)
    return files, directories


async def _download(
    source: TreeSource,
    files: list[_File],
    *,
    commit: str,
    folder: str,
    max_bytes: int,
    repository: str,
) -> dict[str, bytes]:
    gate = asyncio.Semaphore(_CONCURRENCY)
    contents: dict[str, bytes] = {}
    received = 0

    async def one(file: _File) -> None:
        nonlocal received
        async with gate:
            try:
                data = await source.blob(
                    commit=commit,
                    path=f"{folder}/{file.path}",
                    sha=file.sha,
                    limit=max_bytes - received,
                )
            except GithubImportError as exc:
                if exc.code == "GITHUB_ARCHIVE_TOO_LARGE":
                    raise _too_large(folder, repository) from exc
                raise
        received += len(data)
        if received > max_bytes:
            raise _too_large(folder, repository)
        if len(data) < _LFS_POINTER_MAX and data.startswith(_LFS_POINTER):
            raise _lfs_pointer(f"{folder}/{file.path}", repository)
        contents[file.path] = data

    try:
        async with asyncio.TaskGroup() as group:
            for file in files:
                group.create_task(one(file))
    except ExceptionGroup as failed:
        # The first failure is the import's answer (a rate limit, a refusal
        # that sends it to anonymous access); the rest were cancelled with it.
        first: BaseException = failed
        while isinstance(first, BaseExceptionGroup):
            first = first.exceptions[0]
        raise first from failed
    return contents


def _zipball(
    wrapper: str,
    files: list[_File],
    directories: list[str],
    contents: dict[str, bytes],
) -> bytes:
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_STORED) as archive:
        for directory in ["", *sorted(directories)]:
            info = ZipInfo(
                f"{wrapper}{directory}/" if directory else wrapper, _ZIP_DATE
            )
            info.external_attr = ((stat.S_IFDIR | 0o755) << 16) | 0x10
            archive.writestr(info, b"")
        for file in sorted(files, key=lambda file: file.path):
            info = ZipInfo(f"{wrapper}{file.path}", _ZIP_DATE)
            info.external_attr = _unix_mode(file.mode) << 16
            archive.writestr(info, contents[file.path])
    return buffer.getvalue()


def _unix_mode(mode: str) -> int:
    if mode == _SYMLINK_MODE:
        return stat.S_IFLNK | 0o777
    if mode == _EXECUTABLE_MODE:
        return stat.S_IFREG | 0o755
    return stat.S_IFREG | 0o644


def _too_many_files(label: str) -> GithubImportError:
    return GithubImportError(
        f"The folder {label} has too many files to list.",
        code="GITHUB_ARCHIVE_TOO_LARGE",
        status_code=413,
    )


def _lfs_pointer(path: str, repository: str) -> GithubImportError:
    # Both the raw host and git blobs hand out the pointer, not the object;
    # installing the pointer's text as the file would be silently wrong.
    return GithubImportError(
        f"'{path}' in {repository} is stored with Git LFS, which a GitHub "
        "import cannot fetch.",
        code="GITHUB_LFS_UNSUPPORTED",
        status_code=422,
        details={"path": path},
    )


def _too_large(path: str, repository: str) -> GithubImportError:
    return GithubImportError(
        f"The folder '{path}' in {repository} exceeds the maximum allowed size.",
        code="GITHUB_ARCHIVE_TOO_LARGE",
        status_code=413,
        details={"path": path},
    )
