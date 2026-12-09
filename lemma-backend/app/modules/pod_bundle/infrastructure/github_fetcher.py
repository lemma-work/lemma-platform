"""Stream public or authenticated GitHub repository archives."""

from __future__ import annotations

import base64
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import quote

import httpx

from app.core.domain.errors import DomainError
from app.core.log.log import get_logger
from app.modules.pod_bundle.config import pod_bundle_settings
from app.modules.pod_bundle.domain.errors import BundleInvalidError, GithubImportError
from app.modules.pod_bundle.infrastructure import github_tree

_REPO_URL_RE = re.compile(
    r"^(?:https?://github\.com/)?(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:\.git)?/?$"
)

logger = get_logger(__name__)

OperationRunner = Callable[[str, dict], Awaitable[dict]]

#: What the pod's `github` connector answers when it cannot run for this
#: person. Not a GitHub failure: the import falls back to anonymous access,
#: which is all a public repository needs, and reports the refusal only when
#: anonymous access did not reach the repository either.
#:
#: ``OAUTH_FLOW_ERROR`` is the account's token failing to refresh for a reason
#: nobody classified -- the token endpoint down, or an answer in a dialect the
#: connector does not read as a withdrawn grant. It is here because the account
#: is as unusable for this fetch as a missing one: without it, a plugin in a
#: public repository failed to install on the stale GitHub sign-in of whoever
#: pressed Add, a credential the fetch never needed.
_CONNECTOR_REFUSALS = frozenset(
    {
        "CONNECTION_REQUIRED",
        "CONNECTION_REQUIRES_PERSON",
        "CONNECTOR_NEEDS_ACCOUNT",
        "CONNECTOR_UNAVAILABLE",
        "OAUTH_FLOW_ERROR",
        "POD_CONNECTOR_NOT_FOUND",
        "REAUTH_REQUIRED",
    }
)
#: Anonymous failures an account would have avoided: GitHub answers 404 for a
#: private repository asked for anonymously. A rate limit is not among them --
#: it is retried as one, and replacing it would lose that.
_NEEDS_AN_ACCOUNT = frozenset(
    {"GITHUB_REPOSITORY_NOT_FOUND", "GITHUB_IMPORT_UNAUTHORIZED"}
)


def _is_connector_refusal(error: DomainError) -> bool:
    return getattr(error, "code", None) in _CONNECTOR_REFUSALS


def parse_repo_ref(
    *,
    repo_url: str | None,
    owner: str | None,
    repo: str | None,
) -> tuple[str, str]:
    if owner and repo:
        return owner, repo
    if repo_url:
        match = _REPO_URL_RE.match(repo_url.strip())
        if match:
            return match.group("owner"), match.group("repo")
    raise BundleInvalidError("Provide a GitHub repo_url or an owner and repo.")


