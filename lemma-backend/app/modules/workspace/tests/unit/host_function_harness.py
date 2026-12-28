"""A real host function runtime, started by the provider, against a stand-in
gateway. Shared by the unconfined unit test and the Seatbelt one.

The gateway is the backend's only part in a run once the runtime is invoked:
it serves the artifact. Standing it in keeps these tests to the provider, the
process and the profile, with no database.
"""

from __future__ import annotations

import asyncio
import contextlib
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from sandbox_runtime.function.runtime_models import MACOS_ARM64_RUNTIME_ABI

from app.modules.function.application.function_artifact_builder import (
    FunctionArtifactBuilder,
)
from app.modules.function.domain.entities import FunctionArtifactManifest
from app.modules.workspace.domain.host_functions import host_function_sandbox_id
from app.modules.workspace.domain.sandbox import SandboxKind
from app.modules.workspace.providers import naming
from app.modules.workspace.providers.base import ProviderCreateSpec, ProviderInstance
from app.modules.workspace.providers.host_function import HostFunctionProvider
from app.modules.workspace.providers.host_function_launch import (
    HostFunctionLaunchConfig,
)

JsonValue = str | int | bool | None | list[str] | dict[str, str]


@dataclass(frozen=True, slots=True)
class Artifact:
    revision_hash: str
    content: bytes


def build_artifact(
    code: str, workdir: Path, *, runtime_abi: str = MACOS_ARM64_RUNTIME_ABI
) -> Artifact:
    manifest = FunctionArtifactManifest(
        runtime_abi=runtime_abi,
        builder_digest="test",
        input_model="Input",
        output_model="Output",
        entrypoint="execute",
    )
    workdir.mkdir(parents=True, exist_ok=True)
    content, digest = FunctionArtifactBuilder._archive(workdir, code, manifest)
    return Artifact(revision_hash=f"sha256:{digest}", content=content)


@contextlib.asynccontextmanager
async def artifact_gateway(artifacts: dict[str, bytes]) -> AsyncIterator[str]:
    """Serve artifacts by revision hash, as the backend's gateway does."""

    async def artifact(request: Request) -> Response:
        content = artifacts.get(f"sha256:{request.path_params['digest']}")
        if content is None:
            return Response(status_code=404)
        return Response(content, media_type="application/zip")

    app = Starlette(
        routes=[
            Route(
                "/internal/function-runtime/functions/{function_id}/artifacts/"
                "sha256:{digest}",
                artifact,
            )
        ]
    )
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
    )
    task = asyncio.create_task(server.serve())
    try:
        while not server.started:
            if task.done():
                task.result()
            await asyncio.sleep(0.01)
        port = server.servers[0].sockets[0].getsockname()[1]
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await task


@dataclass(slots=True)
class StartedRuntime:
    provider: HostFunctionProvider
    instance: ProviderInstance
    sandbox_id: UUID
    root: Path

    async def invoke(
        self,
        *,
        gateway: str,
        artifact: Artifact,
        input_data: dict[str, JsonValue],
    ) -> dict[str, object]:
        deadline = datetime.now(timezone.utc) + timedelta(seconds=30)
        endpoint = await self.provider.reach_port(
            self.instance, port=8090, deadline_at=deadline
        )
        function_id = uuid4()
        async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
            response = await client.post(
                f"{endpoint.url}/functions/{function_id}/runs/{uuid4()}",
                headers={
                    **endpoint.headers,
                    "Authorization": "Bearer function-token",
                    "If-Match": f'"{artifact.revision_hash}"',
                    "X-Lemma-Gateway-Url": gateway,
                },
                json={
                    "protocol_version": 2,
                    "input": input_data,
                    "identity": {
                        "user_id": str(uuid4()),
                        "pod_id": str(uuid4()),
                        "function_id": str(function_id),
                        "function_name": "probe",
                    },
                    "lemma_base_url": gateway,
                    "deadline_at": deadline.isoformat(),
                },
            )
        assert response.status_code == 200, response.text
        return response.json()


def spec_for(sandbox_id: UUID, *, epoch: int) -> ProviderCreateSpec:
    """What the service asks the provider for: one epoch of a host function
    sandbox."""
    return ProviderCreateSpec(
        sandbox_id=sandbox_id,
        kind=SandboxKind.FUNCTION,
        epoch=epoch,
        name=naming.container_name(sandbox_id, SandboxKind.FUNCTION, epoch),
        image="host",
        profile_name="function-python-v1-host",
        profile_digest=f"sha256:{'2' * 64}",
        deadline_at=datetime.now(timezone.utc) + timedelta(seconds=60),
    )


