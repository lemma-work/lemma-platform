from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any

from ..openapi_client.api.functions import (
    function_contacts_update,
    function_create,
    function_delete,
    function_get,
    function_list,
    function_permissions_get,
    function_permissions_replace,
    function_revision_get,
    function_revision_list,
    function_revision_promote,
    function_run,
    function_run_cancel,
    function_run_get,
    function_run_list,
    function_update,
)
from ..openapi_client.models.create_function_request import CreateFunctionRequest
from ..openapi_client.models.function_contact_access_request import (
    FunctionContactAccessRequest,
)
from ..openapi_client.models.function_response import FunctionResponse
from ..openapi_client.models.execute_function_request import ExecuteFunctionRequest
from ..openapi_client.models.function_detail_response import FunctionDetailResponse
from ..openapi_client.models.function_list_response import FunctionListResponse
from ..openapi_client.models.function_permissions_replace_request import (
    FunctionPermissionsReplaceRequest,
)
from ..openapi_client.models.function_permissions_response import (
    FunctionPermissionsResponse,
)
from ..openapi_client.models.function_revision_list_response import (
    FunctionRevisionListResponse,
)
from ..openapi_client.models.function_revision_promote_response import (
    FunctionRevisionPromoteResponse,
)
from ..openapi_client.models.function_revision_response import (
    FunctionRevisionResponse,
)
from ..openapi_client.models.function_run_list_response import FunctionRunListResponse
from ..openapi_client.models.function_run_response import FunctionRunResponse
from ..openapi_client.models.update_function_request import UpdateFunctionRequest
from ..errors import (
    FunctionRunFailed,
    LemmaAPIError,
    LemmaError,
    LemmaTimeoutError,
)
from ..types import FunctionInput
from .base import BoundResource, as_uuid, compact

#: A run in one of these has finished; any other status is still going.
_FINISHED = frozenset({"COMPLETED", "FAILED", "CANCELLED"})
_FAILED = frozenset({"FAILED", "CANCELLED"})

#: The first look at an unfinished run comes soon -- a small run is done in
#: about a second -- and the gap doubles up to the cap.
_FIRST_POLL_SECONDS = 0.25
_MAX_POLL_SECONDS = 5.0


def _run_at(at: datetime | timedelta | None) -> str | None:
    """``at`` as the API reads it: an ISO 8601 instant with its offset."""
    if at is None:
        return None
    if isinstance(at, timedelta):
        return (datetime.now(timezone.utc) + at).isoformat()
    if at.utcoffset() is None:
        raise ValueError(
            "at needs a timezone: datetime.now(timezone.utc) + timedelta(...), "
            "or pass a timedelta"
        )
    return at.isoformat()


def _status(run: Any) -> str:
    status = getattr(run, "status", None)
    return str(getattr(status, "value", status) or "").upper()


def _settled(run: Any) -> Any:
    """The run, or ``FunctionRunFailed`` when it finished failed."""
    if _status(run) in _FAILED:
        raise FunctionRunFailed(run)
    return run