class GithubBundleFetcher:
    def __init__(
        self,
        *,
        client: httpx.AsyncClient | None = None,
        operation_runner: OperationRunner | None = None,
    ):
        self._client = client
        self._run = operation_runner
        #: Whether the archive came without an account, for the job's warning.
        self.used_anonymous_access = False

    async def fetch_zipball(
        self,
        *,
        owner: str,
        repo: str,
        ref: str | None = None,
    ) -> bytes:
        return await self._with_fallback(
            lambda: self._fetch_authenticated(owner=owner, repo=repo, ref=ref),
            lambda: self._fetch_anonymous(owner=owner, repo=repo, ref=ref),
        )

    async def fetch_folder(
        self,
        *,
        owner: str,
        repo: str,
        path: str,
        ref: str | None = None,
    ) -> bytes:
        """A zipball of folder ``path`` alone, never the whole repository.

        The archive ceiling applies to the folder (`github_tree`), so a
        repository too big to download whole still installs a bundle from one
        of its folders.
        """

        async def fetch(source: github_tree.TreeSource) -> bytes:
            return await github_tree.fetch_folder_archive(
                source,
                owner=owner,
                repo=repo,
                ref=ref,
                path=path,
                max_bytes=pod_bundle_settings.pod_bundle_max_archive_bytes,
            )

        async def anonymous() -> bytes:
            async with self._http_client() as client:
                return await fetch(
                    _AnonymousTreeSource(
                        client, owner=owner, repo=repo, headers=self._github_headers()
                    )
                )

        async def authenticated() -> bytes:
            assert self._run is not None
            return await fetch(_ConnectorTreeSource(self._run, owner=owner, repo=repo))

        return await self._with_fallback(authenticated, anonymous)

    async def _with_fallback(
        self,
        authenticated: Callable[[], Awaitable[bytes]],
        anonymous: Callable[[], Awaitable[bytes]],
    ) -> bytes:
        refusal: DomainError | None = None
        if self._run is not None:
            try:
                return await authenticated()
            except DomainError as exc:
                if not _is_connector_refusal(exc):
                    raise
                refusal = exc
                # The only trace of it: the import's own warning is shown only
                # where the deployment has no GitHub token of its own.
                logger.info(
                    "pod_bundle.github_fetcher.anonymous_fallback.observed",
                    refusal_code=str(getattr(exc, "code", "")),
                )
        self.used_anonymous_access = True
        try:
            return await anonymous()
        except GithubImportError as anonymous_error:
            if refusal is not None and anonymous_error.code in _NEEDS_AN_ACCOUNT:
                # Connecting (or declaring the connector) is the remedy, and
                # the refusal is what carries the link to it.
                raise refusal from anonymous_error
            raise

    @asynccontextmanager
    async def _http_client(self) -> AsyncIterator[httpx.AsyncClient]:
        if self._client is not None:
            yield self._client
            return
        timeout = pod_bundle_settings.pod_bundle_github_fetch_timeout_seconds
        async with httpx.AsyncClient(follow_redirects=True, timeout=timeout) as client:
            yield client

    async def _fetch_anonymous(
        self, *, owner: str, repo: str, ref: str | None
    ) -> bytes:
        base = pod_bundle_settings.pod_bundle_github_api_base.rstrip("/")
        path = f"/repos/{owner}/{repo}/zipball"
        if ref:
            path = f"{path}/{ref}"
        headers = self._github_headers()
        return await self._stream_url(
            f"{base}{path}",
            headers=headers,
            owner=owner,
            repo=repo,
        )

    async def _fetch_authenticated(
        self,
        *,
        owner: str,
        repo: str,
        ref: str | None,
    ) -> bytes:
        assert self._run is not None
        if not ref:
            repo_result = _unwrap_operation(
                await self._run(
                    "repos_get",
                    {"owner": owner, "repo": repo},
                )
            )
            ref_value = repo_result.get("default_branch")
            ref = ref_value if isinstance(ref_value, str) and ref_value else "main"

        try:
            result = _unwrap_operation(
                await self._run(
                    "repos_download_zipball_archive",
                    {"owner": owner, "repo": repo, "ref": ref},
                )
            )
        except DomainError as exc:
            if _is_connector_refusal(exc):
                raise
            raise _map_connector_error(exc, owner=owner, repo=repo) from exc

        # The archive endpoint answers with a redirect to a short-lived signed
        # URL; the connector's HTTP executor follows it (re-validating each hop
        # and dropping the account's credentials once off GitHub's origin), so
        # what arrives here is always the archive itself.
        inline = _extract_binary(result)
        if inline is None:
            raise GithubImportError(
                "GitHub did not return an archive download location.",
                code="GITHUB_ARCHIVE_INVALID",
                status_code=422,
            )
        return _validate_archive(inline, owner=owner, repo=repo)

    def _github_headers(self) -> dict[str, str]:
        headers = {
            "User-Agent": "lemma-pod-bundle",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        token = pod_bundle_settings.pod_bundle_github_token
        if token:
            headers["Authorization"] = f"Bearer {token.get_secret_value()}"
        return headers

    async def _stream_url(
        self,
        url: str,
        *,
        headers: dict[str, str],
        owner: str,
        repo: str,
    ) -> bytes:
        async with self._http_client() as client:
            content = await _get_capped(
                client,
                url,
                headers=headers,
                owner=owner,
                repo=repo,
                limit=pod_bundle_settings.pod_bundle_max_archive_bytes,
                too_large=f"The {owner}/{repo} archive exceeds the maximum allowed size.",
            )
        return _validate_archive(content, owner=owner, repo=repo)


class _AnonymousTreeSource:
    """A folder's trees over the REST API; its blobs from the raw host.

    Blobs come from ``raw.githubusercontent.com`` at the resolved commit, which
    does not count against the REST API's 60-an-hour anonymous allowance -- a
    template folder is a few hundred files.
    """

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        owner: str,
        repo: str,
        headers: dict[str, str],
    ):
        self._client = client
        self._owner = owner
        self._repo = repo
        self._headers = headers
        api = pod_bundle_settings.pod_bundle_github_api_base.rstrip("/")
        self._api = f"{api}/repos/{owner}/{repo}"

    async def commit(self, ref: str | None) -> tuple[str, str]:
        body = await self._json(
            f"{self._api}/commits/{quote(ref or 'HEAD', safe='/')}",
            params={"per_page": "1"},
        )
        return _commit_shas(body)

    async def tree(self, sha: str, *, recursive: bool) -> github_tree.TreeListing:
        params = {"recursive": "1"} if recursive else None
        return _tree_listing(
            await self._json(f"{self._api}/git/trees/{sha}", params=params)
        )

    async def blob(self, *, commit: str, path: str, sha: str, limit: int) -> bytes:
        raw = pod_bundle_settings.pod_bundle_github_raw_base.rstrip("/")
        return await _get_capped(
            self._client,
            f"{raw}/{self._owner}/{self._repo}/{commit}/{quote(path, safe='/')}",
            headers={
                key: value
                for key, value in self._headers.items()
                if key in {"User-Agent", "Authorization"}
            },
            owner=self._owner,
            repo=self._repo,
            limit=limit,
            too_large=f"The {self._owner}/{self._repo} folder exceeds the maximum allowed size.",
        )

    async def _json(
        self, url: str, *, params: dict[str, str] | None
    ) -> github_tree.JsonObject:
        try:
            response = await self._client.get(url, headers=self._headers, params=params)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise _transient(self._owner, self._repo) from exc
        _raise_for_github_status(response, owner=self._owner, repo=self._repo)
        try:
            body = response.json()
        except ValueError as exc:
            raise _unreadable() from exc
        if not isinstance(body, dict):
            raise _unreadable()
        return body


