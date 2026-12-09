"""How a GitHub import reaches the repository: the pod's `github` connector.

Out of ``handlers.py``, which is past the file-size ceiling, because this is
the one part of the import with an opinion about accounts: none is named. The
archive is fetched through the pod's `github` pod connector as the person who
started the import -- their own account for a per-member connector, the shared
one for a shared connector -- and anonymously when the connector refuses (no
`github` connector in the pod, or no account of theirs on it), which is all a
public repository needs. The connector's refusal is what the person sees when
anonymous access did not reach the repository either (`github_fetcher`).

When the import names a folder inside the repository, only that folder is
fetched (`github_tree`) and narrowed (`github_folder`) before anything is
staged or planned.
"""

from __future__ import annotations

from app.core.authorization.scope import uow_scope
from app.core.authorization.service import AuthorizationDataService
from app.core.concurrency.offload import run_blocking
from app.modules.pod_bundle.config import pod_bundle_settings
from app.modules.pod_bundle.domain.state import ImportState
from app.modules.pod_bundle.events.work import BundleWorkerContext
from app.modules.pod_bundle.infrastructure import github_fetcher, github_folder

_ANONYMOUS_WARNING = "GitHub import used anonymous API access and may be rate-limited."
_POD_CONNECTOR_SLUG = "github"


def github_import_fetcher(
    worker_ctx: BundleWorkerContext, state: ImportState
) -> github_fetcher.GithubBundleFetcher:
    return github_fetcher.GithubBundleFetcher(
        operation_runner=_operation_runner(worker_ctx=worker_ctx, state=state)
    )


async def fetch_bundle_archive(
    fetcher: github_fetcher.GithubBundleFetcher,
    state: ImportState,
    *,
    owner: str,
    repo: str,
) -> bytes:
    """The repository's archive, or only its folder ``state.source.path``.

    A folder is fetched on its own (`github_tree`), never by downloading the
    whole repository: a repository of several bundles can be past the archive
    ceiling while the one asked for is well inside it. The folder arrives
    shaped like a zipball, so it is narrowed and checked exactly as one is.
    """
    if not state.source.path:
        return await fetcher.fetch_zipball(owner=owner, repo=repo, ref=state.source.ref)
    archive = await fetcher.fetch_folder(
        owner=owner, repo=repo, path=state.source.path, ref=state.source.ref
    )
    return await run_blocking(
        github_folder.bundle_in_folder,
        archive,
        state.source.path,
        repository=f"{owner}/{repo}",
        max_uncompressed_bytes=pod_bundle_settings.pod_bundle_max_uncompressed_bytes,
        limiter="cpu_bound",
    )


def note_anonymous_access(fetcher: object, state: ImportState) -> None:
    if (
        getattr(fetcher, "used_anonymous_access", False)
        and pod_bundle_settings.pod_bundle_github_token is None
        and _ANONYMOUS_WARNING not in state.warnings
    ):
        state.warnings.append(_ANONYMOUS_WARNING)


def _operation_runner(*, worker_ctx: BundleWorkerContext, state: ImportState):
    async def run(operation_name: str, payload: dict) -> dict:
        from app.modules.connectors.contracts.provisioning import (
            execute_resolved,
            resolve_operation,
        )

        # Resolve in a short scope, as the person who started the import; call
        # GitHub with no connection held.
        async with uow_scope(worker_ctx.uow_factory) as uow:
            actor = await AuthorizationDataService(uow.session).build_user_context(
                user_id=state.user_id,
                pod_id=state.pod_id,
            )
            resolved = await resolve_operation(
                uow,
                ctx=actor,
                pod_id=state.pod_id,
                connector=_POD_CONNECTOR_SLUG,
                operation_name=operation_name,
                payload=payload,
            )
            # A first per-member call adds the person's account to the pod.
            await uow.commit()
        async with uow_scope(worker_ctx.uow_factory) as uow:
            response = await execute_resolved(uow, resolved)
        if hasattr(response, "model_dump"):
            return response.model_dump(mode="json")
        return response if isinstance(response, dict) else {}

    return run
