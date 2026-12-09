from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.modules.agent.infrastructure.tools.skills import skill_loader
from app.modules.agent.infrastructure.tools.skills.skill_loader import (
    list_workspace_skill_resources,
    list_workspace_skills,
    read_workspace_skill,
    read_workspace_skill_resource,
)
from app.modules.agent.infrastructure.tools.skills import (
    tools as skills_adapter,
)
from app.modules.agent.infrastructure.tools.skills.models import (
    SkillLookupRequest,
    SkillResourceSummary,
    SkillSummary,
)
from app.modules.agent.domain.context import ToolContext
from app.modules.datastore.domain.errors import DatastoreFileNotFoundError


@dataclass(frozen=True)
class _FakeFileEntity:
    path: str
    name: str
    kind: str

    @property
    def is_folder(self) -> bool:
        return self.kind == "FOLDER"

    @property
    def is_file(self) -> bool:
        return self.kind == "FILE"


class _FakeSkillFileService:
    def __init__(self, files: dict[str, bytes]):
        self.files = files
        self.list_contexts = []
        self.download_contexts = []
        folders = {"/skills"}
        for file_path in files:
            parts = file_path.strip("/").split("/")
            for index in range(1, len(parts)):
                folders.add(f"/{'/'.join(parts[:index])}")
        self.entities = {
            path: _FakeFileEntity(
                path=path, name=path.rsplit("/", 1)[-1], kind="FOLDER"
            )
            for path in folders
        }
        self.entities.update(
            {
                path: _FakeFileEntity(
                    path=path, name=path.rsplit("/", 1)[-1], kind="FILE"
                )
                for path in files
            }
        )

    async def list_files(
        self,
        *,
        pod_id,
        ctx=None,
        directory_path: str,
        limit: int,
        cursor: str | None,
    ):
        del pod_id, limit, cursor
        self.list_contexts.append(ctx)
        parent = directory_path.rstrip("/") or "/"
        children = [
            entity
            for entity in self.entities.values()
            if entity.path != parent and entity.path.rsplit("/", 1)[0] == parent
        ]
        children.sort(key=lambda item: (not item.is_folder, item.name))
        return children, None

    async def download_file_content_by_path(
        self,
        *,
        pod_id,
        path: str,
        ctx=None,
    ):
        del pod_id
        self.download_contexts.append(ctx)
        content = self.files.get(path)
        if content is None:
            raise DatastoreFileNotFoundError(f"File {path} not found")
        return self.entities[path], content


def _skill_md(name: str, description: str) -> bytes:
    return f"---\nname: {name}\ndescription: {description}\n---\n# {name}\n".encode()


@pytest.mark.asyncio
async def test_pod_skill_loader_lists_system_and_custom_skills_with_skill_md():
    service = _FakeSkillFileService(
        {
            "/skills/browser/SKILL.md": _skill_md("browser", "Browser skill"),
            "/skills/custom-skill/SKILL.md": _skill_md(
                "custom-skill", "Custom pod skill"
            ),
            "/skills/not-a-skill/README.md": b"# Missing skill file\n",
        }
    )

    skills = await list_workspace_skills(
        pod_id=uuid4(),
        user_id=uuid4(),
        file_service=service,
    )

    assert [item["name"] for item in skills] == ["browser", "custom-skill"]
    assert skills[1]["pod_path"] == "/skills/custom-skill/SKILL.md"
    assert skills[1]["pod_dir"] == "/skills/custom-skill"