class _ConnectorTreeSource:
    """A folder's trees and blobs through the pod's `github` connector."""

    def __init__(self, run: OperationRunner, *, owner: str, repo: str):
        self._run = run
        self._owner = owner
        self._repo = repo

    async def commit(self, ref: str | None) -> tuple[str, str]:
        return _commit_shas(
            await self._call("repos_get_commit", ref=ref or "HEAD", per_page=1)
        )

    async def tree(self, sha: str, *, recursive: bool) -> github_tree.TreeListing:
        extra = {"recursive": "1"} if recursive else {}
        return _tree_listing(await self._call("git_get_tree", tree_sha=sha, **extra))

    async def blob(self, *, commit: str, path: str, sha: str, limit: int) -> bytes:
        body = await self._call("git_get_blob", file_sha=sha)
        content = body.get("content")
        if not isinstance(content, str):
            raise _unreadable()
        if body.get("encoding") == "utf-8":
            data = content.encode()
        else:
            try:
                data = base64.b64decode(content)
            except ValueError as exc:
                raise _unreadable() from exc
        if len(data) > limit:
            raise GithubImportError(
                f"The {self._owner}/{self._repo} folder exceeds the maximum allowed size.",
                code="GITHUB_ARCHIVE_TOO_LARGE",
                status_code=413,
            )
        return data

    async def _call(self, operation: str, **payload: object) -> dict[str, object]:
        try:
            return _unwrap_operation(
                await self._run(
                    operation, {"owner": self._owner, "repo": self._repo, **payload}
                )
            )
        except DomainError as exc:
            if _is_connector_refusal(exc):
                raise
            raise _map_connector_error(exc, owner=self._owner, repo=self._repo) from exc


def _commit_shas(body: github_tree.JsonObject) -> tuple[str, str]:
    commit = body.get("sha")
    details = body.get("commit")
    root = details.get("tree") if isinstance(details, dict) else None
    tree = root.get("sha") if isinstance(root, dict) else None
    if not isinstance(commit, str) or not isinstance(tree, str):
        raise _unreadable()
    return commit, tree


def _tree_listing(body: github_tree.JsonObject) -> github_tree.TreeListing:
    entries = body.get("tree")
    if not isinstance(entries, list):
        raise _unreadable()
    return github_tree.TreeListing(
        entries=[entry for entry in entries if isinstance(entry, dict)],
        truncated=bool(body.get("truncated")),
    )


def _unreadable() -> GithubImportError:
    return GithubImportError(
        "GitHub returned a response the import could not read.",
        code="GITHUB_ARCHIVE_INVALID",
        status_code=422,
    )


def _transient(owner: str, repo: str) -> GithubImportError:
    return GithubImportError(
        f"GitHub is temporarily unavailable for {owner}/{repo}.",
        code="GITHUB_IMPORT_TRANSIENT",
        status_code=503,
    )


async def _get_capped(
    client: httpx.AsyncClient,
    url: str,
    *,
    headers: dict[str, str],
    owner: str,
    repo: str,
    limit: int,
    too_large: str,
) -> bytes:
    """``url``'s body, refused (413) once it is past ``limit`` bytes."""

    def refuse() -> GithubImportError:
        return GithubImportError(
            too_large, code="GITHUB_ARCHIVE_TOO_LARGE", status_code=413
        )

    try:
        async with client.stream("GET", url, headers=headers) as response:
            _raise_for_github_status(response, owner=owner, repo=repo)
            content_length = response.headers.get("content-length")
            if content_length:
                try:
                    declared_size = int(content_length)
                except ValueError:
                    declared_size = 0
                if declared_size > limit:
                    raise refuse()
            content = bytearray()
            async for chunk in response.aiter_bytes():
                content.extend(chunk)
                if len(content) > limit:
                    raise refuse()
    except GithubImportError:
        raise
    except (httpx.TimeoutException, httpx.TransportError) as exc:
        raise _transient(owner, repo) from exc
    return bytes(content)


