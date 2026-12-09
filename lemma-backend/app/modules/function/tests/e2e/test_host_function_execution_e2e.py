"""Functions on this machine, with no sandbox fabric at all.

What Lemma Desktop does by default on a Mac
(docs/architecture/desktop-host-functions.md): a pod's function runtime is a
process the backend starts beside itself, confined by Seatbelt where there is
one, reaching the backend on loopback. Nothing here starts a container or a
VM: the run would fail if anything tried, because no provider fixture is up.

Through the shipping paths, end to end:

* saving a function that declares a third-party package builds its
  dependencies for the host's platform and extracts its schema in the
  runtime;
* an API run, called through the HTTP API, writes a record through the Lemma
  API with the delegated token the runtime hands the function;
* a revision built for the Linux sandbox -- a pod imported from the cloud --
  is rebuilt for the host when it is called, and the call runs on it;
* a workflow function node -- how a schedule reaches a function, since
  schedules start workflows -- queues the run through
  ``FunctionControlAdapter``, and the run's ``function.run`` item, claimed by
  the work runtime in-process, runs it on the same host runtime.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi import status

from sandbox_runtime.protocol import WorkloadKind

from app.core.infrastructure.db.uow_factory import SessionUnitOfWorkFactory
from app.core.infrastructure.work import WorkClass, WorkRegistry
from app.core.infrastructure.work.testing import run_until_idle
from app.modules.function.api.dependencies import get_function_storage_factory
from app.modules.function.application.function_artifact_builder import (
    FunctionArtifactBuilder,
)
from app.modules.function.config import function_settings
from app.modules.function.events.run_work import register_function_run_work
from app.modules.function.infrastructure.repositories import FunctionRepository
from app.modules.function.infrastructure.revision_retarget_store import (
    RevisionRetargetStore,
)
from app.modules.function.infrastructure.workflow_control import (
    FunctionControlAdapter,
)
from app.modules.test_support.e2e.function_helpers import (
    create_function,
    create_table,
    replace_function_resource_grants,
    replace_role_resource_grants,
    run_function,
    wait_for_run_completion,
)
from app.modules.workspace.config import workspace_settings
from app.modules.workspace.domain.host_functions import host_function_sandbox_id
from app.modules.workspace.providers.host_function_launch import SANDBOX_EXEC
from app.modules.workspace.services.sandbox_composition import (
    build_local_client,
    reset_sandbox_service,
)

pytestmark = [pytest.mark.e2e, pytest.mark.drives_work]

_SEATBELT = sys.platform == "darwin" and os.path.exists(SANDBOX_EXEC)

#: A package with no compiled code builds for any platform from any platform;
#: on a Mac, a compiled one too, which is what building for the host is for.
_PACKAGES = (
    ("tabulate>=0.9,<1", "orjson>=3.11,<4") if _SEATBELT else ("tabulate>=0.9,<1",)
)


@pytest.fixture
async def functions_on_this_machine(backend_server) -> AsyncIterator[Path]:
    """Point functions at the host, and at the real backend on loopback."""
    root = Path(os.path.realpath(tempfile.mkdtemp(prefix="lhf-")))
    saved_workspace = {
        name: getattr(workspace_settings, name)
        for name in (
            "function_runtime_target",
            "host_function_root",
            "host_function_confinement",
            "runtime_credential_key",
        )
    }
    saved_gateway = function_settings.function_host_runtime_gateway_url
    workspace_settings.function_runtime_target = "host"
    workspace_settings.host_function_root = str(root)
    workspace_settings.host_function_confinement = "seatbelt" if _SEATBELT else "none"
    # The deployment's own provider is still built beside the host one, and
    # refuses to be built without its key; it is never called.
    workspace_settings.runtime_credential_key = "test-runtime-credential-key-32-bytes"
    function_settings.function_host_runtime_gateway_url = backend_server[
        "host_base_url"
    ]
    await reset_sandbox_service()
    try:
        yield root
    finally:
        # Closing the service closes the provider, which stops every runtime
        # it started.
        await reset_sandbox_service()
        for name, value in saved_workspace.items():
            setattr(workspace_settings, name, value)
        function_settings.function_host_runtime_gateway_url = saved_gateway
        shutil.rmtree(root, ignore_errors=True)


def _code(function_name: str, table_name: str) -> str:
    packages = f"#python_packages: {' '.join(_PACKAGES)}"
    compiled = "import orjson\n" if _SEATBELT else ""
    roundtrip = (
        "title = orjson.loads(orjson.dumps({'t': title}))['t']\n    "
        if _SEATBELT
        else ""
    )
    return f"""#input_type_name: SaveInput
#output_type_name: SaveResult
#function_name: {function_name}
{packages}

import os
{compiled}from pydantic import BaseModel
from tabulate import tabulate
from lemma_sdk import FunctionContext, Pod

class SaveInput(BaseModel):
    title: str

class SaveResult(BaseModel):
    record_id: str
    rendered: str
    database_url_visible: bool