@pytest.mark.asyncio
async def test_pod_skill_loader_reads_skill_content_and_resources():
    service = _FakeSkillFileService(
        {
            "/skills/custom-skill/SKILL.md": _skill_md(
                "custom-skill", "Custom pod skill"
            ),
            "/skills/custom-skill/scripts/setup.sh": b"echo setup\n",
            "/skills/custom-skill/references/example.md": b"# Example\n",
        }
    )
    pod_id = uuid4()
    user_id = uuid4()

    content = await read_workspace_skill(
        "custom-skill",
        pod_id=pod_id,
        user_id=user_id,
        file_service=service,
    )
    resources = await list_workspace_skill_resources(
        "custom-skill",
        pod_id=pod_id,
        user_id=user_id,
        file_service=service,
    )
    script = await read_workspace_skill_resource(
        "custom-skill",
        "scripts/setup.sh",
        pod_id=pod_id,
        user_id=user_id,
        file_service=service,
    )

    assert "name: custom-skill" in content
    assert resources == [
        {
            "path": "references/example.md",
            "pod_path": "/skills/custom-skill/references/example.md",
            "kind": "text",
            "executable": "false",
        },
        {
            "path": "scripts/setup.sh",
            "pod_path": "/skills/custom-skill/scripts/setup.sh",
            "kind": "script",
            "executable": "true",
        },
    ]
    assert script == "echo setup\n"


@pytest.mark.asyncio
async def test_system_widget_skill_exposes_versioned_starter_assets():
    resources = await list_workspace_skill_resources("lemma-widget")

    assert {item["path"] for item in resources} >= {
        "assets/widget-tokens-v1.css",
        "assets/widget-finding-v1.html",
        "assets/widget-table-v1.html",
        "assets/widget-record-v1.html",
        "assets/widget-trend-v1.html",
        "assets/widget-ranked-v1.html",
        "assets/widget-note-v1.html",
        "assets/widget-quick-v1.html",
    }
    example = await read_workspace_skill_resource(
        "lemma-widget", "assets/widget-finding-v1.html"
    )
    assert 'data-lemma-widget-version="1"' in example
    # Examples reach pod data through the page kit, not a loader of their own.
    assert "lemma.client()" in example
    assert "window.__LEMMA_CONFIG__" not in example
    # The preamble is served too: it is the reference for the tokens the page
    # supplies, and what a widget of its own design is written against.
    preamble = await read_workspace_skill_resource(
        "lemma-widget", "assets/widget-tokens-v1.css"
    )
    assert "--lemma-widget-on-accent" in preamble


@pytest.mark.asyncio
async def test_pod_skill_loader_passes_authz_context_for_datastore_service(
    monkeypatch: pytest.MonkeyPatch,
):
    authz_ctx = object()

    class _FakeAuthorizationDataService:
        def __init__(self, session):
            self.session = session

        async def build_user_context(self, *, user_id, pod_id):
            del user_id, pod_id
            return authz_ctx

    service = _FakeSkillFileService(
        {
            "/skills/custom-skill/SKILL.md": _skill_md(
                "custom-skill", "Custom pod skill"
            ),
        }
    )
    service.file_repository = SimpleNamespace(session=object())
    monkeypatch.setattr(
        skill_loader,
        "AuthorizationDataService",
        _FakeAuthorizationDataService,
    )

    skills = await list_workspace_skills(
        pod_id=uuid4(),
        user_id=uuid4(),
        file_service=service,
    )

    assert [item["name"] for item in skills] == ["custom-skill"]
    assert service.list_contexts == [authz_ctx]
    assert service.download_contexts == [authz_ctx]


@pytest.mark.asyncio
async def test_load_skill_appends_local_workspace_override(
    monkeypatch: pytest.MonkeyPatch,
):
    async def fake_read_workspace_skill(name, *, pod_id, user_id):
        del pod_id, user_id
        return f"# {name}\nRun `lemma pods create demo`.\n"

    monkeypatch.setattr(
        skills_adapter,
        "read_workspace_skill",
        fake_read_workspace_skill,
    )
    ctx = ToolContext(
        user_id=uuid4(),
        pod_id=uuid4(),
        conversation_id=uuid4(),
    )

    result = await skills_adapter.load_skill(
        ctx,
        SkillLookupRequest(name="lemma-builder"),
    )

    assert result.success is True
    assert result.content is not None
    assert "Run `lemma pods create demo`." in result.content
    assert "Local Lemma Workspace Override" in result.content
    assert "run CLI examples through `lemma_exec_command`" in result.content