def _raise_for_github_status(
    response: httpx.Response,
    *,
    owner: str,
    repo: str,
) -> None:
    status = response.status_code
    if status == 404:
        raise GithubImportError(
            f"Repository {owner}/{repo} was not found or requires a connected GitHub account.",
            code="GITHUB_REPOSITORY_NOT_FOUND",
            status_code=404,
        )
    if status in {401, 403}:
        code = (
            "GITHUB_RATE_LIMITED"
            if response.headers.get("x-ratelimit-remaining") == "0"
            else "GITHUB_IMPORT_UNAUTHORIZED"
        )
        raise GithubImportError(
            f"GitHub did not authorize access to {owner}/{repo}.",
            code=code,
            status_code=429 if code == "GITHUB_RATE_LIMITED" else 403,
        )
    if status == 429:
        raise GithubImportError(
            "GitHub rate-limited the repository download.",
            code="GITHUB_RATE_LIMITED",
            status_code=429,
        )
    if status >= 500:
        raise GithubImportError(
            "GitHub is temporarily unavailable.",
            code="GITHUB_IMPORT_TRANSIENT",
            status_code=503,
        )
    if status >= 400:
        raise GithubImportError(
            f"GitHub returned {status} fetching {owner}/{repo}.",
            code="GITHUB_ARCHIVE_INVALID",
            status_code=422,
        )


def _validate_archive(content: bytes, *, owner: str, repo: str) -> bytes:
    if len(content) > pod_bundle_settings.pod_bundle_max_archive_bytes:
        raise GithubImportError(
            f"The {owner}/{repo} archive exceeds the maximum allowed size.",
            code="GITHUB_ARCHIVE_TOO_LARGE",
            status_code=413,
        )
    if not content.startswith(b"PK"):
        raise GithubImportError(
            "GitHub did not return a zip archive.",
            code="GITHUB_ARCHIVE_INVALID",
            status_code=422,
        )
    return content


def _extract_binary(value: object) -> bytes | None:
    """Decode the connector's ``BinaryContentResult`` shape."""
    if not isinstance(value, dict) or value.get("type") != "binary_content":
        return None
    encoded = value.get("content_base64")
    if not isinstance(encoded, str):
        return None
    try:
        return base64.b64decode(encoded, validate=True)
    except ValueError, TypeError:
        return None


def _unwrap_operation(result: object) -> dict[str, Any]:
    """Peel ``OperationExecutionResponse.result`` off the provider's response."""
    current = result
    if isinstance(current, dict) and "result" in current:
        current = current["result"]
    return current if isinstance(current, dict) else {}


def _map_connector_error(
    exc: DomainError,
    *,
    owner: str,
    repo: str,
) -> GithubImportError:
    # The connector maps GitHub's status onto its own domain error, which does
    # not always keep the number (a rate limit becomes a generic failure), so
    # prefer the provider status it records in the details.
    details = getattr(exc, "details", None)
    upstream = details.get("upstream_status") if isinstance(details, dict) else None
    status = (
        upstream if isinstance(upstream, int) else getattr(exc, "status_code", None)
    )
    # A refused credential is the one the connector deliberately does not
    # report as 401, which this API's clients take for their own session
    # ending. With no provider status recorded, its code is what says so.
    credential_refused = exc.code == "OPERATION_EXECUTION_UNAUTHORIZED"
    if status == 404:
        return GithubImportError(
            f"Repository {owner}/{repo} was not found.",
            code="GITHUB_REPOSITORY_NOT_FOUND",
            status_code=404,
        )
    if status in {401, 403} or credential_refused:
        return GithubImportError(
            f"GitHub did not authorize access to {owner}/{repo}.",
            code="GITHUB_IMPORT_UNAUTHORIZED",
            status_code=403,
        )
    if status == 429:
        return GithubImportError(
            "GitHub rate-limited the repository download.",
            code="GITHUB_RATE_LIMITED",
            status_code=429,
        )
    if isinstance(status, int) and status >= 500:
        return GithubImportError(
            "GitHub is temporarily unavailable.",
            code="GITHUB_IMPORT_TRANSIENT",
            status_code=503,
        )
    return GithubImportError(
        "GitHub could not download the repository archive.",
        code="GITHUB_ARCHIVE_INVALID",
        status_code=422,
    )