async def {function_name}(ctx: FunctionContext, data: SaveInput) -> SaveResult:
    title = data.title
    {roundtrip}record = Pod.from_env().table("{table_name}").create({{"title": title}})
    return SaveResult(
        record_id=str(record["id"]),
        rendered=tabulate([[title]], tablefmt="plain"),
        database_url_visible="DATABASE_URL" in os.environ,
    )"""


async def _function_that_writes_a_record(
    authenticated_client, pod_id: str, function_type: str
) -> tuple[str, str]:
    suffix = uuid4().hex[:8]
    function_name = f"host_fn_{suffix}"
    table_name = f"host_notes_{suffix}"
    await create_table(authenticated_client, pod_id, table_name)
    await create_function(
        authenticated_client,
        pod_id,
        {
            "name": function_name,
            "description": "Runs on this machine",
            "type": function_type,
            "code": _code(function_name, table_name),
        },
    )
    write = ["datastore.table.read", "datastore.record.write"]
    await replace_function_resource_grants(
        authenticated_client,
        pod_id,
        function_name,
        [
            {
                "resource_type": "datastore_table",
                "resource_name": table_name,
                "permission_ids": write,
            }
        ],
    )
    await replace_role_resource_grants(
        authenticated_client,
        pod_id,
        "POD_ADMIN",
        [
            {
                "resource_type": "datastore_table",
                "resource_name": table_name,
                "permission_ids": [*write, "datastore.record.read"],
            }
        ],
    )
    return function_name, table_name


async def _titles(authenticated_client, pod_id: str, table_name: str) -> list[str]:
    response = await authenticated_client.get(
        f"/pods/{pod_id}/datastore/tables/{table_name}/records",
    )
    assert response.status_code == status.HTTP_200_OK, response.text
    return [item["title"] for item in response.json()["items"]]


@pytest.mark.asyncio
async def test_an_api_function_with_a_package_runs_on_this_machine(
    functions_on_this_machine: Path,
    authenticated_client,
    test_pod,
) -> None:
    pod_id = test_pod["id"]
    function_name, table_name = await _function_that_writes_a_record(
        authenticated_client, pod_id, "API"
    )

    run = await run_function(
        authenticated_client, pod_id, function_name, {"title": "on the Mac"}
    )

    output = run["output_data"]
    assert output["rendered"] == "on the Mac"
    # Built from nothing: none of the backend's environment reaches it.
    assert output["database_url_visible"] is False
    assert await _titles(authenticated_client, pod_id, table_name) == ["on the Mac"]
    # The pod's runtime is the host one, in the pod's own folder.
    async with build_local_client() as client:
        runtime = await client.inspect_sandbox(WorkloadKind.FUNCTION, UUID(pod_id))
    assert runtime is not None and runtime.ready
    assert runtime.sandbox_id == host_function_sandbox_id(UUID(pod_id))
    assert (functions_on_this_machine / runtime.sandbox_id.hex / "home").is_dir()


@pytest.mark.asyncio
async def test_a_workflow_function_node_runs_on_this_machine(
    functions_on_this_machine: Path,
    authenticated_client,
    test_pod,
    fixed_test_user,
    db_manager,
) -> None:
    """A JOB function, queued as a workflow node queues it, and started by its
    ``function.run`` item as the worker would start it."""
    del functions_on_this_machine
    pod_id = test_pod["id"]
    function_name, table_name = await _function_that_writes_a_record(
        authenticated_client, pod_id, "JOB"
    )

    async with SessionUnitOfWorkFactory(db_manager.session_factory)() as uow:
        dispatched = await FunctionControlAdapter(uow).execute_function(
            function_name,
            {"title": "from a workflow"},
            UUID(pod_id),
            UUID(fixed_test_user["id"]),
        )
    assert dispatched["status"] == "PENDING", dispatched

    registry = WorkRegistry()
    register_function_run_work(registry)
    await run_until_idle(
        db_manager.session_factory,
        registry=registry,
        classes=[WorkClass.AUTOMATION],
    )
    run = await wait_for_run_completion(
        authenticated_client,
        pod_id,
        function_name,
        str(dispatched["run_id"]),
        timeout_seconds=60,
    )

    assert run["status"] == "COMPLETED", run
    assert run["output_data"]["rendered"] == "from a workflow"
    assert await _titles(authenticated_client, pod_id, table_name) == [
        "from a workflow"
    ]


@pytest.mark.asyncio
async def test_a_revision_built_for_the_linux_sandbox_is_rebuilt_and_runs_here(
    functions_on_this_machine: Path,
    authenticated_client,
    test_pod,
    db_manager,
) -> None:
    """A pod imported from the cloud: its live revision was built for Linux.

    The call rebuilds it for this machine from its stored source and runs on
    the rebuilt revision, with nothing saved by anyone.
    """
    del functions_on_this_machine
    pod_id = test_pod["id"]
    function_name, table_name = await _function_that_writes_a_record(
        authenticated_client, pod_id, "API"
    )
    uow_factory = SessionUnitOfWorkFactory(db_manager.session_factory)
    async with uow_factory() as uow:
        function = await FunctionRepository(uow).get_by_name(
            UUID(pod_id), function_name
        )
    assert function is not None and function.id is not None
    store = RevisionRetargetStore(uow_factory)
    saved = await store.current_revision(function.id)
    assert saved is not None

    # The artifact the cloud would have built: same source, Linux wheels.
    code = _code(function_name, table_name)
    storage_factory = get_function_storage_factory()
    workspace_settings.function_runtime_target = "sandbox"
    try:
        linux = await FunctionArtifactBuilder(storage_factory).build(
            function_id=function.id, code=code, python_packages=_PACKAGES
        )
    finally:
        workspace_settings.function_runtime_target = "host"
    await storage_factory(function.id).write_file(linux.code_path, code)
    assert await store.replace_current_revision(
        function.id, stale_hash=saved[0], artifact=linux
    )

    run = await run_function(
        authenticated_client, pod_id, function_name, {"title": "rebuilt here"}
    )

    assert run["output_data"]["rendered"] == "rebuilt here"
    live = await store.current_revision(function.id)
    assert live is not None and live[0] != linux.revision_hash
    assert run["revision_hash"] == live[0]