@pytest.mark.parametrize(
    ("in_process", "native", "on_host", "names", "never"),
    [
        # A coding agent over MCP whose commands run in the sandbox.
        (False, False, False, "`lemma_exec_command`", "`exec_command`, which"),
        # A coding agent on the Mac with host execution on: Lemma withheld its
        # command tools, so the skill must not send it to them.
        (False, True, False, "`lemma_browser`", "through `lemma_exec_command`"),
        # The in-process harness, whose tool is `exec_command`.
        (True, False, False, "through `exec_command`", "lemma_exec_command"),
        # The in-process harness whose commands run on the Mac.
        (True, False, True, "the `browser` tool", "lemma_exec_command"),
    ],
)
def test_the_skill_override_names_the_tools_this_run_has(
    in_process: bool, native: bool, on_host: bool, names: str, never: str
) -> None:
    from app.modules.workspace.contracts.host_execution import HostWorkspace

    deps = ToolContext(
        user_id=uuid4(),
        pod_id=uuid4(),
        conversation_id=uuid4(),
        supports_pause_signal=in_process,
        host_runs_native_commands=native,
        host_workspace=(
            HostWorkspace(sandbox_id=uuid4(), root="/Users/me/lemma/c/x")
            if on_host
            else None
        ),
    )

    override = skills_adapter.skill_runtime_override(deps)

    assert override in skills_adapter.SKILL_RUNTIME_OVERRIDES
    assert skills_adapter.LOCAL_WORKSPACE_SKILL_OVERRIDE_MARKER in override
    assert names in override
    assert never not in override


@pytest.mark.parametrize(
    ("in_process", "native", "on_host", "browser_in_vm", "vm_off", "names", "never"),
    [
        # On the Mac with the Mac's browser: screenshots by relative path.
        (False, True, False, False, False, "relative path", "/home/user/"),
        (True, False, True, False, False, "relative path", "/home/user/"),
        # The browser in the Linux sandbox: its home is where they go.
        (True, False, True, True, False, "/home/user/", "relative path"),
        # No Lemma machine at all: neither harness is sent to a command tool.
        (True, False, False, False, True, "no `exec_command`", "through `exec"),
        (
            False,
            False,
            False,
            False,
            True,
            "no\n`lemma_exec_command`",
            "through `lemma",
        ),
    ],
)
def test_the_skill_override_follows_the_browser_and_the_linux_sandbox(
    in_process: bool,
    native: bool,
    on_host: bool,
    browser_in_vm: bool,
    vm_off: bool,
    names: str,
    never: str,
    monkeypatch,
) -> None:
    from app.modules.workspace.config import workspace_settings
    from app.modules.workspace.contracts.host_execution import HostWorkspace

    monkeypatch.setattr(
        workspace_settings, "browser_in_linux_sandbox", bool(browser_in_vm)
    )
    monkeypatch.setattr(workspace_settings, "provider", "lemma_local")
    monkeypatch.setattr(workspace_settings, "local_vm_enabled", bool(not vm_off))
    deps = ToolContext(
        user_id=uuid4(),
        pod_id=uuid4(),
        conversation_id=uuid4(),
        supports_pause_signal=in_process,
        host_runs_native_commands=native,
        host_workspace=(
            HostWorkspace(sandbox_id=uuid4(), root="/Users/me/lemma/c/x")
            if on_host
            else None
        ),
    )

    override = skills_adapter.skill_runtime_override(deps)

    assert override in skills_adapter.SKILL_RUNTIME_OVERRIDES
    assert names in override
    assert never not in override