class FunctionRuns:
    """A function's runs: start one without waiting, wait on one, list them.

    Calling it -- ``functions.runs(name)`` -- lists runs, as it always has.
    """

    def __init__(self, functions: PodFunctions) -> None:
        self._functions = functions

    def __call__(self, name: str, *, limit: int = 100) -> FunctionRunListResponse:
        return self.list(name, limit=limit)

    def list(self, name: str, *, limit: int = 100) -> FunctionRunListResponse:
        functions = self._functions
        return functions._call(
            function_run_list, functions._pod_uuid(), name, limit=limit
        )

    def get(self, name: str, run_id: str) -> FunctionRunResponse:
        return self._functions.run_get(name, run_id)

    def start(
        self,
        name: str,
        input: FunctionInput | None = None,
        *,
        revision: str | None = None,
        at: datetime | timedelta | None = None,
    ) -> FunctionRunResponse:
        """Queue a run and return at once, still PENDING.

        For a run that may outlast the caller's connection. Follow it with
        :meth:`wait`, or read it back with :meth:`get`.

        ``at`` starts it later, once: a timezone-aware ``datetime``, or a
        ``timedelta`` from now. It must be at least a few seconds away and
        within the pod's horizon (7 days unless its plan says otherwise), and
        a pod holds only so many such runs waiting; the server refuses each
        with 422 (``RUN_AT_TOO_SOON``, ``RUN_AT_TOO_FAR``,
        ``TOO_MANY_DELAYED_RUNS``). :meth:`cancel` it before then and it never
        runs. Needs ``function.execute``, like any run.
        """
        return self._functions._execute(
            name, input, revision=revision, run_at=_run_at(at)
        )

    def cancel(self, name: str, run_id: str) -> FunctionRunResponse:
        """Cancel a run that has not finished -- a delayed one before its time
        never starts. Your own run takes ``function.execute``; anybody else's
        ``function.update``. A finished run is refused (409)."""
        functions = self._functions
        return functions._call(
            function_run_cancel, functions._pod_uuid(), name, as_uuid(run_id)
        )

    def wait(
        self,
        name: str,
        run_id: str,
        *,
        timeout: float | None = None,
        max_poll_interval: float | None = None,
    ) -> FunctionRunResponse:
        """Read a run back until it finishes, and return it.

        Raises ``FunctionRunFailed`` when it finished FAILED or CANCELLED, and
        ``LemmaTimeoutError`` when ``timeout`` seconds pass first (the run goes
        on; wait again or read it later). The gap between reads starts short
        and doubles up to ``max_poll_interval`` seconds (default 5).
        """
        deadline = None if timeout is None else time.monotonic() + timeout
        cap = _MAX_POLL_SECONDS if max_poll_interval is None else max_poll_interval
        delay = min(_FIRST_POLL_SECONDS, cap)
        while True:
            run = self.get(name, run_id)
            if _status(run) in _FINISHED:
                return _settled(run)
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise LemmaTimeoutError(
                        f"function run {run_id} did not finish within {timeout}s"
                    )
                delay = min(delay, remaining)
            time.sleep(delay)
            delay = min(delay * 2, cap)


