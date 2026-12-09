"""The GitHub a folder import talks to, served from a repository's zipball.

An import that names a folder never downloads the zipball: it resolves the
commit, lists the folder's git trees and downloads each file from the raw host
(`github_tree`). `GithubFolderStub` answers those three from the files a
zipball holds, for the e2e fixture servers that already hand out the zipball,
and records which files were downloaded.

The raw host is expected under ``/raw`` of the same server.
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from http.server import BaseHTTPRequestHandler
from urllib.parse import unquote, urlsplit

COMMIT = "c0ffee" + "0" * 34


def repository_files(archive: bytes) -> dict[str, bytes]:
    """The repository a zipball holds, its wrapping folder taken off."""
    with zipfile.ZipFile(io.BytesIO(archive)) as opened:
        members = opened.infolist()
        files = [info for info in members if not info.is_dir()]
        tops = {info.filename.split("/", 1)[0] for info in members}
        wrapped = len(tops) == 1 and all("/" in info.filename for info in files)
        return {
            (info.filename.split("/", 1)[1] if wrapped else info.filename): (
                opened.read(info)
            )
            for info in files
        }


def _tree_sha(folder: str) -> str:
    return hashlib.sha1(f"tree:{folder}".encode()).hexdigest()


class GithubFolderStub:
    def __init__(self, archive: bytes):
        self.files = repository_files(archive)
        #: Sizes the tree reports instead of the real ones, by path.
        self.declared_sizes: dict[str, int] = {}
        #: Repository paths downloaded from the raw host, in order.
        self.downloaded: list[str] = []
        #: ``owner/repo`` of each folder fetch (its commit lookup).
        self.repositories: list[str] = []

    def serve(self, handler: BaseHTTPRequestHandler) -> bool:
        """Answer ``handler``'s request if it is a folder fetch's."""
        url = urlsplit(handler.path)
        path = url.path
        if path.startswith("/repos/") and "/commits/" in path:
            self.repositories.append(
                path.removeprefix("/repos/").split("/commits/", 1)[0]
            )
            body: dict | None = {
                "sha": COMMIT,
                "commit": {"tree": {"sha": _tree_sha("")}},
            }
        elif path.startswith("/repos/") and "/git/trees/" in path:
            body = self._tree(
                path.rsplit("/", 1)[1], recursive="recursive=" in url.query
            )
        elif path.startswith("/raw/"):
            name = unquote(path.split(f"/{COMMIT}/", 1)[-1])
            self.downloaded.append(name)
            _send(handler, self.files.get(name), "application/octet-stream")
            return True
        else:
            return False
        _send(
            handler,
            None if body is None else json.dumps(body).encode(),
            "application/json",
        )
        return True

    def _tree(self, sha: str, *, recursive: bool) -> dict | None:
        folders = {""} | {
            "/".join(path.split("/")[:depth])
            for path in self.files
            for depth in range(1, path.count("/") + 1)
        }
        folder = next((f for f in folders if _tree_sha(f) == sha), None)
        if folder is None:
            return None
        prefix = f"{folder}/" if folder else ""
        entries = [
            {
                "path": sub.removeprefix(prefix),
                "type": "tree",
                "mode": "040000",
                "sha": _tree_sha(sub),
            }
            for sub in sorted(folders)
            if sub.startswith(prefix) and sub != folder
        ]
        entries += [
            {
                "path": path.removeprefix(prefix),
                "type": "blob",
                "mode": "100644",
                "sha": hashlib.sha1(path.encode()).hexdigest(),
                "size": self.declared_sizes.get(path, len(content)),
            }
            for path, content in self.files.items()
            if path.startswith(prefix)
        ]
        if not recursive:
            entries = [entry for entry in entries if "/" not in entry["path"]]
        return {"sha": sha, "tree": entries, "truncated": False}


def _send(handler: BaseHTTPRequestHandler, body: bytes | None, kind: str) -> None:
    if body is None:
        handler.send_response(404)
        handler.end_headers()
        return
    handler.send_response(200)
    handler.send_header("Content-Type", kind)
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)