@pytest.mark.asyncio
async def test_skill_download_releases_uow_before_storage_read():
    order: list[str] = []

    class _UoW:
        async def commit(self):
            order.append("commit")

    class _TwoPhaseFileService:
        file_repository = SimpleNamespace(uow=_UoW())

        async def resolve_readable_file(self, pod_id, path, ctx):
            del pod_id, path, ctx
            order.append("resolve")
            return object()

        async def read_file_content(self, entity):
            del entity
            order.append("read")
            return b"content"

    content = await skill_loader._download_text_file(
        _TwoPhaseFileService(),
        pod_id=uuid4(),
        user_id=uuid4(),
        path="/skills/example/SKILL.md",
        ctx=object(),  # type: ignore[arg-type]
    )

    assert content == "content"
    assert order == ["resolve", "commit", "read"]


_SANDBOX_IMAGES = Path(__file__).resolve().parents[5] / "sandbox-images"
_WORKSPACE_IMAGE_SOURCES = (
    _SANDBOX_IMAGES / "Dockerfile.workspace",
    _SANDBOX_IMAGES / "templates" / "e2b" / "build_templates.py",
)


@pytest.mark.asyncio
async def test_skill_resources_advertise_a_readable_path_not_a_container_path():
    """The advertised path must be one the agent can actually read.

    Resources used to carry `workspace_path`, which reads as "a path in the
    workspace container" — so an agent ran `cat /skills/<skill>/references/<f>.md`
    (empty), then `ls` (no such directory), then `find /` across the container
    before finding the real copies under /opt and /home/user. `/skills` is a pod
    file path; the tool is what resolves it.
    """
    name = "lemma-artifact-author"

    resources = await list_workspace_skill_resources(name)

    assert resources
    for item in resources:
        assert set(item) == {"path", "pod_path", "kind", "executable"}
        assert item["pod_path"] == f"/skills/{name}/{item['path']}"
        # The advertised route reads it; the advertised path is not a filesystem
        # path and is never presented as one.
        assert await read_workspace_skill_resource(name, item["path"])


def test_skill_output_never_advertises_a_workspace_filesystem_path():
    fields = {**SkillSummary.model_fields, **SkillResourceSummary.model_fields}

    assert "workspace_path" not in fields
    assert "workspace_dir" not in fields

    for field_name in ("pod_path", "pod_dir"):
        description = fields[field_name].description or ""
        assert "not a path on your machine" in description
        assert "load_skill" in description


@pytest.mark.parametrize("source", _WORKSPACE_IMAGE_SOURCES, ids=lambda p: p.name)
def test_workspace_image_creates_no_skills_directory(source: Path):
    """The claim the field descriptions make, checked against the images.

    Both workspace builds put the shipped skills inside the installed
    `lemma_cli` package; neither creates `/skills`. If one
    ever mounts or symlinks it, this fails — and `pod_path` should go back to
    advertising a real container path.
    """
    offenders = [
        line
        for line in source.read_text(encoding="utf-8").splitlines()
        if "/skills" in line.replace("lemma-skills", "").replace("lemma_cli/skills", "")
    ]

    assert offenders == []


@pytest.mark.asyncio
async def test_system_skills_follow_lemma_skills_root_without_a_pod(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """A packaged install has no source checkout to walk up to.

    Its skills sit wherever LEMMA_SKILLS_ROOT says, and the pod-less fallback
    used to ignore that and raise instead of listing them.
    """
    skills_root = tmp_path / "packaged-skills"
    (skills_root / "packaged-skill").mkdir(parents=True)
    (skills_root / "packaged-skill" / "SKILL.md").write_text(
        "---\nname: packaged-skill\ndescription: Shipped beside the binary.\n---\n\nBody.\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("LEMMA_SKILLS_ROOT", str(skills_root))
    skill_loader._build_system_skill_catalog.cache_clear()
    try:
        skills = await list_workspace_skills()
        content = await read_workspace_skill("packaged-skill")
    finally:
        skill_loader._build_system_skill_catalog.cache_clear()

    assert [skill["name"] for skill in skills] == ["packaged-skill"]
    assert "Body." in content


def test_missing_lemma_skills_root_is_reported_not_guessed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setenv("LEMMA_SKILLS_ROOT", str(tmp_path / "absent"))

    with pytest.raises(RuntimeError, match="Skills directory not found"):
        skill_loader._skills_root()