class PodFunctions(BoundResource):
    def list(
        self, *, limit: int = 100, include: list[str] | None = None
    ) -> FunctionListResponse:
        """List functions. Pass ``include=["permissions"]`` to get each
        function's grants in the same request — one query for the whole page,
        rather than a per-function permissions call each."""
        return self._call(
            function_list, self._pod_uuid(), limit=limit, include=include or []
        )

    def create(self, request: CreateFunctionRequest) -> FunctionDetailResponse:
        return self._call(function_create, self._pod_uuid(), body=request)

    def get(self, name: str) -> FunctionDetailResponse:
        return self._call(function_get, self._pod_uuid(), name)

    def update(
        self, name: str, request: UpdateFunctionRequest
    ) -> FunctionDetailResponse:
        return self._call(function_update, self._pod_uuid(), name, body=request)

    def delete(self, name: str) -> None:
        self._call(function_delete, self._pod_uuid(), name)

    def run(
        self,
        name: str,
        input: FunctionInput | None = None,
        *,
        revision: str | None = None,
        timeout: float | None = None,
    ) -> FunctionRunResponse:
        """Run a function and return its finished run.

        ``revision`` runs a specific built revision instead of the live one --
        a revision number (``r12``) or a hash prefix. It requires
        ``function.update``: running a superseded build is an authoring action,
        so a caller who may only execute always gets the revision the pod has
        actually signed off on.

        Waits for every run, a JOB function's included, up to ``timeout``
        seconds (default: no limit; ``LemmaTimeoutError`` when it passes, and
        the run goes on). Raises ``FunctionRunFailed`` -- carrying the run, its
        error and its logs -- when the run finished FAILED or CANCELLED. To
        queue a run without waiting, use ``runs.start``.
        """
        # Queued and read back, not held open in one request: a proxy in
        # front of the API cuts a request that outlives its own limit, and the
        # run would go on with nobody holding its result.
        started = self._execute(name, input, revision=revision)
        if _status(started) in _FINISHED:
            return _settled(started)
        return self.runs.wait(name, str(started.id), timeout=timeout)

    execute = run

    def _execute(
        self,
        name: str,
        input: FunctionInput | None,
        *,
        revision: str | None,
        run_at: str | None = None,
    ) -> FunctionRunResponse:
        """Queue a run (``wait: false``) and return it as the server answered."""
        body = compact({"input_data": input, "revision": revision, "run_at": run_at})
        try:
            run = self._call(
                function_run,
                self._pod_uuid(),
                name,
                body={**body, "wait": False},
                body_model=ExecuteFunctionRequest,
            )
        except LemmaAPIError as exc:
            # A server from before `wait` refuses the field (its request model
            # forbids extras). It runs the function within the request
            # instead, which is all it can do.
            if exc.status_code != 422 or "wait" not in f"{exc} {exc.details}":
                raise
            run = self._call(
                function_run,
                self._pod_uuid(),
                name,
                body=body,
                body_model=ExecuteFunctionRequest,
            )
        if run is None:
            raise LemmaError(f"function {name} answered without its run")
        return run

    @property
    def runs(self) -> FunctionRuns:
        return FunctionRuns(self)

    def run_get(self, name: str, run_id: str) -> FunctionRunResponse:
        return self._call(function_run_get, self._pod_uuid(), name, as_uuid(run_id))

    def permissions(self, name: str) -> FunctionPermissionsResponse:
        return self._call(function_permissions_get, self._pod_uuid(), name)

    def replace_permissions(
        self,
        name: str,
        request: FunctionPermissionsReplaceRequest,
    ) -> FunctionPermissionsResponse:
        return self._call(
            function_permissions_replace,
            self._pod_uuid(),
            name,
            body=request,
        )

    def set_contacts_invoke(self, name: str, enabled: bool) -> FunctionResponse:
        """Let a contact's conversation call this function, or stop it.

        It runs as its owner's runs do, held to its own grants, and is told the
        asking contact as ``contact_id`` in its input.
        """
        return self._call(
            function_contacts_update,
            self._pod_uuid(),
            name,
            body={"contacts_invoke": enabled},
            body_model=FunctionContactAccessRequest,
        )

    def revisions(
        self,
        name: str,
        *,
        limit: int = 50,
        page_token: str | None = None,
    ) -> FunctionRevisionListResponse:
        """One page of this function's built revisions, newest first.

        Paged. A response whose ``next_page_token`` is set has more -- pass it
        back as ``page_token``, or use :meth:`all_revisions`.
        """
        return self._call(
            function_revision_list,
            self._pod_uuid(),
            name,
            limit=limit,
            page_token=page_token,
        )

    def all_revisions(self, name: str, *, page_size: int = 200) -> list[Any]:
        """Every revision, newest first, paged to exhaustion.

        See :meth:`AppsResource.list_all_releases` for why a history has pages:
        retention stamps these rows rather than removing them, and the live one
        is never stamped at all.
        """
        items: list[Any] = []
        token: str | None = None
        while True:
            page = self.revisions(name, limit=page_size, page_token=token)
            items.extend(getattr(page, "items", None) or [])
            token = getattr(page, "next_page_token", None)
            if not isinstance(token, str) or not token:
                return items

    def revision(self, name: str, revision_ref: str) -> FunctionRevisionResponse:
        """One revision, with its source and the schemas its code implements."""
        return self._call(function_revision_get, self._pod_uuid(), name, revision_ref)

    def promote_revision(
        self, name: str, revision_ref: str
    ) -> FunctionRevisionPromoteResponse:
        """Make an existing revision live.

        Its input/output/config schemas are restored with it, since they are the
        contract its code implements. The response reports whether that contract
        differs from the one that was live.
        """
        return self._call(
            function_revision_promote, self._pod_uuid(), name, revision_ref
        )