@contextlib.asynccontextmanager
async def started_runtime(
    root: Path,
    *,
    confinement: Literal["seatbelt", "none"],
    python: Path | None = None,
    runtime_path: Path | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    observe: Callable[[str, UUID], Awaitable[None]] | None = None,
    gateway_ports: tuple[int, ...] = (),
    refused_ports: frozenset[int] | Callable[[], frozenset[int]] = frozenset(),
    ports_poll_seconds: float = 1.0,
) -> AsyncIterator[StartedRuntime]:
    provider = HostFunctionProvider(
        HostFunctionLaunchConfig(
            python=python or Path(sys.executable),
            runtime_path=runtime_path,
            root=root,
            confinement=confinement,
            gateway_ports=gateway_ports,
            refused_ports=(
                refused_ports if callable(refused_ports) else (lambda: refused_ports)
            ),
        ),
        transport=transport,
        observe=observe,
        ports_poll_seconds=ports_poll_seconds,
    )
    sandbox_id = host_function_sandbox_id(uuid4())
    deadline = datetime.now(timezone.utc) + timedelta(seconds=60)
    try:
        instance = await provider.create(spec_for(sandbox_id, epoch=1))
        await provider.wait_ready(
            instance, kind=SandboxKind.FUNCTION, deadline_at=deadline
        )
        yield StartedRuntime(
            provider=provider,
            instance=instance,
            sandbox_id=sandbox_id,
            root=root / sandbox_id.hex,
        )
    finally:
        await provider.close()


#: A function that reports what it could reach: a file outside its folder, a
#: write outside it, a write inside it, and the environment it was given.
PROBE_CODE = """# input_type_name: Input
# output_type_name: Output
# function_name: execute
import os
import pathlib

from pydantic import BaseModel


class Input(BaseModel):
    secret_path: str
    outside_path: str


class Output(BaseModel):
    read_outside: str
    wrote_outside: str
    wrote_home: str
    environment: list[str]


def _attempt(action) -> str:
    try:
        action()
    except PermissionError:
        return "denied"
    except OSError as exc:
        return f"error {exc.errno}"
    return "allowed"


async def execute(context, data: Input) -> Output:
    home = pathlib.Path(os.environ["HOME"]) / "note.txt"
    return Output(
        read_outside=_attempt(lambda: pathlib.Path(data.secret_path).read_text()),
        wrote_outside=_attempt(
            lambda: pathlib.Path(data.outside_path).write_text("x")
        ),
        wrote_home=_attempt(lambda: home.write_text("x")),
        environment=sorted(os.environ),
    )
"""


#: A function that sleeps as long as it is asked to: a run that is still going.
SLEEP_CODE = """# input_type_name: Input
# output_type_name: Output
# function_name: execute
import asyncio

from pydantic import BaseModel


class Input(BaseModel):
    seconds: int


class Output(BaseModel):
    slept: int


async def execute(context, data: Input) -> Output:
    await asyncio.sleep(data.seconds)
    return Output(slept=data.seconds)
"""


#: A function that runs until a file the test makes exists: a run the test
#: holds in flight for as long as it needs, and then lets finish.
WAIT_CODE = """# input_type_name: Input
# output_type_name: Output
# function_name: execute
import asyncio
import os

from pydantic import BaseModel


class Input(BaseModel):
    until: str


class Output(BaseModel):
    waited: bool


async def execute(context, data: Input) -> Output:
    while not os.path.exists(data.until):
        await asyncio.sleep(0.02)
    return Output(waited=True)
"""


#: A function that tries to move its pod's folder out of the way -- the first
#: step of putting a link to somewhere else in its place -- and writes inside
#: it, which it may.
REDIRECT_CODE = """# input_type_name: Input
# output_type_name: Output
# function_name: execute
import os
import pathlib

from pydantic import BaseModel


class Input(BaseModel):
    pass


class Output(BaseModel):
    moved_root: str
    wrote_in_root: str


def _attempt(action) -> str:
    try:
        action()
    except PermissionError:
        return "denied"
    except OSError as exc:
        return f"error {exc.errno}"
    return "allowed"


async def execute(context, data: Input) -> Output:
    root = pathlib.Path(os.environ["HOME"]).parent
    return Output(
        moved_root=_attempt(lambda: root.rename(root.with_name(root.name + "-x"))),
        wrote_in_root=_attempt(lambda: (root / "note.txt").write_text("x")),
    )
"""


#: A function that tries each loopback address it is given and reports what
#: happened: a function reaching the agent's browser, locald, or the person's
#: own servers on this Mac.
CONNECT_CODE = """# input_type_name: Input
# output_type_name: Output
# function_name: execute
import socket

from pydantic import BaseModel


class Input(BaseModel):
    targets: list[str]


class Output(BaseModel):
    reached: dict[str, str]


def _attempt(target: str) -> str:
    host, _, port = target.rpartition(":")
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family) as connection:
        connection.settimeout(3)
        try:
            connection.connect((host, int(port)))
        except PermissionError:
            return "denied"
        except OSError as exc:
            return f"error {exc.errno}"
    return "connected"


async def execute(context, data: Input) -> Output:
    return Output(reached={target: _attempt(target) for target in data.targets})
"""
