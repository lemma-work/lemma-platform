from __future__ import annotations

import io
import json
import subprocess
import shutil
import tempfile
import functools
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, ParamSpec, Protocol, cast
from uuid import UUID
from zipfile import ZIP_DEFLATED, ZipFile

# The pure bundle-format vocabulary (constants, JSONC parsing, table diffing,
# portable variables, payload normalization) lives in the shared
# lemma-pod-bundle package so the backend can consume the same format. The
# names are re-bound here — including the underscore-private ones — so every
# existing `lemma_cli.cli_app.pod_bundle.<name>` reference keeps working.
#
# The `X as X` spellings are the explicit re-export form: those names exist for
# importers of this module and are not used in the body, so without it they read
# as dead imports and `make lint` fails on the whole file.
from lemma_pod_bundle.installs import OWNED_PART_KINDS, PART_ORIGINS, bundle_key
from lemma_pod_bundle.workflow_schedules import schedules_sharing_a_global_workflow
from lemma_pod_bundle.diff import (
    TableDiff as TableDiff,
    _is_system_table_column as _is_system_table_column,
    _normalize_column_for_diff as _normalize_column_for_diff,
    _order_table_dirs_by_dependency,
    _table_fk_dependencies as _table_fk_dependencies,
    diff_table_columns,
)
from lemma_pod_bundle.jsonc import (
    _strip_trailing_commas as _strip_trailing_commas,
    loads_jsonc as loads_jsonc,
    strip_jsonc as strip_jsonc,
)
from lemma_pod_bundle.layout import (
    APP_MANIFEST_ALIAS as APP_MANIFEST_ALIAS,
    EXPORTABLE_RESOURCE_DIRS,
    extract_large_text,
    normalize_file_folders,
    FILES_MANIFEST,
    FORMAT_VERSION as FORMAT_VERSION,
    FORMAT_VERSION_WITHOUT_CONNECTORS as FORMAT_VERSION_WITHOUT_CONNECTORS,
    JSON_FILE_REF_KEY as JSON_FILE_REF_KEY,
    POD_MEMBER_TOKEN,
    RESOURCE_DIR_ALIASES as RESOURCE_DIR_ALIASES,
    RESOURCE_DIRS,
    SYSTEM_TABLE_COLUMNS as SYSTEM_TABLE_COLUMNS,
    TABLE_DATA_FILE,
    _TABLE_DATA_CANDIDATES,
    _bundle_folder_keys,
    _file_path_key,
    _json_dump as _json_dump,
    _looks_like_single_resource_dir,
    _parse_function_headers as _parse_function_headers,
    _read_export_contents,
    _read_json,
    _record_export_contents,
    _resolve_file_refs as _resolve_file_refs,
    _resource_manifest_path,
    check_format_version,
    _sanitize_resource_name,
    _write_json,
    bundle_format_version,
    load_resource_payload,
    normalize_resource_dir_name,
)
from lemma_pod_bundle.normalize import (
    _AGENT_CLEARABLE_SCHEMA_FIELDS,
    BundleValidationIssue,
    _attach_permissions_payload,
    _declared_reserved_columns,
    _normalize_agent_payload,
    _normalize_app_payload,
    _normalize_function_payload,
    _normalize_machine_payload,
    _normalize_pod_payload,
    _normalize_resource_permissions_payload as _normalize_resource_permissions_payload,
    _normalize_schedule_payload,
    _normalize_surface_payload,
    _normalize_table_payload,
    _normalize_workflow_payload,
    _sanitize_agent_payload_for_import,
    _sanitize_app_payload_for_import,
    _sanitize_function_payload_for_import,
    _sanitize_schedule_payload_for_import,
    _sanitize_table_payload_for_import,
    _split_resource_permissions_payload,
    _strip_keys,
    _surface_name_from_payload,
    _surface_platform_from_payload,
    _validate_function_payload,
    _validate_machine_payload,
    outsider_access_notes,
    referenced_connector_slugs,
    reserved_column_message,
    reserved_column_refusal,
    seed_strip_columns,
)
from lemma_pod_bundle.portability import (
    _MEMBER_REF_FIELDS as _MEMBER_REF_FIELDS,
    _PLACEHOLDER_RE,
    _extract_portable_variables,
    _placeholder,
    _slug_var_name as _slug_var_name,
    _strip_unresolved_placeholders,
    _tokenize_ref_fields as _tokenize_ref_fields,
)
from lemma_pod_bundle.apply_fields import (
    GRANT_HOLDER_DIRS,
    SCHEDULE_APPLY_FIELDS,
    SURFACE_APPLY_FIELDS,
    is_past_one_time_schedule,
    names_an_account,
    surface_app_names,
    surface_without_outsider_access,
    surface_without_unready_apps,
    without_time_schedule_filter,
)

from lemma_sdk import Lemma

from .pod_bundle_home_app import bundle_home_app, carry_home_app, plan_home_app
from .pod_bundle_outcome import bundle_outcome, carry_outcome, plan_outcome
from .pod_bundle_installs import (
    ConfirmRemoval,
    config_overwrite_note,
    manifest_version,
    origin_of,
    preview_dropped_parts,
    edited_parts,
    overwrite_note,
    previous_install,
    record_install,
    record_unfinished_import,
    recorded_origins,
    remove_dropped_parts,
)
from .pod_bundle_machines import check_machines_against_policy
from .pod_bundle_connectors import (
    declare_pod_connectors,
    export_pod_connectors,
    left_out,
    plan_pod_connectors,
)
from lemma_sdk.errors import LemmaAPIError
from lemma_sdk.openapi_client.models.add_column_request import AddColumnRequest
from lemma_sdk.openapi_client.models.agent_permissions_replace_request import (
    AgentPermissionsReplaceRequest,
)
from lemma_sdk.openapi_client.models.update import Update
from lemma_sdk.openapi_client.models.create_agent_request import CreateAgentRequest
from lemma_sdk.openapi_client.models.create_app_request import CreateAppRequest
from lemma_sdk.openapi_client.models.create_function_request import (
    CreateFunctionRequest,
)
from lemma_sdk.openapi_client.models.create_schedule_request import (
    CreateScheduleRequest,
)
from lemma_sdk.openapi_client.models.create_table_request import CreateTableRequest
from lemma_sdk.openapi_client.models.function_permissions_replace_request import (
    FunctionPermissionsReplaceRequest,
)
from lemma_sdk.openapi_client.models.pod_update_request import PodUpdateRequest
from lemma_sdk.openapi_client.models.update_agent_request import UpdateAgentRequest
from lemma_sdk.openapi_client.models.update_app_request import UpdateAppRequest
from lemma_sdk.openapi_client.models.update_function_request import (
    UpdateFunctionRequest,
)
from lemma_sdk.openapi_client.models.update_schedule_request import (
    UpdateScheduleRequest,
)
from lemma_sdk.openapi_client.models.update_table_request import UpdateTableRequest
from lemma_sdk.openapi_client.models.workflow_create_request import (
    WorkflowCreateRequest,
)
from lemma_sdk.openapi_client.models.workflow_update_request import (
    WorkflowUpdateRequest,
)
from ..cli_core.io import list_items, to_plain
from ..cli_core.payload import build_request
from ..cli_core.state import err_console as console
from .app_bundle import classify_app_source, deploy_app_bundle
from .enums import SURFACE_PLATFORMS, canonical_columns
from lemma_pod_bundle.limits import (
    MAX_APP_BYTES,
    MAX_APPS_TOTAL_BYTES,
    MAX_DATA_TOTAL_BYTES,
    MAX_ITEM_BYTES,
    MAX_RECORDS_PER_TABLE,
    MAX_RECORDS_TOTAL,
)
from .record_io import (
    fetch_records_capped,
    read_record_rows,
    write_export_rows,
)

# Mirrors the backend's DESTRUCTIVE_ACTIONS (app/core/authorization/delegation.py):
# workloads may only perform these with an explicit grant (standing authority)
# or a per-conversation user approval. A bundle granting one is legitimate but
# worth surfacing at import time. (The bundle-format constants and TableDiff /
# BundleValidationIssue types live in the shared lemma_pod_bundle package and are
# imported above; only this advisory list is CLI-local.)
DESTRUCTIVE_PERMISSION_IDS = frozenset(
    {
        "pod.delete",
        "pod.role.manage",
        "pod.member.manage",
        "datastore.table.delete",
        "datastore.record.delete",
        "folder.delete",
        "function.delete",
        "agent.delete",
        "workflow.delete",
        "app.delete",
        "schedule.delete",
    }
)


class _RowBudget:
    """Per-table + running-total row cap for seed data — the same numbers the
    server enforces (``lemma_pod_bundle.limits``), so CLI and API bundles are
    bounded identically."""

    def __init__(self) -> None:
        self.remaining = MAX_RECORDS_TOTAL

    def table_cap(self) -> int:
        return max(0, min(MAX_RECORDS_PER_TABLE, self.remaining))

    def consume(self, rows: int) -> None:
        self.remaining -= max(0, rows)


class _ByteBudget:
    """Per-item + running-total byte cap. ``allow`` warns + returns False for an
    oversized/over-budget item, else reserves its bytes."""

    def __init__(self, *, per_item: int, total: int, warnings: list[str]) -> None:
        self.per_item = per_item
        self.remaining = total
        self.warnings = warnings

    def allow(self, *, name: str, size: int) -> bool:
        if size > self.per_item:
            self.warnings.append(
                f"'{name}' skipped: {size} bytes exceeds the per-item limit "
                f"({self.per_item} bytes)"
            )
            return False
        if size > self.remaining:
            self.warnings.append(f"'{name}' skipped: export size budget reached")
            return False
        self.remaining -= size
        return True


def _progress_start(resource_type: str, resource_name: str, action: str) -> None:
    console.print(f"[cyan]{resource_type}[/cyan] {action} {resource_name}")


def _progress_done(resource_type: str, resource_name: str, action: str) -> None:
    console.print(f"[green]{resource_type}[/green] {action} {resource_name}")


def _run_command(
    command: list[str],
    *,
    cwd: Path,
    stream_output: bool,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    if stream_output:
        return subprocess.run(command, cwd=cwd, check=True, text=True, env=env)
    return subprocess.run(
        command, cwd=cwd, check=True, text=True, capture_output=True, env=env
    )


def _detect_package_manager(source_dir: Path) -> str:
    if (source_dir / "pnpm-lock.yaml").exists():
        return "pnpm"
    if (source_dir / "yarn.lock").exists():
        return "yarn"
    return "npm"


def _install_command_for_package_manager(
    source_dir: Path, package_manager: str
) -> list[str]:
    if package_manager == "npm":
        if (source_dir / "package-lock.json").exists():
            return ["npm", "ci"]
        return ["npm", "install"]
    if package_manager == "pnpm":
        return (
            ["pnpm", "install", "--frozen-lockfile"]
            if (source_dir / "pnpm-lock.yaml").exists()
            else ["pnpm", "install"]
        )
    if package_manager == "yarn":
        return (
            ["yarn", "install", "--frozen-lockfile"]
            if (source_dir / "yarn.lock").exists()
            else ["yarn", "install"]
        )
    raise ValueError(f"Unsupported package manager: {package_manager}")


def _archive_dist_directory(dist_dir: Path, archive_path: Path) -> Path:
    with ZipFile(archive_path, "w", compression=ZIP_DEFLATED) as archive:
        for path in dist_dir.rglob("*"):
            if path.is_file():
                archive.write(path, arcname=path.relative_to(dist_dir).as_posix())
    return archive_path


def _build_app_bundle(
    resource_dir: Path,
    *,
    stream_output: bool,
) -> Path:
    source_dir = resource_dir / "source"
    dist_file = resource_dir / "dist.zip"
    if not source_dir.exists():
        html_file = resource_dir / "html.html"
        if html_file.exists():
            # html.html is the source of truth for a no-build app, so always
            # (re)build dist.zip from it. Returning a pre-existing dist.zip here
            # would shadow edits to html.html: a prior import writes dist.zip into
            # this dir, so "import → edit html.html → re-import" otherwise
            # re-uploads the STALE dist and the served app never changes.
            with ZipFile(dist_file, "w", compression=ZIP_DEFLATED) as archive:
                archive.writestr("index.html", html_file.read_text(encoding="utf-8"))
            return dist_file
        if dist_file.exists():
            return dist_file
        raise ValueError(
            f"App bundle is missing both source/ and dist.zip in {resource_dir}"
        )

    package_json = source_dir / "package.json"
    if not package_json.exists():
        raise ValueError(f"App source is missing package.json: {package_json}")

    package_manager = _detect_package_manager(source_dir)
    install_command = _install_command_for_package_manager(source_dir, package_manager)

    console.print(
        f"[cyan]app[/cyan] building {resource_dir.name}: {' '.join(install_command)}"
    )
    try:
        _run_command(install_command, cwd=source_dir, stream_output=stream_output)
    except subprocess.CalledProcessError as exc:
        details = exc.stderr or exc.stdout or str(exc)
        raise ValueError(
            f"{' '.join(install_command)} failed for app {resource_dir.name}: {details}"
        ) from exc

    build_command = [package_manager, "run", "build"]
    console.print(
        f"[cyan]app[/cyan] building {resource_dir.name}: {' '.join(build_command)}"
    )
    try:
        _run_command(build_command, cwd=source_dir, stream_output=stream_output)
    except subprocess.CalledProcessError as exc:
        details = exc.stderr or exc.stdout or str(exc)
        raise ValueError(
            f"{' '.join(build_command)} failed for app {resource_dir.name}: {details}"
        ) from exc

    dist_dir = source_dir / "dist"
    if not (dist_dir / "index.html").exists():
        raise ValueError(
            f"App build did not produce dist/index.html for {resource_dir.name}"
        )

    _archive_dist_directory(dist_dir, dist_file)
    console.print(
        f"[green]app[/green] built {resource_dir.name}: wrote dist.zip from source/dist/"
    )
    return dist_file


def _ensure_clean_dir(path: Path, *, force: bool) -> None:
    if path.exists():
        if not force:
            raise ValueError(f"Output directory already exists: {path}")
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def _ensure_resource_dirs(root: Path) -> None:
    for resource_dir in RESOURCE_DIRS:
        (root / resource_dir).mkdir(parents=True, exist_ok=True)


def _prepare_agent_update_payload(
    payload: dict[str, Any],
    _existing: dict[str, Any] | None,
) -> dict[str, Any]:
    update = _strip_keys(payload, {"name"})
    for field in _AGENT_CLEARABLE_SCHEMA_FIELDS:
        update.setdefault(field, None)
    return update


def _export_table_data(
    pod_sdk: Any,
    table_name: str,
    resource_dir: Path,
    *,
    row_budget: _RowBudget,
    data_budget: _ByteBudget,
    warnings: list[str],
) -> None:
    """Dump a table's rows to ``data.csv`` under the shared row + byte budgets
    (skipped when empty, over budget, or the row total is spent). Warns on any
    truncation so the caller knows rows were dropped."""
    cap = row_budget.table_cap()
    if cap <= 0:
        warnings.append(
            f"table '{table_name}' seed data omitted: export record budget reached"
        )
        return
    rows = fetch_records_capped(pod_sdk, table_name, cap)
    if not rows:
        return
    dest = resource_dir / TABLE_DATA_FILE
    write_export_rows(dest, rows, "csv")
    size = dest.stat().st_size
    if not data_budget.allow(name=f"tables/{table_name}/data.csv", size=size):
        # Over the per-item or shared data budget → don't ship it.
        dest.unlink(missing_ok=True)
        return
    row_budget.consume(len(rows))
    if len(rows) >= cap:
        warnings.append(
            f"table '{table_name}': exported the first {len(rows)} rows (cap); "
            f"any beyond that were skipped."
        )


def _has_seed_data(resource_dir: Path) -> bool:
    """True when a table dir carries a `data.{csv,jsonl,json}` file to seed from."""
    return any((resource_dir / name).is_file() for name in _TABLE_DATA_CANDIDATES)


def _rows_typed_by_schema(
    rows: list[dict[str, Any]], resource_dir: Path
) -> list[dict[str, Any]]:
    """Re-read CSV cells as the columns they are going into.

    CSV has no types, so the reader guesses from the text -- and a TEXT column
    holding "2026" arrives as an int, which Postgres rejects outright:
    `invalid input for query argument $13: 2026 (expected str, got int)`. The
    export is not wrong and the CSV is not wrong; the guess is. A year, a
    postcode, an ISBN, a version, an account number: every one of them is text
    that looks like a number, and any of them stops a pod from being imported.

    The declared type is right there in the table's own JSON, next to the data
    file, so use it. Only the columns the table declares are touched, and only
    where the guess disagrees; anything unrecognised is left exactly as read.
    """
    schema_files = [
        path for path in resource_dir.glob("*.json") if path.stem == resource_dir.name
    ]
    if not schema_files:
        return rows
    try:
        columns = json.loads(schema_files[0].read_text(encoding="utf-8")).get("columns")
    except OSError, json.JSONDecodeError:
        return rows
    if not isinstance(columns, list):
        return rows
    declared = {
        str(column.get("name")): str(column.get("type") or "").upper()
        for column in columns
        if isinstance(column, dict) and column.get("name")
    }
    # Types whose values are carried as strings. A number that reached a TEXT
    # column is the guess misfiring, so put it back the way the CSV spelled it.
    textual = {"TEXT", "ENUM", "UUID", "FILE_PATH", "DATE", "DATETIME", "TIME"}
    retyped: list[dict[str, Any]] = []
    for row in rows:
        fixed = dict(row)
        for key, value in row.items():
            if declared.get(key) in textual and isinstance(value, (int, float)):
                fixed[key] = str(value)
        retyped.append(fixed)
    return retyped


def _bundled_table_columns(table_name: str, resource_dir: Path) -> list[Any]:
    """The columns the bundle's own table manifest declares; none when it does
    not load (the manifest pass reports that)."""
    try:
        payload = load_resource_payload(resource_dir, table_name)
    except OSError, ValueError:
        return []
    columns = payload.get("columns") if isinstance(payload, dict) else None
    return columns if isinstance(columns, list) else []


def _import_table_data(pod_sdk: Any, table_name: str, resource_dir: Path) -> int:
    """Seed a table from a bundled ``data.{csv,jsonl,json}`` file via bulk create.
    Returns the number of rows sent (0 when there is no data file)."""
    data_file = next(
        (
            resource_dir / name
            for name in _TABLE_DATA_CANDIDATES
            if (resource_dir / name).is_file()
        ),
        None,
    )
    if data_file is None:
        return 0
    strip = seed_strip_columns(_bundled_table_columns(table_name, resource_dir))
    rows = [
        {key: value for key, value in row.items() if key not in strip}
        for row in read_record_rows(data_file, None)
    ]
    if data_file.suffix.lower() == ".csv":
        rows = _rows_typed_by_schema(rows, resource_dir)
    if not rows:
        return 0
    # Upsert so re-importing an edited data.csv updates existing rows (matched on
    # the table's primary key) instead of failing — idempotent re-seeding.
    pod_sdk.records.bulk_create(table_name, rows, upsert=True, intent="import")
    return len(rows)


def _surface_upsert_body(payload: dict[str, Any]) -> dict[str, Any]:
    return {key: payload[key] for key in SURFACE_APPLY_FIELDS if key in payload}


def _app_payload_with_unique_public_slug(
    payload: dict[str, Any],
    *,
    pod_id: str,
    app_name: str,
) -> dict[str, Any]:
    base_slug = str(payload.get("public_slug") or app_name).strip().strip("-")
    suffix = "".join(ch for ch in pod_id.lower() if ch.isalnum())[:8]
    unique_slug = f"{base_slug}-{suffix}" if base_slug else suffix
    next_payload = dict(payload)
    next_payload["public_slug"] = unique_slug
    return next_payload


def _build_variable_applier(
    client: Lemma,
    pod_sdk: Any,
    *,
    source_dir: Path,
    var_overrides: dict[str, str] | None,
    member_override: str | None,
):
    """Return ``apply(payload) -> payload`` that resolves the bundle's ``${name}``
    variables (and the legacy ``$POD_MEMBER`` token) and drops any that stay
    unresolved. ``pod_member`` variables default to the importing user; any
    other with a recorded ``default`` (an app slug) to that default, as the
    server's import reads it, unless ``--var`` names another.

    An ``account`` variable is deprecated: surfaces and schedules name the pod
    connector they run through by slug, and the importing pod's connector
    decides the account. A bundle exported before that still imports, as the
    server's importer takes it: the variable is an optional free one, resolved
    only by ``--var`` (never by a recorded default -- that is the exporting
    org's account), and a schedule given one listens through the pod connector
    serving it (see ``_deprecated_schedule_account``).
    """
    from .scaffold import substitute_placeholders

    pod_path = source_dir / "pod.json"
    declared = (
        (_read_json(pod_path).get("variables") or {}) if pod_path.is_file() else {}
    )
    accounts = sorted(
        name
        for name, spec in declared.items()
        if str((spec or {}).get("type") or "").lower() == "account"
    )
    if accounts:
        console.print(
            f"[yellow]warning[/yellow] variable(s) {', '.join(accounts)} ask for "
            "a connected account, which is deprecated: bundles name the pod "
            "connector a resource runs through. Pass --var NAME=<account id> to "
            "use the pod connector serving that account, or leave it out and "
            "choose the connector after import; re-export to drop the variable."
        )
    overrides = dict(var_overrides or {})
    unknown = sorted(set(overrides) - set(declared))
    if unknown:
        raise ValueError(
            f"Unknown --var name(s): {', '.join(unknown)}. "
            f"This bundle declares: {', '.join(sorted(declared)) or '(none)'}."
        )
    member_cache: list[str] = []

    def member_default() -> str:
        if not member_cache:
            member_cache.append(
                _resolve_import_pod_member_id(client, pod_sdk, member_override)
            )
        return member_cache[0]

    def apply(
        payload: dict[str, Any], *, strip_unresolved: bool = True
    ) -> dict[str, Any]:
        """Substitute every resolvable placeholder.

        ``strip_unresolved`` drops the fields still holding a ``${...}`` token so
        a literal placeholder never reaches the API — right for a resource body,
        wrong for a grant, where dropping the ``resource_name`` key would turn an
        unresolved name into a confusing "grants must reference resources by
        resource_name" failure instead of a skipped grant. Grants therefore ask
        for the un-stripped form and decide for themselves (see
        ``_resolve_grant_permissions``).
        """
        serialized = json.dumps(payload)
        replacements: dict[str, str] = {}
        if POD_MEMBER_TOKEN in serialized:
            replacements[POD_MEMBER_TOKEN] = member_default()
        for name, spec in declared.items():
            token = _placeholder(name)
            if token not in serialized:
                continue
            vtype = str((spec or {}).get("type") or "")
            default = (spec or {}).get("default")
            if name in overrides:
                replacements[token] = overrides[name]
            elif vtype in ("pod_member", "member"):
                replacements[token] = member_default()
            elif default is not None and vtype.lower() != "account":
                # The bundle's own default, as the server's import reads it
                # (`plan_variables`): an app slug otherwise fell back to the
                # app's name. Never an account's: that is the exporting org's.
                replacements[token] = str(default)
        if replacements:
            payload = cast(
                "dict[str, Any]", substitute_placeholders(payload, replacements)
            )
        return _strip_unresolved_placeholders(payload) if strip_unresolved else payload

    return apply


def _resolve_grant_permissions(
    apply_variables: Any,
    permissions_payload: dict[str, Any] | None,
    *,
    kind: str,
    name: str,
    left_out: frozenset[str] = frozenset(),
) -> dict[str, Any] | None:
    """Resolve a resource's grants for the target pod.

    Three things happen here, all of which used to be missing:

    * ``${var}`` placeholders resolve (grants never saw the variable applier at
      all, because it was built after the agent/function loops).
    * A grant whose resource name stayed an unresolved ``${var}`` is DROPPED
      with a warning. Sending it would 400 the whole permissions pass — at the
      very end of an import that has already written everything else.
    """
    if permissions_payload is None:
        return None
    resolved = apply_variables(permissions_payload, strip_unresolved=False)
    kept: list[Any] = []
    dropped: list[str] = []
    for grant in resolved.get("grants") or []:
        if not isinstance(grant, dict):
            kept.append(grant)
            continue
        resource_name = grant.get("resource_name")
        if isinstance(resource_name, str) and _PLACEHOLDER_RE.fullmatch(resource_name):
            dropped.append(f"{grant.get('resource_type')} {resource_name}")
            continue
        if str(grant.get("resource_type")).lower() == "connector" and (
            resource_name in left_out
        ):
            console.print(
                f"[yellow]warning[/yellow] {kind} '{name}': dropped its grant on "
                f"connector '{resource_name}', which this import left out."
            )
            continue
        kept.append(grant)
    if dropped:
        console.print(
            f"[yellow]warning[/yellow] {kind} '{name}': dropped "
            f"{len(dropped)} grant(s) whose variable was not supplied "
            f"({', '.join(dropped)})."
        )
    return {"grants": kept}


def _collapse_single_file_app_source(resource_dir: Path) -> None:
    """Rewrite a one-file `source/index.html` app back to `html.html`.

    A no-build app uploads the same archive as source and dist, so its source
    comes back as a lone `index.html`. `html.html` is the form the author wrote
    and the form the docs describe, and it survives a re-export unchanged — a
    round trip should hand back the file you edit, not a directory pretending
    to be a project.
    """
    source_dir = resource_dir / "source"
    files = [path for path in source_dir.rglob("*") if path.is_file()]
    if len(files) != 1 or files[0].name != "index.html":
        return
    (resource_dir / "html.html").write_text(
        files[0].read_text(encoding="utf-8"), encoding="utf-8"
    )
    shutil.rmtree(source_dir)


def _download_app_assets(
    client: Lemma,
    pod_id: str,
    app_name: str,
    resource_dir: Path,
    *,
    app_budget: _ByteBudget,
) -> None:
    """Download an app's source AND its build.

    Both, not one. Source alone meant every import rebuilt in a sandbox; the
    build alone -- the fallback for an app with no source archive -- shipped a
    bundle whose code was gone. Mirrors the backend exporter's
    ``_export_app_assets``; the two must stay in step or an export round-trips
    differently depending on which one produced it.
    """
    pod_sdk = client.pod(pod_id)
    try:
        archive_bytes = pod_sdk.apps.download_source_archive(app_name)
    except LemmaAPIError:
        archive_bytes = b""
    if archive_bytes:
        if not app_budget.allow(
            name=f"apps/{app_name}/source", size=len(archive_bytes)
        ):
            return
        source_dir = resource_dir / "source"
        source_dir.mkdir(parents=True, exist_ok=True)
        with ZipFile(io.BytesIO(archive_bytes)) as archive:
            for member in archive.infolist():
                target = source_dir / member.filename
                if not target.resolve().is_relative_to(source_dir.resolve()):
                    raise ValueError(
                        f"Unsafe path in app source archive for {app_name}: {member.filename}"
                    )
            archive.extractall(source_dir)
        _collapse_single_file_app_source(resource_dir)
        if (resource_dir / "html.html").is_file():
            return

    try:
        dist_archive = pod_sdk.apps.download_dist_archive(app_name)
    except LemmaAPIError:
        dist_archive = b""
    if dist_archive and app_budget.allow(
        name=f"apps/{app_name}/dist.zip", size=len(dist_archive)
    ):
        (resource_dir / "dist.zip").write_bytes(dist_archive)


def _is_pod_visible_file(item: dict[str, Any]) -> bool:
    return str(item.get("visibility") or "").upper() == "POD"


def _is_pod_default_agent(item: dict[str, Any]) -> bool:
    """Whether this is the assistant the pod came with, rather than one somebody made."""
    return str(item.get("kind") or "").upper() == "POD_DEFAULT"


def fetch_files_index(
    client: Lemma, pod_id: str
) -> tuple[dict[str | None, list[dict[str, Any]]], dict[str, dict[str, Any]]]:
    """Every file and folder in the pod, by walking directories to exhaustion.

    This used to read the directory-*tree* endpoint, which is a preview: it
    returns at most ``files_per_directory`` entries per directory, defaulting to
    three and capped at twenty. Export then treated that preview as the pod's
    contents. On a real pod that meant a directory of twelve files exported
    three of them, and the summary counted what it collected, so the number
    looked right and nothing warned. Measured on one pod: 266 files, 104
    exported, no error.

    The backend's own exporter already avoids this and says why -- "the tree
    endpoint caps files-per-dir, so we walk with ``list_files`` instead". This
    is the same walk, and it inherits the same hazard the backend documents: a
    listing is not guaranteed to point strictly downward, because a user's home
    folder lists *itself*. Without ``seen`` that recurses until the interpreter
    gives up.
    """
    by_parent: dict[str | None, list[dict[str, Any]]] = {None: []}
    all_items: dict[str, dict[str, Any]] = {}
    seen: set[str] = set()
    stack: list[tuple[str, str | None]] = [("/", None)]

    while stack:
        directory, parent_key = stack.pop()
        if directory in seen:
            continue
        seen.add(directory)
        for entry in client.pod(pod_id).files.list_all(directory):
            item = to_plain(entry)
            if not isinstance(item, dict):
                continue
            path = str(item.get("path") or "")
            if not path or path == "/":
                continue
            item_id = str(item.get("id") or path)
            item["id"] = item_id
            all_items[item_id] = item
            by_parent.setdefault(parent_key, []).append(item)
            if str(item.get("kind") or "").upper() == "FOLDER":
                stack.append((path, path))

    return by_parent, all_items


def _under_named_folder(path: str, folders: list[str]) -> bool:
    """Is ``path`` one of the named folders, or inside one of them?"""
    return any(path == folder or path.startswith(f"{folder}/") for folder in folders)


def _export_pod_files(
    client: Lemma,
    pod_id: str,
    bundle_root: Path,
    *,
    file_folders: list[str] | None = None,
    warnings: list[str] | None = None,
    data_budget: _ByteBudget | None = None,
) -> dict[str, int]:
    """Export the named folders and everything beneath them.

    Selection is by name only: there is no "every folder" switch, so a pod's
    private files cannot ride along in a bundle nobody meant to put them in.
    """
    files_root = bundle_root / "files"
    files_root.mkdir(parents=True, exist_ok=True)
    notes = warnings if warnings is not None else []
    folders = []
    for folder in normalize_file_folders(file_folders):
        if folder == "/":
            # Refused by name, and said out loud. The normalizer used to drop
            # this silently, so `--folder /` selected nothing and explained
            # nothing; the backend refused it with exactly this warning. Both
            # exported the same bytes, so the whole of the difference was
            # whether the person who typed it found out.
            notes.append(
                "folder '/' is not exportable: name the folders you want "
                "rather than the pod's whole file tree"
            )
            continue
        folders.append(folder)
    if not folders:
        return {"folders": 0, "files": 0}
    _, all_items = fetch_files_index(client, pod_id)

    known_folders = {
        str(item.get("path") or "")
        for item in all_items.values()
        if str(item.get("kind") or "").upper() == "FOLDER"
    }
    for folder in folders:
        if folder not in known_folders:
            notes.append(
                f"folder '{folder}' requested for export but not found in the "
                f"pod; skipped"
            )

    pod_items = {
        item_id: item
        for item_id, item in all_items.items()
        if _is_pod_visible_file(item)
        and _under_named_folder(str(item.get("path") or ""), folders)
    }
    folder_count = 0
    file_count = 0
    file_manifest: list[dict[str, Any]] = []

    def export_folder(item: dict[str, Any]) -> None:
        nonlocal folder_count
        relative_parts = [
            part for part in str(item.get("path") or "").split("/") if part
        ]
        if not relative_parts:
            return
        target_path = files_root.joinpath(*relative_parts)
        target_path.mkdir(parents=True, exist_ok=True)
        _write_json(
            target_path / ".folder.json",
            {
                "description": item.get("description"),
                "visibility": item.get("visibility"),
            },
        )
        folder_count += 1

    def export_file(item: dict[str, Any]) -> None:
        nonlocal file_count
        path = str(item.get("path") or "")
        relative_parts = [part for part in path.split("/") if part]
        if not relative_parts:
            return
        try:
            content = client.pod(pod_id).files.download(path)
        except Exception as exc:  # noqa: BLE001 — best-effort; warn and continue
            console.print(
                f"[yellow]warning[/yellow] file '{path}': could not download "
                f"({exc}); skipped."
            )
            return
        # File bytes draw from the shared data budget (same caps as the server).
        if data_budget is not None and not data_budget.allow(
            name=f"files{path}", size=len(content)
        ):
            console.print(
                f"[yellow]warning[/yellow] file '{path}': exceeds the export size "
                f"budget; skipped."
            )
            return
        target_path = files_root.joinpath(*relative_parts)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(content)
        entry: dict[str, Any] = {
            "path": path,
            "description": item.get("description"),
            "visibility": item.get("visibility"),
        }
        # The directory tree carries no `search_enabled` (DirectoryTreeNode has
        # path/name/kind/visibility/children and nothing else), so reading it
        # from the tree item recorded a null for every file — and the importer's
        # `bool(entry.get("search_enabled", True))` then read that null as False,
        # because the key was present. Every round-tripped document came back
        # unindexed and the copied pod's search silently returned nothing. Ask
        # the file itself; omit the key entirely when we can't, so the importer's
        # default applies instead of a null.
        if "search_enabled" in item:
            entry["search_enabled"] = item["search_enabled"]
        else:
            try:
                stat = to_plain(client.pod(pod_id).files.get(path))
            except Exception:  # noqa: BLE001 — fall back to the import default
                stat = {}
            if stat.get("search_enabled") is not None:
                entry["search_enabled"] = stat["search_enabled"]
        file_manifest.append(entry)
        file_count += 1

    for _item_id, item in sorted(
        pod_items.items(),
        key=lambda pair: (
            str(pair[1].get("kind") or "").upper() != "FOLDER",
            str(pair[1].get("name") or "").lower(),
        ),
    ):
        if str(item.get("kind") or "").upper() == "FOLDER":
            export_folder(item)
        else:
            export_file(item)

    if file_manifest:
        _write_json(files_root / FILES_MANIFEST, {"files": file_manifest})

    return {"folders": folder_count, "files": file_count}


def export_pod_bundle(
    client: Lemma,
    *,
    pod_id: str,
    output_dir: Path,
    force: bool = False,
    exclude: set[str] | None = None,
    include: set[str] | None = None,
    names: set[str] | None = None,
    data_tables: set[str] | None = None,
    file_folders: list[str] | None = None,
) -> dict[str, Any]:
    excluded = set(exclude or set())
    unknown = sorted(excluded - EXPORTABLE_RESOURCE_DIRS)
    if unknown:
        raise ValueError(
            f"Unknown export exclude value(s): {', '.join(unknown)}. "
            f"Allowed values: {', '.join(sorted(EXPORTABLE_RESOURCE_DIRS))}"
        )
    included = set(include or set())
    unknown_include = sorted(included - EXPORTABLE_RESOURCE_DIRS)
    if unknown_include:
        raise ValueError(
            f"Unknown export include value(s): {', '.join(unknown_include)}. "
            f"Allowed values: {', '.join(sorted(EXPORTABLE_RESOURCE_DIRS))}"
        )
    if included & excluded:
        overlap = ", ".join(sorted(included & excluded))
        raise ValueError(f"Resources cannot be both included and excluded: {overlap}")
    selected_names = {name for name in (names or set()) if name}
    # Row data is seeded only for the tables named here, and files only for the
    # folders named there. Neither has an "everything" switch. Independent of
    # `names` (which scopes whole resources).
    seed_tables = {
        name.strip() for name in (data_tables or set()) if name and name.strip()
    }
    wants_data = bool(seed_tables)
    data_table_warnings: list[str] = []
    export_warnings = data_table_warnings
    # Same caps the server enforces (lemma_pod_bundle.limits): data + files share
    # one byte pool; app builds get their own.
    row_budget = _RowBudget()
    data_budget = _ByteBudget(
        per_item=MAX_ITEM_BYTES,
        total=MAX_DATA_TOTAL_BYTES,
        warnings=data_table_warnings,
    )
    app_budget = _ByteBudget(
        per_item=MAX_APP_BYTES, total=MAX_APPS_TOTAL_BYTES, warnings=data_table_warnings
    )

    def should_export(resource_type: str) -> bool:
        return resource_type not in excluded and (
            not included or resource_type in included
        )

    def should_export_name(resource: dict[str, Any], fallback: str = "") -> bool:
        if not selected_names:
            return True
        resource_names = {
            str(resource.get("name") or ""),
            str(resource.get("id") or ""),
            fallback,
        }
        return bool(selected_names & resource_names)

    pod_sdk = client.pod(pod_id)
    pod = to_plain(client.pods.get(pod_id))
    pod_name = _sanitize_resource_name(str(pod.get("name") or pod_id))
    bundle_root = output_dir / pod_name
    _ensure_clean_dir(bundle_root, force=force)
    _ensure_resource_dirs(bundle_root)

    # Connectors first: everything below may name one by slug. Each is the
    # catalog connector and the mode -- never the installation or the account.
    connectors: list[dict[str, Any]] = []
    if should_export("connectors"):
        connectors = export_pod_connectors(
            pod_sdk, bundle_root, should_export_name=should_export_name
        )
    # Written once the connectors are: a bundle with none stays the format a
    # reader of 3 reads whole.
    _write_json(
        bundle_root / "pod.json",
        _normalize_pod_payload(pod, format_version=bundle_format_version(bundle_root)),
    )

    tables: list[dict[str, Any]] = []
    if should_export("tables"):
        tables = [
            item
            for item in list_items(pod_sdk.tables.list(limit=1000))
            if should_export_name(item)
        ]
        exported_table_names: set[str] = set()
        for table in sorted(tables, key=lambda item: str(item.get("name", ""))):
            table_name = str(table.get("name") or "")
            exported_table_names.add(table_name)
            resource_dir = bundle_root / "tables" / table_name
            resource_dir.mkdir(parents=True, exist_ok=True)
            full_table = to_plain(pod_sdk.tables.get(table_name))
            _write_json(
                resource_dir / f"{table_name}.json",
                _normalize_table_payload(full_table),
            )
            if table_name in seed_tables:
                _export_table_data(
                    pod_sdk,
                    table_name,
                    resource_dir,
                    row_budget=row_budget,
                    data_budget=data_budget,
                    warnings=data_table_warnings,
                )
        for missing in sorted(seed_tables - exported_table_names):
            data_table_warnings.append(
                f"data-table '{missing}' is not a table in this pod; skipped"
            )

    machines: list[dict[str, Any]] = []
    if should_export("machines"):
        machines = [
            machine
            for machine in _pod_machines(client, pod_id)
            if should_export_name(machine)
        ]
        for machine in sorted(machines, key=lambda item: str(item.get("name", ""))):
            machine_name = str(machine.get("name") or "")
            resource_dir = bundle_root / "machines" / machine_name
            resource_dir.mkdir(parents=True, exist_ok=True)
            _write_json(
                resource_dir / f"{machine_name}.json",
                _normalize_machine_payload(machine),
            )

    functions: list[dict[str, Any]] = []
    if should_export("functions"):
        functions = [
            item
            for item in list_items(pod_sdk.functions.list(limit=1000))
            if should_export_name(item)
        ]
        for function in sorted(functions, key=lambda item: str(item.get("name", ""))):
            function_name = str(function.get("name") or "")
            resource_dir = bundle_root / "functions" / function_name
            resource_dir.mkdir(parents=True, exist_ok=True)
            full_function = to_plain(pod_sdk.functions.get(function_name))
            function_permissions = to_plain(
                pod_sdk.functions.permissions(function_name)
            )
            function_payload = extract_large_text(
                _attach_permissions_payload(
                    _normalize_function_payload(full_function),
                    function_permissions,
                ),
                field_name="code",
                file_name="code.py",
                resource_dir=resource_dir,
            )
            _write_json(resource_dir / f"{function_name}.json", function_payload)

    agents: list[dict[str, Any]] = []
    if should_export("agents"):
        # The pod's own assistant is not a bundle's to carry -- every pod mints
        # exactly one with itself, and what it does comes from constants rather
        # than from its row. The server-side exporter has always skipped it
        # (`pod_bundle.domain.exportable.is_exportable_agent`); this path listed
        # every agent and wrote the default one out like any other, so a bundle
        # exported here carried an agent the format says it cannot contain and
        # importing it minted a duplicate beside the target pod's own.
        agents = [
            item
            for item in list_items(pod_sdk.agents.list(limit=1000))
            if should_export_name(item) and not _is_pod_default_agent(item)
        ]
        for agent in sorted(agents, key=lambda item: str(item.get("name", ""))):
            agent_name = str(agent.get("name") or "")
            resource_dir = bundle_root / "agents" / agent_name
            resource_dir.mkdir(parents=True, exist_ok=True)
            full_agent = to_plain(pod_sdk.agents.get(agent_name))
            agent_permissions = to_plain(pod_sdk.agents.permissions(agent_name))
            agent_payload = extract_large_text(
                _attach_permissions_payload(
                    _normalize_agent_payload(full_agent, pod_id=pod_id),
                    agent_permissions,
                ),
                field_name="instruction",
                file_name="instruction.md",
                resource_dir=resource_dir,
            )
            _write_json(resource_dir / f"{agent_name}.json", agent_payload)

    workflows: list[dict[str, Any]] = []
    if should_export("workflows"):
        workflows = list_items(pod_sdk.workflows.list(limit=1000))
        workflows = [item for item in workflows if should_export_name(item)]
        for workflow in sorted(workflows, key=lambda item: str(item.get("name", ""))):
            workflow_name = str(workflow.get("name") or "")
            resource_dir = bundle_root / "workflows" / workflow_name
            resource_dir.mkdir(parents=True, exist_ok=True)
            full_workflow = to_plain(pod_sdk.workflows.get(workflow_name))
            _write_json(
                resource_dir / f"{workflow_name}.json",
                _normalize_workflow_payload(full_workflow),
            )

    schedules: list[dict[str, Any]] = []
    if should_export("schedules"):
        schedules = [
            item
            for item in list_items(pod_sdk.schedules.list(limit=1000))
            if should_export_name(item)
        ]
        for schedule in sorted(
            schedules,
            key=lambda item: str(item.get("name") or item.get("id") or ""),
        ):
            schedule_id = str(schedule.get("id") or "")
            schedule_name = str(schedule.get("name") or schedule_id)
            resource_dir = bundle_root / "schedules" / schedule_name
            resource_dir.mkdir(parents=True, exist_ok=True)
            full_schedule = (
                to_plain(pod_sdk.schedules.get(schedule_id))
                if schedule_id
                else schedule
            )
            _write_json(
                resource_dir / f"{schedule_name}.json",
                _normalize_schedule_payload(full_schedule),
            )

    surfaces: list[dict[str, Any]] = []
    if should_export("surfaces"):
        # Keyed by the surface's pod-unique name. Deduping by platform here is
        # what silently dropped every surface after the first Slack one.
        seen_names: set[str] = set()
        for surface in list_items(pod_sdk.surfaces.list(limit=100)):
            raw_surface = to_plain(surface)
            payload = _normalize_surface_payload(raw_surface)
            platform = str(payload.get("platform") or "")
            surface_key = str(payload["name"]).lower()
            if not platform or surface_key in seen_names:
                continue
            if not should_export_name(surface, payload["name"]):
                continue
            seen_names.add(surface_key)
            surfaces.append(payload)
            surface_name = str(payload["name"])
            resource_dir = bundle_root / "surfaces" / surface_name
            resource_dir.mkdir(parents=True, exist_ok=True)
            _write_json(resource_dir / f"{surface_name}.json", payload)

    apps: list[dict[str, Any]] = []
    if should_export("apps"):
        apps = [
            item
            for item in list_items(pod_sdk.apps.list(limit=1000))
            if should_export_name(item)
        ]
        for app in sorted(apps, key=lambda item: str(item.get("name", ""))):
            app_name = str(app.get("name") or "")
            resource_dir = bundle_root / "apps" / app_name
            resource_dir.mkdir(parents=True, exist_ok=True)
            full_app = to_plain(pod_sdk.apps.get(app_name))
            _write_json(
                resource_dir / f"{app_name}.json", _normalize_app_payload(full_app)
            )
            _download_app_assets(
                client, pod_id, app_name, resource_dir, app_budget=app_budget
            )

    file_counts = {"folders": 0, "files": 0}
    if should_export("files"):
        file_counts = _export_pod_files(
            client,
            pod_id,
            bundle_root,
            file_folders=file_folders,
            warnings=export_warnings,
            data_budget=data_budget,
        )

    # Replace non-portable member ids and app slugs with ${name} variables
    # recorded in pod.json, so the bundle can be re-imported into another pod.
    variables = _extract_portable_variables(bundle_root)

    # Record what this bundle carries (selective scope + whether row data / file
    # bytes were captured) so a re-import seeds them automatically and a re-export
    # can refresh exactly this set.
    _record_export_contents(
        bundle_root,
        included=included,
        excluded=excluded,
        names=selected_names,
        with_data=wants_data,
        with_files=bool(file_folders),
    )

    # Printed, not just returned. Every one of these says something was left
    # out of the bundle, and they were reaching the caller only inside a summary
    # panel that folds long fields -- so the one line saying a file had been
    # skipped was the line most likely to be hidden. The import path already
    # prints its advisories this way.
    for warning in data_table_warnings:
        console.print(f"[yellow]warning[/yellow] {warning}")

    return {
        "ok": True,
        "path": str(bundle_root),
        "pod_id": pod_id,
        "pod_name": pod_name,
        "excluded": sorted(excluded),
        "included": sorted(included),
        "names": sorted(selected_names),
        "data_tables": sorted(seed_tables),
        "warnings": data_table_warnings,
        "variables": sorted(variables.keys()),
        "counts": {
            "connectors": len(connectors),
            "tables": len(tables),
            "machines": len(machines),
            "functions": len(functions),
            "agents": len(agents),
            "workflows": len(workflows),
            "schedules": len(schedules),
            "surfaces": len(surfaces),
            "apps": len(apps),
            "folders": file_counts["folders"],
            "files": file_counts.get("files", 0),
            "variables": len(variables),
        },
    }


def _pod_machines(client: Lemma, pod_id: str) -> list[dict[str, Any]]:
    """The pod's own machines -- not the people's machines it can also see."""
    listed = to_plain(client.machines.list(pod_id=pod_id)) or {}
    return [
        machine
        for machine in listed.get("machines") or []
        if isinstance(machine, dict) and machine.get("kind") == "pod"
    ]


def _resource_dirs(root: Path, resource_type: str) -> list[Path]:
    base = root / resource_type
    if not base.exists():
        return []
    # Keep directories that contain their expected manifest JSON. An author may
    # delete a starter resource's JSON but leave the empty directory behind
    # (e.g. `tables/items/` with no `items.json`); those empty leftovers are not
    # resources and are skipped silently. A *non-empty* dir with no recognizable
    # manifest, though, is usually a misnamed file (e.g. `items/item.json`) that
    # would otherwise vanish from the plan — warn loudly instead.
    kept: list[Path] = []
    for path in sorted(base.iterdir()):
        if not path.is_dir():
            continue
        if (
            _resource_manifest_path(path, path.name, resource_type=resource_type)
            is not None
        ):
            kept.append(path)
        elif any(path.iterdir()):
            console.print(
                f"[yellow]{resource_type}[/yellow] skipping '{path.name}': no "
                f"'{path.name}.json' manifest found (misnamed file?)"
            )
    return kept


@contextmanager
def _prepared_import_source(source_dir: Path) -> Iterator[Path]:
    if (source_dir / "pod.json").exists():
        yield source_dir
        return

    resource_type = normalize_resource_dir_name(source_dir.name)
    if resource_type:
        with tempfile.TemporaryDirectory(prefix="lemma-import-") as tmp:
            root = Path(tmp)
            target = root / resource_type
            shutil.copytree(source_dir, target)
            _carry_bundle_root(source_dir.parent, root)
            yield root
        return

    parent_resource_type = normalize_resource_dir_name(source_dir.parent.name)
    if parent_resource_type and _looks_like_single_resource_dir(
        source_dir, parent_resource_type
    ):
        with tempfile.TemporaryDirectory(prefix="lemma-import-") as tmp:
            root = Path(tmp)
            target = root / parent_resource_type / source_dir.name
            shutil.copytree(source_dir, target)
            _carry_bundle_root(source_dir.parent.parent, root)
            yield root
        return

    yield source_dir


#: What a part imported on its own takes from the bundle it sits in. Its
#: `${var}` placeholders are declared there, and `format_version` says how to
#: read it. Nothing that acts on the pod as a whole comes along -- its name,
#: what it owns, the app it opens on -- since importing one function must not
#: rename the pod or change where it opens.
_CARRIED_POD_KEYS = ("format_version", "variables")


def _carry_bundle_root(bundle_root: Path, root: Path) -> None:
    """Bring into ``root`` -- a temporary bundle holding one part, or one type
    of part -- what that part needs from the bundle around it: its variables,
    and the connectors it names (a grant on one, or one it runs through).

    Without the variables, `--var` was refused as unknown and a placeholder's
    default was never read; without the connectors, a grant on one the pod
    has not declared yet was refused as naming nothing.
    """
    manifest_path = bundle_root / "pod.json"
    if not manifest_path.is_file():
        return
    manifest = _read_json(manifest_path)
    carried = {key: manifest[key] for key in _CARRIED_POD_KEYS if key in manifest}
    if carried:
        _write_json(root / "pod.json", carried)
    for slug in referenced_connector_slugs(root):
        connector_dir = bundle_root / "connectors" / slug
        if connector_dir.is_dir():
            shutil.copytree(connector_dir, root / "connectors" / slug)


def _build_existing_map(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        str(item.get("name")): item
        for item in items
        if isinstance(item, dict) and item.get("name")
    }


def _build_existing_schedule_map(
    items: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    mapping: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        for key in (item.get("name"), item.get("id")):
            if key:
                mapping[str(key)] = item
    return mapping


def _list_pod_visible_items(client: Lemma, pod_id: str) -> list[dict[str, Any]]:
    _, all_items = fetch_files_index(client, pod_id)
    return [item for item in all_items.values() if _is_pod_visible_file(item)]


def _build_import_plan(
    client: Lemma,
    *,
    pod_id: str,
    source_dir: Path,
    upsert: bool,
) -> tuple[dict[str, list[str]], list[BundleValidationIssue], list[str]]:
    summary: dict[str, list[str]] = {key: [] for key in RESOURCE_DIRS}
    issues: list[BundleValidationIssue] = []
    pod_sdk = client.pod(pod_id)

    for resource_type in (
        "tables",
        "machines",
        "functions",
        "agents",
        "workflows",
        "schedules",
        "surfaces",
        "apps",
    ):
        for resource_dir in _resource_dirs(source_dir, resource_type):
            resource_name = resource_dir.name
            try:
                payload = load_resource_payload(
                    resource_dir, resource_name, resource_type=resource_type
                )
            except Exception as exc:
                issues.append(
                    BundleValidationIssue(path=str(resource_dir), message=str(exc))
                )
                continue

            payload_name = payload.get("name")
            if payload_name and str(payload_name) != resource_name:
                issues.append(
                    BundleValidationIssue(
                        path=str(resource_dir / f"{resource_name}.json"),
                        message=f"Resource name '{payload_name}' does not match folder name '{resource_name}'.",
                    )
                )

            if resource_type == "tables":
                for column_name in _declared_reserved_columns(payload):
                    issues.append(
                        BundleValidationIssue(
                            path=str(resource_dir / f"{resource_name}.json"),
                            message=reserved_column_message(resource_name, column_name),
                        )
                    )
            manifest_path = str(resource_dir / f"{resource_name}.json")
            # The same unknown-field check the apply step enforces, run here so a
            # typo fails the plan instead of aborting a half-written import.
            # `permissions` is split out before any request is built, so it is
            # excluded from the comparison rather than reported.
            issues.extend(
                _validate_payload_fields(
                    resource_type,
                    resource_name,
                    _strip_keys(payload, {"permissions"}),
                    manifest_path,
                )
            )
            if resource_type == "functions":
                issues.extend(
                    _validate_function_payload(resource_dir, resource_name, payload)
                )
            if resource_type == "machines":
                issues.extend(
                    _validate_machine_payload(resource_dir, resource_name, payload)
                )
            if resource_type == "schedules":
                if not payload.get("name"):
                    payload["name"] = resource_name
                issues.extend(
                    _validate_schedule_config(payload, resource_name, manifest_path)
                )
            if resource_type == "surfaces":
                platform = _surface_platform_from_payload(payload, resource_name)
                if platform not in SURFACE_PLATFORMS:
                    issues.append(
                        BundleValidationIssue(
                            path=str(resource_dir / f"{resource_name}.json"),
                            message=(
                                f"Unknown surface platform '{platform}'. "
                                f"Allowed values: {', '.join(SURFACE_PLATFORMS)}"
                            ),
                        )
                    )

    existing_tables = _build_existing_map(list_items(pod_sdk.tables.list(limit=1000)))
    for resource_dir in _resource_dirs(source_dir, "tables"):
        table_name = resource_dir.name
        if table_name in existing_tables:
            if upsert:
                summary["tables"].append(f"updated:{table_name}")
            else:
                issues.append(
                    BundleValidationIssue(
                        path=str(resource_dir),
                        message=f"Table already exists: {table_name}",
                    )
                )
        else:
            summary["tables"].append(f"created:{table_name}")
    column_refusal = _column_changes_the_sdk_cannot_make(
        pod_sdk, source_dir, existing_tables
    )
    if column_refusal is not None:
        issues.append(
            BundleValidationIssue(
                path=str(source_dir / "tables"), message=column_refusal
            )
        )

    machine_dirs = _resource_dirs(source_dir, "machines")
    pod_machines = (
        {str(item.get("name")): item for item in _pod_machines(client, pod_id)}
        if machine_dirs
        else {}
    )
    existing_machines = set(pod_machines)
    refused, could_not_ask = check_machines_against_policy(
        client, pod_id, machine_dirs, pod_machines
    )
    issues.extend(refused)
    for resource_dir in machine_dirs:
        machine_name = resource_dir.name
        if machine_name in existing_machines:
            if upsert:
                summary["machines"].append(f"updated:{machine_name}")
            else:
                issues.append(
                    BundleValidationIssue(
                        path=str(resource_dir),
                        message=f"Machine already exists: {machine_name}",
                    )
                )
        else:
            summary["machines"].append(f"created:{machine_name}")

    existing_functions = _build_existing_map(
        list_items(pod_sdk.functions.list(limit=1000))
    )
    for resource_dir in _resource_dirs(source_dir, "functions"):
        function_name = resource_dir.name
        if function_name in existing_functions:
            if upsert:
                summary["functions"].append(f"updated:{function_name}")
            else:
                issues.append(
                    BundleValidationIssue(
                        path=str(resource_dir),
                        message=f"Function already exists: {function_name}",
                    )
                )
        else:
            summary["functions"].append(f"created:{function_name}")

    existing_agents = _build_existing_map(list_items(pod_sdk.agents.list(limit=1000)))
    for resource_dir in _resource_dirs(source_dir, "agents"):
        agent_name = resource_dir.name
        if agent_name in existing_agents:
            if upsert:
                summary["agents"].append(f"updated:{agent_name}")
            else:
                issues.append(
                    BundleValidationIssue(
                        path=str(resource_dir),
                        message=f"Agent already exists: {agent_name}",
                    )
                )
        else:
            summary["agents"].append(f"created:{agent_name}")

    workflow_dirs = _resource_dirs(source_dir, "workflows")
    existing_workflows = (
        _build_existing_map(list_items(pod_sdk.workflows.list(limit=1000)))
        if workflow_dirs
        else {}
    )
    for resource_dir in workflow_dirs:
        workflow_name = resource_dir.name
        if workflow_name in existing_workflows:
            if upsert:
                summary["workflows"].append(f"updated:{workflow_name}")
            else:
                issues.append(
                    BundleValidationIssue(
                        path=str(resource_dir),
                        message=f"Workflow already exists: {workflow_name}",
                    )
                )
        else:
            summary["workflows"].append(f"created:{workflow_name}")

    schedule_dirs = _resource_dirs(source_dir, "schedules")
    existing_schedules = (
        _build_existing_schedule_map(list_items(pod_sdk.schedules.list(limit=1000)))
        if schedule_dirs
        else {}
    )
    for resource_dir in schedule_dirs:
        schedule_name = resource_dir.name
        if schedule_name in existing_schedules:
            if upsert:
                summary["schedules"].append(f"updated:{schedule_name}")
            else:
                issues.append(
                    BundleValidationIssue(
                        path=str(resource_dir),
                        message=f"Schedule already exists: {schedule_name}",
                    )
                )
        else:
            summary["schedules"].append(f"created:{schedule_name}")
    # The platform refuses a second schedule on one GLOBAL workflow when it is
    # created -- after everything before it has been written. Said here instead.
    # A workflow this import creates through the API is GLOBAL unless its
    # manifest says otherwise; what the pod already has is not counted.
    clash = schedules_sharing_a_global_workflow(
        source_dir,
        default_mode="GLOBAL",
        existing_schedules=set(existing_schedules),
        existing_workflows=set(existing_workflows),
    )
    if clash is not None:
        issues.append(
            BundleValidationIssue(path=str(source_dir / "schedules"), message=clash)
        )

    surface_dirs = _resource_dirs(source_dir, "surfaces")
    # Surfaces are addressed by their pod-unique name (defaulting to the
    # lowercased platform), the same key the server-side applier upserts on.
    existing_surface_names = (
        {
            _surface_name_from_payload(to_plain(item), "")
            for item in list_items(pod_sdk.surfaces.list(limit=100))
        }
        if surface_dirs
        else set()
    )
    for resource_dir in surface_dirs:
        surface_name = resource_dir.name
        try:
            payload = load_resource_payload(resource_dir, surface_name)
        except Exception:
            continue
        surface_key = _surface_name_from_payload(payload, surface_name)
        if surface_key in existing_surface_names:
            if upsert:
                summary["surfaces"].append(f"updated:{surface_name}")
            else:
                issues.append(
                    BundleValidationIssue(
                        path=str(resource_dir),
                        message=f"Surface already exists: {surface_key}",
                    )
                )
        else:
            summary["surfaces"].append(f"created:{surface_name}")

    app_dirs = _resource_dirs(source_dir, "apps")
    existing_apps = (
        _build_existing_map(list_items(pod_sdk.apps.list(limit=1000)))
        if app_dirs
        else {}
    )
    for resource_dir in app_dirs:
        app_name = resource_dir.name
        try:
            source_subdir = resource_dir / "source"
            if source_subdir.exists():
                # Classify exactly as the deploy path does. Only a Vite project
                # gets built here (a dry run should catch a broken build); a
                # no-build source is uploaded as-is, so demanding a package.json
                # rejected the very bundles export writes.
                if classify_app_source(source_subdir) == "vite":
                    _build_app_bundle(
                        resource_dir,
                        stream_output=False,
                    )
        except ValueError as exc:
            issues.append(
                BundleValidationIssue(path=str(resource_dir), message=str(exc))
            )
            continue
        if app_name in existing_apps:
            if upsert:
                summary["apps"].append(f"updated:{app_name}")
            else:
                issues.append(
                    BundleValidationIssue(
                        path=str(resource_dir),
                        message=f"App already exists: {app_name}",
                    )
                )
        else:
            summary["apps"].append(f"created:{app_name}")

    files_root = source_dir / "files"
    _, every_file_item = fetch_files_index(client, pod_id)
    existing_folder_map = _build_existing_folder_map(
        [item for item in every_file_item.values() if _is_pod_visible_file(item)]
    )
    if files_root.exists():
        for folder_dir in sorted(
            [path for path in files_root.rglob("*") if path.is_dir()],
            key=lambda path: len(path.relative_to(files_root).parts),
        ):
            parts = list(folder_dir.relative_to(files_root).parts)
            if not parts:
                continue
            path_key = _file_path_key(parts)
            if path_key not in existing_folder_map:
                summary["files"].append(f"created-folder:{path_key}")

    grant_advisories: list[str] = []
    _validate_grant_references(
        source_dir,
        issues,
        advisories=grant_advisories,
        client=client,
        pod_sdk=pod_sdk,
        # Names already listed while building the plan; anything else the
        # validator needs is fetched lazily, only if a grant names that type.
        known={
            "datastore_table": set(existing_tables),
            "function": set(existing_functions),
            "agent": set(existing_agents),
        },
        # Grants check existence, so every folder and file the importer can
        # see counts -- not only the POD-visible ones the import itself writes.
        valid_folder_keys=_item_keys(every_file_item, "FOLDER")
        | _bundle_folder_keys(files_root),
        valid_document_keys=_item_keys(every_file_item, "FILE")
        | _bundle_file_keys(files_root),
    )

    # Which workloads this import will CREATE (as opposed to upsert) — a new
    # workload with no grants is inert, while an existing one keeps whatever it
    # already holds, so only the former is worth warning about.
    created_names = {
        kind: {
            entry.split(":", 1)[1]
            for entry in summary.get(kind, [])
            if entry.startswith("created:")
        }
        for kind in ("agents", "functions")
    }
    return (
        summary,
        issues,
        could_not_ask
        + grant_advisories
        + _collect_grant_advisories(source_dir, created_names=created_names)
        + _code_grant_advisories(source_dir, created=created_names["functions"])
        + outsider_access_notes(source_dir),
    )


def _app_is_ready(pod_sdk: Any, app_name: str) -> bool:
    """Whether ``app_name`` is a deployed app of the pod: what the server asks
    of an app a surface features."""
    try:
        app = to_plain(pod_sdk.apps.get(app_name))
    except LemmaAPIError:
        return False
    return isinstance(app, dict) and str(app.get("status") or "").upper() == "READY"


def _code_grant_advisories(source_dir: Path, *, created: set[str]) -> list[str]:
    """Tables a bundled function's code names that its grants do not cover.

    The same static read `pods doctor` makes of a live pod, made before the
    import: a missing table grant otherwise shows up as a 403 the first time
    the function runs. Only where the bundle decides the grants -- it declares
    a ``permissions`` block, or the function is new and so starts with none.
    An existing function without one keeps what it holds, which this cannot
    see.
    """
    from ..cli_core.grant_scan import missing_table_grants, scan_function_code

    advisories: list[str] = []
    for resource_dir in _resource_dirs(source_dir, "functions"):
        name = resource_dir.name
        try:
            payload, permissions = _split_resource_permissions_payload(
                load_resource_payload(resource_dir, name, resource_type="functions")
            )
        except Exception:  # noqa: BLE001 — payload errors are reported as issues
            continue
        code = payload.get("code")
        if not isinstance(code, str) or (permissions is None and name not in created):
            continue
        scan = scan_function_code(code)
        if scan.error:
            continue  # the syntax error is already an issue
        grants = [
            grant
            for grant in (permissions or {}).get("grants", [])
            if isinstance(grant, dict)
        ]
        for gap in missing_table_grants(
            name,
            scan.uses,
            grants,
            command=f"lemma functions grant --root {source_dir}",
        ):
            lines = ", ".join(str(line) for line in gap.lines)
            advisories.append(
                f"function '{name}' {gap.access}s table '{gap.table}' (line "
                f"{lines}) but the bundle grants it none; it will fail with "
                f"MISSING_WORKLOAD_RESOURCE_GRANT. Fix: `{gap.command}`"
            )
        for site in scan.dynamic:
            advisories.append(
                f"function '{name}' names a table it computes at {site}; its "
                "grant cannot be checked without running it."
            )
    return advisories


def _item_keys(items: Mapping[str, Mapping[str, Any]], kind: str) -> set[str]:
    """Path keys of the listed items of one kind (``FILE`` or ``FOLDER``)."""
    keys: set[str] = set()
    for item in items.values():
        if str(item.get("kind") or "").upper() != kind:
            continue
        parts = [part for part in str(item.get("path") or "").split("/") if part]
        if parts:
            keys.add(_file_path_key(parts))
    return keys


def _bundle_file_keys(files_root: Path) -> set[str]:
    """Path keys of the files the bundle itself carries under ``files/``."""
    if not files_root.is_dir():
        return set()
    return {
        _file_path_key(list(path.relative_to(files_root).parts))
        for path in files_root.rglob("*")
        if path.is_file()
    }


#: Grant targets a listing can hide from the importer: each has a visibility
#: of its own, so "not in my listing" does not mean "not in the pod". A grant
#: naming one is an advisory, not a failure; the server resolves the name
#: without regard to who imports, and refuses it then if it really is missing.
#: Refused before anything is written when the importer cannot see one, as
#: the server's import refuses them: what is hidden from you is not yours to
#: grant (the conferral bound), so the permissions step would fail anyway --
#: last, with the pod already changed. No grant waits for one made later.
_REFUSED_UNSEEN_TYPES = frozenset({"datastore_table", "function", "agent", "workflow"})
_UNSEEN_NOTE = (
    " If another bundle brings it, install that bundle first. If it exists but "
    "is hidden from you, it is not yours to grant: ask its owner to share it."
)

_VISIBILITY_SCOPED_GRANT_TYPES = frozenset(
    {
        "datastore_table",
        "function",
        "agent",
        "workflow",
        "schedule",
        "folder",
        "document",
    }
)


# Every key a resource type can legitimately carry, unioned across its create and
# update requests plus the fields the importer applies itself (a schedule's
# `is_active` rides a follow-up update; `permissions` is split out before the
# request is built). A key in neither is an authoring mistake whichever branch
# the import ends up taking, so the plan can say so without knowing yet.
def _accepted_bundle_fields(resource_type: str) -> frozenset[str] | None:
    from ..cli_core.payload import accepted_field_names

    models: dict[str, tuple[Any, ...]] = {
        "tables": (CreateTableRequest, UpdateTableRequest),
        "functions": (CreateFunctionRequest, UpdateFunctionRequest),
        "agents": (CreateAgentRequest, UpdateAgentRequest),
        "workflows": (WorkflowCreateRequest, WorkflowUpdateRequest),
        "schedules": (CreateScheduleRequest, UpdateScheduleRequest),
        "apps": (CreateAppRequest, UpdateAppRequest),
    }
    if resource_type not in models:
        return None
    accepted: set[str] = {"permissions"}
    for model in models[resource_type]:
        accepted |= accepted_field_names(model) or set()
    if resource_type == "workflows":
        accepted |= {"nodes", "edges"}  # applied via update_graph, not the request
    if resource_type == "schedules":
        accepted |= {"is_active", "connector_id", "connector_kind"}
    if resource_type == "apps":
        accepted |= {"html", "source"}
    return frozenset(accepted)


# Required `config` keys per schedule_type, from the backend's domain models
# (schedule/domain/schedule.py). The importer filters `config` through as an
# opaque blob, so a wrong key only surfaces as a 422 from the server — after the
# rest of the bundle has already been written.
_SCHEDULE_CONFIG_RULES: dict[str, tuple[str, ...]] = {
    "DATASTORE": ("table_name", "operations"),
    "WEBHOOK": ("source",),
}


def _validate_schedule_config(
    payload: dict[str, Any], resource_name: str, path: str
) -> list[BundleValidationIssue]:
    schedule_type = str(payload.get("schedule_type") or "").upper()
    config = payload.get("config")
    required = _SCHEDULE_CONFIG_RULES.get(schedule_type)
    issues: list[BundleValidationIssue] = []
    if schedule_type == "TIME":
        if isinstance(config, dict) and not (
            config.get("cron") or config.get("scheduled_at")
        ):
            issues.append(
                BundleValidationIssue(
                    path=path,
                    message=(
                        f"Schedule '{resource_name}' is TIME but its config sets "
                        "neither `cron` nor `scheduled_at`."
                    ),
                )
            )
        return issues
    if required is None:
        return issues
    if not isinstance(config, dict):
        return [
            BundleValidationIssue(
                path=path,
                message=(
                    f"Schedule '{resource_name}' is {schedule_type} but has no "
                    f"config. Required: {', '.join(required)}."
                ),
            )
        ]
    for field in required:
        if not config.get(field):
            issues.append(
                BundleValidationIssue(
                    path=path,
                    message=(
                        f"Schedule '{resource_name}' ({schedule_type}) is missing "
                        f"required config field `{field}`. The server rejects this "
                        f"with a 422 — required: {', '.join(required)}."
                    ),
                )
            )
    return issues


def _validate_payload_fields(
    resource_type: str, resource_name: str, payload: dict[str, Any], path: str
) -> list[BundleValidationIssue]:
    """Flag keys the API has no field for, at PLAN time.

    The apply step already refuses them, but it refuses mid-write: an import with
    no transactions had created eleven resources before dying on the twelfth.
    Dry-run is the only safety net there is, so it has to run the same check."""
    accepted = _accepted_bundle_fields(resource_type)
    if accepted is None:
        return []
    # Compare against what the import will actually send: a bundle exported by an
    # older CLI legitimately carries server-owned fields (`input_schema`,
    # `revision_hash`, an app's `url`) that the apply step strips. Those are not
    # authoring mistakes and must not be reported as such.
    sanitizers = {
        "agents": _sanitize_agent_payload_for_import,
        "functions": _sanitize_function_payload_for_import,
        "apps": _sanitize_app_payload_for_import,
        "schedules": _sanitize_schedule_payload_for_import,
    }
    sanitize = sanitizers.get(resource_type)
    if sanitize is not None:
        payload = sanitize(payload)
    unknown = sorted(key for key in payload if key not in accepted)
    if not unknown:
        return []
    singular = resource_type.rstrip("s")
    return [
        BundleValidationIssue(
            path=path,
            message=(
                f"Unrecognized field(s) on {singular} '{resource_name}': "
                f"{', '.join(unknown)}. The API has no such field, so they would "
                f"be dropped silently. Run `lemma {singular} schema` for the "
                "accepted shape."
            ),
        )
    ]


def _validate_grant_references(
    source_dir: Path,
    issues: list[BundleValidationIssue],
    *,
    advisories: list[str],
    client: Lemma,
    pod_sdk: Any,
    known: dict[str, set[str]],
    valid_folder_keys: set[str],
    valid_document_keys: set[str],
) -> None:
    """Fail the import plan up front if any agent/function grant references a
    resource that neither the bundle creates nor the pod already has — so a
    dangling grant never leaves a half-imported pod (grants apply last).

    A ``connector`` grant names a pod connector by slug: the bundle declares
    it (``connectors/<slug>/``, applied first) or the pod already does. A
    ``connector_account`` grant is never part of a bundle: a shared account is
    used through a pod connector, and only its owner shares it. A grant still
    holding a ``${var}`` placeholder is left alone — the apply step resolves or
    drops it."""
    # resource_type -> (bundle dir, how to list the pod's existing names). The
    # listing is deferred: a bundle whose grants never mention workflows must
    # not pay for a workflows.list, and the plan builder only fetched the ones
    # it needed for its own diff.
    _LISTERS = {
        "datastore_table": ("tables", lambda: pod_sdk.tables.list(limit=1000)),
        "function": ("functions", lambda: pod_sdk.functions.list(limit=1000)),
        "agent": ("agents", lambda: pod_sdk.agents.list(limit=1000)),
        "workflow": ("workflows", lambda: pod_sdk.workflows.list(limit=1000)),
        "schedule": ("schedules", lambda: pod_sdk.schedules.list(limit=1000)),
        "app": ("apps", lambda: pod_sdk.apps.list(limit=1000)),
        "machine": ("machines", lambda: _pod_machines(client, pod_sdk.pod_id)),
    }
    resolved_targets: dict[str, set[str]] = {}

    def targets_for(rtype: str) -> set[str]:
        """Every name of this type the pod will have after the import: what it
        already holds, plus what this bundle creates."""
        if rtype not in resolved_targets:
            bundle_dir, lister = _LISTERS[rtype]
            names = set(known.get(rtype) or set())
            if rtype not in known:
                names |= {
                    str(item.get("name"))
                    for item in list_items(lister())
                    if isinstance(item, dict) and item.get("name")
                }
            resolved_targets[rtype] = names | {
                d.name for d in _resource_dirs(source_dir, bundle_dir)
            }
        return resolved_targets[rtype]

    declared_connectors: list[set[str] | None] = []

    def pod_connector_declared(slug: str) -> bool:
        if not declared_connectors:
            try:
                declared_connectors.append(
                    {
                        str(item.get("slug"))
                        for item in list_items(pod_sdk.connectors.pod_connectors())
                        if isinstance(item, dict) and item.get("slug")
                    }
                )
            except LemmaAPIError as exc:
                # 403/404 is an answer; a 429 or 5xx is infrastructure.
                if getattr(exc, "status_code", None) not in (403, 404):
                    declared_connectors.append(None)
                else:
                    declared_connectors.append(set())
            except Exception:  # noqa: BLE001 — a check we can't run isn't a finding
                declared_connectors.append(None)
        known_slugs = declared_connectors[0]
        return known_slugs is None or slug in known_slugs

    bundled_connectors = {d.name for d in _resource_dirs(source_dir, "connectors")}

    for kind in GRANT_HOLDER_DIRS:
        for resource_dir in _resource_dirs(source_dir, kind):
            try:
                payload = load_resource_payload(
                    resource_dir, resource_dir.name, resource_type=kind
                )
            except Exception:
                continue  # payload errors are already reported elsewhere
            try:
                _, permissions = _split_resource_permissions_payload(payload)
            except ValueError as exc:
                # A malformed grant is reported nowhere else, and would fail
                # the apply.
                issues.append(
                    BundleValidationIssue(
                        path=str(resource_dir / f"{resource_dir.name}.json"),
                        message=str(exc),
                    )
                )
                continue
            for grant in (permissions or {}).get("grants", []):
                if not isinstance(grant, dict):
                    continue
                rtype = str(grant.get("resource_type") or "")
                rname = str(grant.get("resource_name") or "")
                if not rname or _PLACEHOLDER_RE.fullmatch(rname):
                    continue
                if rtype in ("folder", "document"):
                    key = _file_path_key([part for part in rname.split("/") if part])
                    # A document grant names a file; a folder grant, a folder.
                    # Checking both against folders refused every document.
                    found = key in valid_folder_keys or (
                        rtype == "document" and key in valid_document_keys
                    )
                    detail = (
                        f"Add the {rtype} to the bundle (export it with "
                        "--with-files) or drop the grant."
                    )
                elif rtype == "connector_account":
                    found = False
                    detail = (
                        "A grant on an account is not part of a bundle: a shared "
                        "account is used through a pod connector. Grant "
                        "`connector:<slug>:use` instead."
                    )
                elif rtype == "connector":
                    found = rname in bundled_connectors or pod_connector_declared(rname)
                    detail = (
                        f"Add `connectors/{rname}/{rname}.json` to the bundle, or "
                        "declare it in the pod first (`lemma connectors pod-add "
                        f"{rname} <installation> --mode PER_MEMBER|SHARED`)."
                    )
                elif rtype in _LISTERS:
                    found = rname in targets_for(rtype)
                    detail = "Add the resource to the bundle or drop the grant."
                else:
                    continue
                if found:
                    continue
                if rtype in _VISIBILITY_SCOPED_GRANT_TYPES - _REFUSED_UNSEEN_TYPES:
                    advisories.append(
                        f"{kind[:-1]} '{resource_dir.name}': grant names {rtype} "
                        f"'{rname}', which this bundle does not create and you "
                        "cannot see in the pod. If it exists but is hidden from "
                        "you, the grant applies; if it does not exist, the import "
                        f"fails when it sets permissions. {detail}"
                    )
                    continue
                issues.append(
                    BundleValidationIssue(
                        path=str(resource_dir / f"{resource_dir.name}.json"),
                        message=(
                            f"Grant references unknown {rtype} '{rname}' — not "
                            f"created by this bundle or present in the pod. {detail}"
                            + (_UNSEEN_NOTE if rtype in _REFUSED_UNSEEN_TYPES else "")
                        ),
                    )
                )


def _collect_grant_advisories(
    source_dir: Path,
    *,
    created_names: dict[str, set[str]] | None = None,
) -> list[str]:
    """Non-fatal findings about the bundle's grants — printed, never blocking.

    The hard-fail pass (`_validate_grant_references`) catches dangling
    references; this pass surfaces things that are valid but commonly cause
    silent runtime 403s or surprises after import.
    """
    advisories: list[str] = []
    created = created_names or {}
    for kind in ("agents", "functions"):
        for resource_dir in _resource_dirs(source_dir, kind):
            name = resource_dir.name
            try:
                payload, permissions = _split_resource_permissions_payload(
                    load_resource_payload(resource_dir, name, resource_type=kind)
                )
            except Exception:
                continue  # payload errors are already reported as issues
            grants = [
                grant
                for grant in (permissions or {}).get("grants", [])
                if isinstance(grant, dict)
            ]
            # A workload starts with ZERO access, so one created without grants
            # imports clean and then 403s the first time it touches anything.
            # That failure used to surface only at runtime, as
            # MISSING_WORKLOAD_RESOURCE_GRANT from inside an agent run. Say it
            # here, while the author is still looking at the bundle.
            if not grants and name in created.get(kind, set()):
                singular = kind[:-1]
                reason = (
                    "declares no 'permissions' block"
                    if permissions is None
                    else "declares an empty grants list"
                )
                advisories.append(
                    f"{singular} '{name}' {reason}, so it will be created with NO "
                    "access — it cannot read any table, folder, or connector and "
                    "will fail with MISSING_WORKLOAD_RESOURCE_GRANT at runtime. "
                    f"Add permissions.grants, or run `lemma {kind} grant {name} "
                    "<resource>:<perms>`."
                )
            connector_targets = sorted(
                {
                    str(grant.get("resource_name") or "?")
                    for grant in grants
                    if str(grant.get("resource_type") or "") == "connector"
                }
            )
            if connector_targets:
                advisories.append(
                    f"{kind[:-1]} '{name}' has connector grant(s) on "
                    f"{', '.join(connector_targets)} — a per-member pod connector "
                    "runs as each person's own account, so members connect theirs; "
                    "a shared one needs its account shared in the target pod."
                )
            destructive = sorted(
                {
                    permission_id
                    for grant in grants
                    for permission_id in grant.get("permission_ids", [])
                    if permission_id in DESTRUCTIVE_PERMISSION_IDS
                }
            )
            if destructive:
                advisories.append(
                    f"{kind[:-1]} '{name}' is granted destructive permission(s) "
                    f"{', '.join(destructive)} — standing authority, it will NOT "
                    "prompt for user approval at runtime."
                )
            if kind == "agents":
                toolsets = {
                    str(entry).upper()
                    for entry in (payload.get("toolsets") or [])
                    if isinstance(entry, str)
                }
                has_agent_grants = any(
                    str(grant.get("resource_type") or "") == "agent" for grant in grants
                )
                if "SUBAGENTS" in toolsets and not has_agent_grants:
                    advisories.append(
                        f"agent '{name}' has the SUBAGENTS toolset but no agent "
                        "grants — it can only spawn copies of itself. Grant "
                        "`agent:<other>:execute` to let it dispatch other agents."
                    )
    return advisories


def _build_existing_folder_map(
    items: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    folders_by_path: dict[str, dict[str, Any]] = {}

    for item in items:
        parts = [part for part in str(item.get("path") or "").split("/") if part]
        if not parts:
            continue
        key = _file_path_key(parts)
        if str(item.get("kind") or "").upper() == "FOLDER":
            folders_by_path[key] = item
    return folders_by_path


def _import_pod_files(
    client: Lemma,
    pod_id: str,
    source_dir: Path,
    *,
    with_files: bool = False,
) -> list[str]:
    files_root = source_dir / "files"
    if not files_root.exists():
        return []

    existing_items = _list_pod_visible_items(client, pod_id)
    pod_sdk = client.pod(pod_id)
    folders_by_path = _build_existing_folder_map(existing_items)
    folder_summaries: list[str] = []

    created_folder_paths: set[str] = set()

    def desired_folder_metadata(folder_dir: Path) -> dict[str, Any]:
        folder_meta_path = folder_dir / ".folder.json"
        folder_meta = _read_json(folder_meta_path) if folder_meta_path.exists() else {}
        return {
            "description": folder_meta.get("description"),
            "visibility": folder_meta.get("visibility") or "POD",
        }

    def sync_existing_folder(
        path_key: str, folder_dir: Path, existing: dict[str, Any]
    ) -> None:
        desired = desired_folder_metadata(folder_dir)
        update_args: dict[str, Any] = {}
        if existing.get("description") != desired["description"]:
            update_args["description"] = desired["description"]
        if (
            str(existing.get("visibility") or "").upper()
            != str(desired["visibility"]).upper()
        ):
            update_args["visibility"] = desired["visibility"]
        if not update_args:
            return

        _progress_start("file", path_key, "updating folder")
        updated = to_plain(
            pod_sdk.files.update(
                "/" + path_key,
                Update.from_dict({"path": "/" + path_key, **update_args}),
            )
        )
        folders_by_path[path_key] = updated
        folder_summaries.append(f"updated-folder:{path_key}")
        _progress_done("file", path_key, "updated folder")

    def ensure_folder(parts: list[str], folder_dir: Path) -> str:
        path_key = _file_path_key(parts)
        if path_key in created_folder_paths:
            return path_key
        existing = folders_by_path.get(path_key)
        if existing is not None:
            sync_existing_folder(path_key, folder_dir, existing)
            created_folder_paths.add(path_key)
            return path_key
        parent_parts = parts[:-1]
        if parent_parts:
            ensure_folder(parent_parts, files_root.joinpath(*parent_parts))
        folder_meta = desired_folder_metadata(folder_dir)
        _progress_start("file", path_key, "creating folder")
        try:
            created = to_plain(
                pod_sdk.files.create_folder(
                    path="/" + path_key,
                    description=folder_meta.get("description"),
                    visibility=folder_meta.get("visibility"),
                )
            )
            folders_by_path[path_key] = created
            folder_summaries.append(f"created-folder:{path_key}")
            _progress_done("file", path_key, "created folder")
        except LemmaAPIError as exc:
            if exc.code != "DATASTORE_CONFLICT":
                raise
            existing = to_plain(pod_sdk.files.get("/" + path_key))
            folders_by_path[path_key] = existing
            sync_existing_folder(path_key, folder_dir, existing)
        created_folder_paths.add(path_key)
        return path_key

    folder_dirs = sorted(
        [path for path in files_root.rglob("*") if path.is_dir()],
        key=lambda path: len(path.relative_to(files_root).parts),
    )
    for folder_dir in folder_dirs:
        parts = list(folder_dir.relative_to(files_root).parts)
        if parts:
            ensure_folder(parts, folder_dir)

    if with_files:
        folder_summaries.extend(_upload_bundled_files(pod_sdk, files_root))
    return folder_summaries


def _upload_bundled_files(pod_sdk: Any, files_root: Path) -> list[str]:
    """Upload the file bytes captured by ``--with-files`` (described in the
    ``.files.json`` manifest) back into the pod, preserving each file's
    description, visibility, and search flag. A path that already exists is
    replaced with the bundled content (delete + re-upload) so re-importing an
    edited bundle refreshes the files."""
    manifest_path = files_root / FILES_MANIFEST
    if not manifest_path.exists():
        return []
    manifest = _read_json(manifest_path)
    summaries: list[str] = []
    for entry in manifest.get("files") or []:
        path = str(entry.get("path") or "")
        relative_parts = [part for part in path.split("/") if part]
        if not relative_parts:
            continue
        local_file = files_root.joinpath(*relative_parts)
        if not local_file.is_file():
            continue
        directory_path = "/" + "/".join(relative_parts[:-1])
        name = relative_parts[-1]
        path_key = "/".join(relative_parts)
        full_path = "/" + path_key

        # Index unless the manifest explicitly says not to. `get(key, True)`
        # could never fire its default here: older exports wrote the key with a
        # null value, so `bool(None)` disabled indexing on every file and the
        # imported pod's search went quiet — with `doctor` still reporting ok.
        search_enabled = entry.get("search_enabled")
        search_enabled = True if search_enabled is None else bool(search_enabled)

        def _do_upload() -> None:
            pod_sdk.files.upload(
                local_file,
                directory_path=directory_path,
                name=name,
                description=entry.get("description"),
                search_enabled=search_enabled,
                visibility=entry.get("visibility"),
            )

        _progress_start("file", path_key, "uploading")
        try:
            _do_upload()
            summaries.append(f"uploaded-file:{path_key}")
            _progress_done("file", path_key, "uploaded")
        except LemmaAPIError as exc:
            if exc.code != "DATASTORE_CONFLICT":
                raise
            # Replace the existing file with the bundled content.
            pod_sdk.files.delete(full_path)
            _do_upload()
            summaries.append(f"replaced-file:{path_key}")
            _progress_done("file", path_key, "replaced")
    return summaries


def _column_updates_supported(pod_sdk: Any) -> bool:
    """Whether the installed lemma-sdk can change an existing column: the
    request model and the route came after SDKs this CLI still installs beside."""
    try:
        from lemma_sdk.openapi_client.models.update_column_request import (  # noqa: F401
            UpdateColumnRequest,
        )
    except ImportError:
        return False
    return callable(getattr(pod_sdk.tables, "update_column", None))


def _column_changes_the_sdk_cannot_make(
    pod_sdk: Any, source_dir: Path, existing_tables: dict[str, Any]
) -> str | None:
    """Why the import cannot run when an existing column must change and the
    installed SDK cannot change it, or ``None``. Asked by the plan, so a dry
    run says so and an import stops before it writes anything; otherwise it
    failed part-way, at that column. Reads the existing tables only when the
    SDK is that old."""
    if _column_updates_supported(pod_sdk):
        return None
    needed: list[str] = []
    for resource_dir in _resource_dirs(source_dir, "tables"):
        table_name = resource_dir.name
        if table_name not in existing_tables:
            continue
        try:
            payload = _sanitize_table_payload_for_import(
                load_resource_payload(resource_dir, table_name)
            )
            payload["columns"] = canonical_columns(payload.get("columns") or [])
        except Exception:
            continue  # a manifest that does not load is the manifest pass's issue
        diff = diff_table_columns(to_plain(pod_sdk.tables.get(table_name)), payload)
        needed += [
            f"{table_name}.{column}"
            for column in sorted(
                set(diff.options_to_add) | set(diff.foreign_keys_to_drop)
            )
        ]
    if not needed:
        return None
    return (
        f"This bundle changes existing column(s) {', '.join(needed)}, which "
        "the installed lemma-sdk cannot do. Upgrade lemma-cli and import again."
    )


def _change_existing_columns(
    pod_sdk: Any, table_name: str, diff: TableDiff, summary: list[str]
) -> bool:
    """Bring a table's existing columns to the bundle's, as far as is safe.

    A choice column gains the options the bundle adds, and keeps options of its
    own (a row may hold one). A foreign key the bundle no longer declares is
    dropped; one it adds or changes is not made, since an existing column's
    rows may already point nowhere. "Updated" used to be said with none of
    this done.

    Returns whether any column was changed. Options kept are listed as
    ``options-kept:<table>.<column> (<options>)``: the bundle asked for them to
    go, they did not, and an ``updated:`` line alone read as though they had.
    """
    columns = sorted(set(diff.options_to_add) | set(diff.foreign_keys_to_drop))
    for column_name in columns:
        # Imported only when a column changes: the model is newer than the
        # route-less SDKs this CLI still imports beside, and an import that
        # needs it on such an SDK was refused at its plan
        # (`_column_changes_the_sdk_cannot_make`).
        from lemma_sdk.openapi_client.models.update_column_request import (
            UpdateColumnRequest,
        )

        change: dict[str, Any] = {}
        if column_name in diff.options_to_add:
            change["options"] = diff.options_to_add[column_name]
            summary.append(f"options:{table_name}.{column_name}")
        if column_name in diff.foreign_keys_to_drop:
            change["drop_foreign_key"] = True
            summary.append(f"foreign-key-dropped:{table_name}.{column_name}")
        pod_sdk.tables.update_column(
            table_name,
            column_name,
            build_request(
                UpdateColumnRequest,
                change,
                context=f"table {table_name} column {column_name}",
                strict=True,
            ),
        )
    for column_name, kept in diff.options_kept.items():
        summary.append(f"options-kept:{table_name}.{column_name} ({', '.join(kept)})")
        console.print(
            f"[yellow]warning[/yellow] table '{table_name}': kept option(s) "
            f"{', '.join(kept)} of column '{column_name}', which the bundle "
            "does not have; rows may hold them."
        )
    for column_name in diff.foreign_keys_kept:
        console.print(
            f"[yellow]warning[/yellow] table '{table_name}': column "
            f"'{column_name}' keeps its foreign key as it is; the bundle's "
            "cannot be added to an existing column."
        )
    return bool(columns)


def _create_or_update_app(
    client: Lemma,
    *,
    pod_id: str,
    app_name: str,
    payload: dict[str, Any],
    app_exists: bool,
) -> str:
    pod_sdk = client.pod(pod_id)
    if app_exists:
        pod_sdk.apps.update(
            app_name,
            build_request(
                UpdateAppRequest,
                _strip_keys(payload, {"name"}),
                context=f"app {app_name}",
                strict=True,
            ),
        )
        return "updated"

    try:
        pod_sdk.apps.create(
            build_request(
                CreateAppRequest, payload, context=f"app {app_name}", strict=True
            )
        )
        return "created"
    except LemmaAPIError as exc:
        if exc.code != "APP_CONFLICT":
            raise
        console.print(
            f"[yellow]app[/yellow] public slug conflict for {app_name}; retrying with a pod-specific public_slug"
        )
        pod_sdk.apps.create(
            build_request(
                CreateAppRequest,
                _app_payload_with_unique_public_slug(
                    payload,
                    pod_id=pod_id,
                    app_name=app_name,
                ),
                context=f"app {app_name}",
                strict=True,
            )
        )
        return "created"


def _update_app_with_conflict_retry(
    client: Lemma,
    *,
    pod_id: str,
    app_name: str,
    payload: dict[str, Any],
) -> None:
    pod_sdk = client.pod(pod_id)
    update_payload = _strip_keys(payload, {"name"})
    try:
        pod_sdk.apps.update(
            app_name,
            build_request(
                UpdateAppRequest, update_payload, context=f"app {app_name}", strict=True
            ),
        )
    except LemmaAPIError as exc:
        if exc.code != "APP_CONFLICT":
            raise
        console.print(
            f"[yellow]app[/yellow] public slug conflict for {app_name}; retrying update with a pod-specific public_slug"
        )
        pod_sdk.apps.update(
            app_name,
            build_request(
                UpdateAppRequest,
                _app_payload_with_unique_public_slug(
                    update_payload,
                    pod_id=pod_id,
                    app_name=app_name,
                ),
                context=f"app {app_name}",
                strict=True,
            ),
        )


def _schedule_create_fields(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        key: payload[key]
        for key in SCHEDULE_APPLY_FIELDS
        if key in payload and payload[key] is not None
    }


def _schedule_update_fields(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        key: payload[key]
        for key in (
            "name",
            "config",
            "agent_name",
            "workflow_name",
            "filter_instruction",
            "filter_output_schema",
            "include_outside_rows",
            "is_active",
            "visibility",
        )
        if key in payload
    }


def _deprecated_schedule_account(
    raw: dict[str, Any], payload: dict[str, Any], schedule_name: str
) -> tuple[dict[str, Any] | None, str | None]:
    """A schedule exported before pod connectors, which named an account.

    Returns ``(payload, warning)``. The account, when the importer supplied
    one, is sent as the deprecated ``account_id`` -- the server answers it with
    the pod connector serving that account to them. Without one the schedule
    cannot listen, so it is left out (``None``) and said so rather than failing
    the import; the server's importer does the same.
    """
    if not names_an_account(raw) or payload.get("pod_connector"):
        return payload, None
    account = payload.get("account_id")
    if not account:
        return None, (
            f"schedule '{schedule_name}' named a connected account, which "
            "bundles no longer carry; it was not imported. Create it with the "
            "pod connector it should listen through (`lemma schedules create "
            "--connector <slug>`)."
        )
    return payload, (
        f"schedule '{schedule_name}' names an account (deprecated); it listens "
        "through the pod connector serving that account instead."
    )


def _deprecated_surface_account(
    raw: Mapping[str, object],
    payload: Mapping[str, object],
    body: dict[str, object],
    surface_name: str,
    surface_key: str,
) -> str | None:
    """A surface exported before pod connectors, which named an account.

    Returns the warning to print, if any. An account the importer supplied is
    sent as the deprecated ``account_id`` (added to ``body``), which the server
    answers with the pod connector serving it to them; without one the surface
    runs on the platform's own bot. The server's importer translates it the
    same way and says the same thing, so the two importers agree.
    """
    if not names_an_account(raw) or payload.get("pod_connector"):
        return None
    if not _is_uuid(payload.get("account_id")):
        return (
            f"surface '{surface_name}' named a connected account, which bundles "
            "no longer carry; it runs on the platform's own bot until you name "
            "the pod connector it should run as (`lemma surfaces upsert "
            f"{surface_key} --connector <slug>`)."
        )
    body["account_id"] = payload["account_id"]
    return (
        f"surface '{surface_name}' names an account (deprecated); it runs as "
        "the pod connector serving that account instead."
    )


def _is_uuid(value: object) -> bool:
    try:
        UUID(str(value))
    except ValueError:
        return False
    return bool(value)


def _create_schedule_from_payload(
    client: Lemma,
    *,
    pod_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    pod_sdk = client.pod(pod_id)
    create_fields = _schedule_create_fields(payload)
    if payload.get("account_id") and not create_fields.get("pod_connector"):
        # Deprecated, and outside the shared allow-list on purpose: only an
        # account the importer supplied (see _deprecated_schedule_account).
        create_fields["account_id"] = payload["account_id"]
    if not create_fields.get("name"):
        raise ValueError("Schedule import requires name.")
    if not create_fields.get("schedule_type") or not create_fields.get("config"):
        raise ValueError("Schedule import requires schedule_type and config.")
    created = to_plain(
        pod_sdk.schedules.create(
            build_request(
                CreateScheduleRequest,
                create_fields,
                context=f"schedule {create_fields.get('name')}",
                strict=True,
            )
        )
    )
    if "is_active" in payload and created.get("id"):
        desired_active = bool(payload["is_active"])
        if bool(created.get("is_active", True)) != desired_active:
            pod_sdk.schedules.update(
                str(created["id"]),
                UpdateScheduleRequest.from_dict({"is_active": desired_active}),
            )
            created = {**created, "is_active": desired_active}
    return created


def _resolve_import_pod_member_id(
    client: Lemma, pod_sdk: Any, override: str | None
) -> str:
    """Concrete pod-member id that ``$POD_MEMBER`` tokens in imported workflows
    resolve to: an explicit ``--pod-member`` override, else the importing user's
    own membership in this pod. Raises (listing the pod's members) when neither
    resolves, so a templated approval never imports with a bogus assignee."""
    if override:
        return override
    members = list_items(pod_sdk.members.list(limit=1000))
    user_id = ""
    try:
        user_id = str(getattr(client.user.profile(), "id", "") or "")
    except Exception:  # pragma: no cover - profile lookup is best-effort
        user_id = ""
    if user_id:
        for member in members:
            if str(member.get("user_id") or "") == user_id:
                return str(member["pod_member_id"])
    available = ", ".join(
        f"{member.get('email') or member.get('user_email') or '?'}={member.get('pod_member_id')}"
        for member in members
    )
    raise ValueError(
        "This bundle assigns a workflow approval to a pod member ($POD_MEMBER), but "
        "the importing user is not a member of this pod. Pass --pod-member <id> to "
        f"choose the assignee. Members: {available or '(none)'}"
    )


@dataclass(frozen=True)
class ImportedPart:
    """One part an import put into the pod, as an install records it.

    ``kind`` is the import plan's step kind (``OWNED_PART_KINDS``). ``origin``
    is ``created`` when the bundle brought the part -- this import made it, or
    this bundle's install already records it as made -- and ``adopted`` when
    the pod had it of its own, however much this import rewrote it
    (``part_origin``). The
    server resolves the id and fingerprints the content itself when the parts
    are recorded, so a hash taken here could only disagree with it.
    """

    kind: str
    name: str
    origin: str
    resource_id: str | None = None

    def as_dict(self) -> dict[str, str | None]:
        return {
            "kind": self.kind,
            "name": self.name,
            "origin": self.origin,
            "resource_id": self.resource_id,
        }


class _RecordPart(Protocol):
    def __call__(
        self, kind: str, name: str, *, origin: str, resource_id: object = None
    ) -> None: ...


def _part_recorder(parts: list[ImportedPart]) -> _RecordPart:
    """The one place an import notes a part it created, updated or kept."""

    def record_part(
        kind: str, name: str, *, origin: str, resource_id: object = None
    ) -> None:
        if kind not in OWNED_PART_KINDS or origin not in PART_ORIGINS:
            raise ValueError(f"not a recordable part: {kind} {origin}")
        parts.append(
            ImportedPart(
                kind=kind,
                name=name,
                origin=origin,
                resource_id=str(resource_id) if resource_id else None,
            )
        )

    return record_part


def _bundle_key_of(source_dir: Path) -> str | None:
    """The key this bundle's install is recorded under, from its pod.json."""
    manifest = source_dir / "pod.json"
    if not manifest.is_file():
        return None
    data = _read_json(manifest)
    return bundle_key(data) if isinstance(data, dict) else None


def _table_fields_differ(
    update_fields: Mapping[str, Any], existing: Mapping[str, Any]
) -> bool:
    """Whether the table-level fields an import sends change anything."""
    for key, value in update_fields.items():
        current = existing.get(key)
        if key == "config":
            current = current or {}
        if value != current:
            return True
    return False


#: Derived by the server from the code, so never sent: what the bundle holds
#: is an export's copy and would only disagree with the code beside it.
_FUNCTION_DERIVED_FIELDS = frozenset(
    {"name", "input_schema", "output_schema", "config_schema"}
)


def _function_update_payload(
    payload: Mapping[str, Any], live: Mapping[str, Any]
) -> dict[str, Any]:
    # `expected_revision_hash` is added by the caller once a change is known:
    # the server refuses the update with 409 when someone saved since `live`
    # was read, instead of overwriting their revision.
    """The fields of ``payload`` that differ from the live function.

    ``config`` is sent like any other field. It used to be stripped here, a
    choice that came in with the first release and no reason recorded; a create
    sends it and the server's own import sets it, so an update that dropped it
    left a re-imported function on the config it had before while the summary
    said "updated". Code equal to the live code is not sent either, so a
    re-import of an unchanged function builds nothing.
    """
    return {
        key: value
        for key, value in payload.items()
        if key not in _FUNCTION_DERIVED_FIELDS and live.get(key) != value
    }


def _function_update_entry(
    pod_sdk: Any,
    name: str,
    live: Mapping[str, Any],
    after: Mapping[str, Any],
    sent: Mapping[str, Any],
) -> str:
    """``updated:<fn> (rN)``, ``updated:<fn>`` or ``unchanged:<fn>``.

    Read from the revision the server reports before and after: an import that
    said "updated" for code it never deployed is the failure this replaces. The
    revision number costs one read, and only when the code did change.
    """
    before_hash = live.get("revision_hash")
    after_hash = after.get("revision_hash")
    if after_hash and after_hash != before_hash:
        number = _revision_number(pod_sdk, name, str(after_hash))
        return f"updated:{name} (r{number})" if number else f"updated:{name}"
    if set(sent) - {"code"}:
        return f"updated:{name}"
    return f"unchanged:{name}"


def _revision_number(pod_sdk: Any, name: str, revision_hash: str) -> int | None:
    try:
        page = to_plain(pod_sdk.functions.revisions(name, limit=5))
    except LemmaAPIError, AttributeError:
        # A server or SDK without revision history: the hash comparison above
        # already answered the question that matters.
        return None
    for item in list_items(page):
        if item.get("revision_hash") == revision_hash:
            number = item.get("revision_number")
            return int(number) if isinstance(number, int) else None
    return None


#: The parts the running import has written so far (``record_part``), read
#: by :func:`_records_what_it_wrote` when the import stops part-way.
_WRITTEN: ContextVar[list[ImportedPart] | None] = ContextVar(
    "lemma_pod_import_written", default=None
)
_ImportArgs = ParamSpec("_ImportArgs")


def _records_what_it_wrote(
    importer: Callable[_ImportArgs, dict[str, Any]],
) -> Callable[_ImportArgs, dict[str, Any]]:
    """Record what an import wrote before it stopped, as its bundle's.

    An import applies one resource at a time and nothing undoes them, so one
    that fails part-way -- a refused grant, a lost connection -- leaves its
    parts in the pod. Unrecorded, the bundle's next import (by the CLI or the
    server) found every one of them already there and kept it as the pod's
    own: no upgrade, no grants, no uninstall. Recorded, it finishes them."""

    @functools.wraps(importer)
    def run(*args: _ImportArgs.args, **kwargs: _ImportArgs.kwargs) -> dict[str, Any]:
        written: list[ImportedPart] = []
        token = _WRITTEN.set(written)
        try:
            return importer(*args, **kwargs)
        except Exception:
            client = args[0] if args else kwargs.get("client")
            source_dir = kwargs.get("source_dir")
            if written and isinstance(source_dir, Path):
                note = record_unfinished_import(
                    client.pod(str(kwargs.get("pod_id"))),  # type: ignore[union-attr]
                    _bundle_key_of(source_dir),
                    [part.as_dict() for part in written],
                )
                if note:
                    console.print(f"[bold red]warning[/bold red] {note}")
            raise
        finally:
            _WRITTEN.reset(token)

    return run


@_records_what_it_wrote
def import_pod_bundle(
    client: Lemma,
    *,
    pod_id: str,
    source_dir: Path,
    upsert: bool = True,
    dry_run: bool = False,
    pod_member_id: str | None = None,
    with_data: bool = False,
    with_files: bool = False,
    variables: dict[str, str] | None = None,
    set_pod_meta: bool = False,
    connector_installations: dict[str, str] | None = None,
    share_accounts: dict[str, str] | None = None,
    create_installations: bool = False,
    app_env: dict[str, str] | None = None,
    drop_data: bool = False,
    confirm_removal: ConfirmRemoval | None = None,
) -> dict[str, Any]:
    """Import ``source_dir`` into the pod.

    ``confirm_removal`` is shown the parts an upgrade would delete (parts the
    earlier version installed and this one dropped) and says whether to; left
    out, none is deleted."""
    if not source_dir.exists():
        raise ValueError(f"Source directory does not exist: {source_dir}")
    pod_sdk = client.pod(pod_id)

    with _prepared_import_source(source_dir) as prepared_source_dir:
        if prepared_source_dir != source_dir:
            result = import_pod_bundle(
                client,
                pod_id=pod_id,
                source_dir=prepared_source_dir,
                upsert=upsert,
                dry_run=dry_run,
                pod_member_id=pod_member_id,
                with_data=with_data,
                with_files=with_files,
                variables=variables,
                set_pod_meta=set_pod_meta,
                connector_installations=connector_installations,
                share_accounts=share_accounts,
                create_installations=create_installations,
                app_env=app_env,
                drop_data=drop_data,
                confirm_removal=confirm_removal,
            )
            result["source_dir"] = str(source_dir)
            return result

    # A newer format than this CLI reads is refused before anything is asked
    # of the server: reading it as this one would skip what it added.
    if (source_dir / "pod.json").is_file():
        check_format_version(_read_json(source_dir / "pod.json"))

    # A manifest-aware bundle records whether it carries table rows / file bytes;
    # honor that so re-importing it seeds them without re-passing the flags.
    manifest_contents = _read_export_contents(source_dir)
    with_data = with_data or bool(manifest_contents.get("with_data"))
    with_files = with_files or bool(manifest_contents.get("with_files"))

    summary, issues, advisories = _build_import_plan(
        client,
        pod_id=pod_id,
        source_dir=source_dir,
        upsert=upsert,
    )
    # Every bundled connector, and every choice made for one, is checked before
    # anything is written: a connector that cannot be declared would leave
    # whatever names its slug bound to nothing.
    connector_plan: tuple[Any, list[Any], list[str]] | None = None
    try:
        connector_plan = plan_pod_connectors(
            client,
            pod_id=pod_id,
            source_dir=source_dir,
            installations=connector_installations,
            share_accounts=share_accounts,
            create_installations=create_installations,
        )
    except ValueError as exc:
        issues.append(
            BundleValidationIssue(path=str(source_dir / "connectors"), message=str(exc))
        )
    else:
        _, planned_connectors, kept_connectors = connector_plan
        summary["connectors"] = [
            f"{'skipped' if item.skip else 'created'}:{item.connector.slug}"
            for item in planned_connectors
        ] + [f"kept:{slug}" for slug in kept_connectors]
    owned_block = bundle_outcome(source_dir)
    home_app = bundle_home_app(source_dir)
    if dry_run:
        summary["outcome"] = plan_outcome(client, pod_id, owned_block)
        summary["home_app"] = plan_home_app(
            client,
            pod_id,
            home_app,
            apps_before=set(
                _build_existing_map(list_items(pod_sdk.apps.list(limit=1000)))
            )
            if home_app
            else set(),
            source_dir=source_dir,
        )
        key = _bundle_key_of(source_dir)
        upgrade, upgrade_note = (
            preview_dropped_parts(pod_sdk, key, source_dir, drop_data=drop_data)
            if key
            else (None, None)
        )
        if upgrade_note:
            advisories = [*advisories, upgrade_note]
        return {
            "ok": len(issues) == 0,
            "dry_run": True,
            "bundle_key": key,
            "upgrade": upgrade,
            "pod_id": pod_id,
            "source_dir": str(source_dir),
            "summary": summary,
            "errors": [
                {"path": issue.path, "message": issue.message} for issue in issues
            ],
            "advisories": advisories,
        }
    if issues:
        rendered = "\n".join(f"- {issue.path}: {issue.message}" for issue in issues)
        raise ValueError(f"Bundle validation failed:\n{rendered}")
    for advisory in advisories:
        console.print(f"[yellow]advisory[/yellow] {advisory}")

    # Read before anything is written: once this import lands, the parts the
    # earlier version recorded and this one dropped are what an upgrade removes.
    key = _bundle_key_of(source_dir)
    previous, install_note = previous_install(pod_sdk, key) if key else (None, None)
    if install_note:
        console.print(f"[yellow]warning[/yellow] {install_note}")
    for edited_kind, edited_name in edited_parts(previous):
        console.print(
            f"[yellow]warning[/yellow] {overwrite_note(edited_kind, edited_name)}"
        )
    origins = recorded_origins(previous)

    # By default an import leaves the target pod's own name/description/icon
    # alone — importing resources into an existing pod should never silently
    # rename it. Opt in with set_pod_meta to push the bundle's pod metadata.
    pod_manifest_path = source_dir / "pod.json"
    if set_pod_meta and pod_manifest_path.exists():
        pod_manifest = _read_json(pod_manifest_path)
        pod_update_payload = {
            key: pod_manifest[key]
            for key in ("name", "description", "icon_url")
            if key in pod_manifest
        }
        if pod_update_payload:
            _progress_start("pod", pod_id, "updating metadata")
            client.pods.update(pod_id, PodUpdateRequest.from_dict(pod_update_payload))
            _progress_done("pod", pod_id, "updated metadata")

    summary = {key: [] for key in RESOURCE_DIRS}
    # What this import put into the pod, part by part: the record an install
    # keeps so an upgrade or uninstall knows what is the bundle's. Every
    # create/update below ends in exactly one `record_part` call.
    written = _WRITTEN.get()
    parts: list[ImportedPart] = written if written is not None else []
    record_part = _part_recorder(parts)

    assert connector_plan is not None, "a failed connector plan is an issue above"
    connector_sdk, planned_connectors, kept_connectors = connector_plan
    connectors_left_out = left_out(planned_connectors)
    summary["connectors"].extend(
        declare_pod_connectors(
            connector_sdk,
            planned_connectors,
            on_notice=lambda note: console.print(f"[yellow]connector[/yellow] {note}"),
        )
    )
    summary["connectors"].extend(f"kept:{slug}" for slug in kept_connectors)

    existing_tables = _build_existing_map(list_items(pod_sdk.tables.list(limit=1000)))
    for resource_dir in _order_table_dirs_by_dependency(
        _resource_dirs(source_dir, "tables")
    ):
        table_name = resource_dir.name
        raw_payload = load_resource_payload(resource_dir, table_name)
        refusal = reserved_column_refusal(table_name, raw_payload)
        if refusal is not None:
            raise ValueError(refusal)
        payload = _sanitize_table_payload_for_import(raw_payload)
        payload["columns"] = canonical_columns(payload.get("columns") or [])
        existing = existing_tables.get(table_name)
        if existing is None:
            _progress_start("table", table_name, "creating")
            pod_sdk.tables.create(
                build_request(
                    CreateTableRequest,
                    {
                        **payload,
                        "name": str(payload.get("name") or table_name),
                        "columns": payload.get("columns") or [],
                    },
                    context=f"table {table_name}",
                    strict=True,
                )
            )
            summary["tables"].append(f"created:{table_name}")
            record_part("TABLE", table_name, origin="created")
            if with_data:
                seeded = _import_table_data(pod_sdk, table_name, resource_dir)
                if seeded:
                    summary["tables"].append(f"data:{table_name}:{seeded}")
            _progress_done("table", table_name, "created")
            continue
        if not upsert:
            raise ValueError(
                f"Table already exists and --no-upsert was requested: {table_name}"
            )

        # `--with-data` seeds new tables only, so the natural sequence — import
        # the structure, then re-import with data — seeds nothing, and used to
        # say nothing either. Name the table and the way out rather than letting
        # someone conclude the rows arrived.
        if with_data and _has_seed_data(resource_dir):
            console.print(
                f"[yellow]warning[/yellow] table '{table_name}': skipped the data "
                "seed (the table already exists; --with-data seeds new tables "
                f"only). Load it with `lemma records import {table_name} "
                f"{resource_dir / TABLE_DATA_FILE}`."
            )
            summary["tables"].append(f"data-skipped:{table_name}")

        _progress_start("table", table_name, "updating")
        full_existing = to_plain(pod_sdk.tables.get(table_name))
        update_fields: dict[str, Any] = {"config": payload.get("config") or {}}
        if payload.get("visibility") is not None:
            update_fields["visibility"] = payload["visibility"]
        # Only send enable_rls when it actually changes — the backend rejects a
        # toggle on a non-empty table, so a no-op flip would surface a spurious
        # error on re-import of a populated table whose RLS already matches.
        desired_rls = payload.get("enable_rls")
        if desired_rls is not None and bool(desired_rls) != bool(
            full_existing.get("enable_rls")
        ):
            update_fields["enable_rls"] = bool(desired_rls)
        pod_sdk.tables.update(table_name, UpdateTableRequest.from_dict(update_fields))
        diff = diff_table_columns(full_existing, payload)
        if diff.incompatible:
            names = ", ".join(diff.incompatible)
            raise ValueError(
                f"Table {table_name} has incompatible column changes for: {names}. "
                "Current CLI import adds and removes columns, adds options to a choice column, "
                "and updates config, but does not change a column in place."
            )
        for column in diff.to_add:
            pod_sdk.tables.add_column(
                table_name,
                build_request(
                    AddColumnRequest,
                    {"column": column},
                    context=f"table {table_name} column",
                    strict=True,
                ),
            )
        for column_name in diff.to_remove:
            pod_sdk.tables.remove_column(table_name, column_name)
        columns_changed = _change_existing_columns(
            pod_sdk, table_name, diff, summary["tables"]
        )
        changed = (
            columns_changed
            or bool(diff.to_add or diff.to_remove)
            or _table_fields_differ(update_fields, full_existing)
        )
        # A table whose only difference is options the bundle dropped and the
        # import kept was not updated; its `options-kept:` lines say so.
        if changed or not diff.options_kept:
            summary["tables"].append(f"updated:{table_name}")
        record_part(
            "TABLE",
            table_name,
            origin=origin_of(origins, "TABLE", table_name, existed=True),
        )
        _progress_done("table", table_name, "updated" if changed else "kept")

    # Resolve ${name} variables (and the legacy $POD_MEMBER token) lazily and
    # once: member resolution costs a members.list call we skip for bundles that
    # carry no placeholders. Built HERE, before the first resource that can hold
    # a placeholder — agents and functions used to import ahead of this and so
    # never had theirs resolved, sending a literal "${...}" token to the API.
    apply_variables = _build_variable_applier(
        client,
        pod_sdk,
        source_dir=source_dir,
        var_overrides=variables,
        member_override=pod_member_id,
    )

    # Machines before the agents that run on one and the grants that name one.
    machine_dirs = _resource_dirs(source_dir, "machines")
    pod_machines = (
        {str(item.get("name")): item for item in _pod_machines(client, pod_id)}
        if machine_dirs
        else {}
    )
    existing_machines = set(pod_machines)
    refused, could_not_ask = check_machines_against_policy(
        client, pod_id, machine_dirs, pod_machines
    )
    issues.extend(refused)
    for resource_dir in machine_dirs:
        machine_name = resource_dir.name
        payload = apply_variables(
            load_resource_payload(resource_dir, machine_name, resource_type="machines")
        )
        fields = {
            key: payload.get(key) for key in ("size", "run_slots", "display_name")
        }
        if machine_name in existing_machines:
            if not upsert:
                raise ValueError(
                    f"Machine already exists and --no-upsert was requested: {machine_name}"
                )
            _progress_start("machine", machine_name, "updating")
            client.machines.update(machine_name, pod_id=pod_id, **fields)
            summary["machines"].append(f"updated:{machine_name}")
            _progress_done("machine", machine_name, "updated")
        else:
            _progress_start("machine", machine_name, "creating")
            client.machines.create(
                machine_name,
                pod_id=pod_id,
                template=payload.get("template"),
                **fields,
            )
            summary["machines"].append(f"created:{machine_name}")
            _progress_done("machine", machine_name, "created")

    # Grants reference resources by name, and may point at workflows, apps,
    # schedules, or folders that import later than agents/functions. Collect
    # permission payloads here and apply them in one pass at the end.
    pending_permissions: list[tuple[str, str, dict[str, Any]]] = []

    existing_functions = _build_existing_map(
        list_items(pod_sdk.functions.list(limit=1000))
    )
    for resource_dir in _resource_dirs(source_dir, "functions"):
        function_name = resource_dir.name
        payload, permissions_payload = _split_resource_permissions_payload(
            load_resource_payload(
                resource_dir, function_name, resource_type="functions"
            )
        )
        payload = _sanitize_function_payload_for_import(apply_variables(payload))
        permissions_payload = _resolve_grant_permissions(
            apply_variables,
            permissions_payload,
            kind="function",
            name=function_name,
            left_out=connectors_left_out,
        )
        if function_name in existing_functions:
            if not upsert:
                raise ValueError(
                    f"Function already exists and --no-upsert was requested: {function_name}"
                )
            _progress_start("function", function_name, "updating")
            live = to_plain(pod_sdk.functions.get(function_name))
            update_payload = _function_update_payload(payload, live)
            if "config" in update_payload and live.get("config"):
                console.print(
                    f"[yellow]warning[/yellow] {config_overwrite_note(function_name)}"
                )
            if update_payload and live.get("revision_hash"):
                update_payload["expected_revision_hash"] = live["revision_hash"]
            after = live
            if update_payload:
                after = to_plain(
                    pod_sdk.functions.update(
                        function_name,
                        build_request(
                            UpdateFunctionRequest,
                            update_payload,
                            context=f"function {function_name}",
                            strict=True,
                        ),
                    )
                )
            entry = _function_update_entry(
                pod_sdk,
                function_name,
                live,
                after,
                {
                    key: value
                    for key, value in update_payload.items()
                    if key != "expected_revision_hash"
                },
            )
            summary["functions"].append(entry)
            record_part(
                "FUNCTION",
                function_name,
                origin=origin_of(origins, "FUNCTION", function_name, existed=True),
                resource_id=live.get("id"),
            )
            _progress_done("function", function_name, entry.partition(":")[0])
        else:
            _progress_start("function", function_name, "creating")
            pod_sdk.functions.create(
                build_request(
                    CreateFunctionRequest,
                    payload,
                    context=f"function {function_name}",
                    strict=True,
                )
            )
            summary["functions"].append(f"created:{function_name}")
            record_part("FUNCTION", function_name, origin="created")
            _progress_done("function", function_name, "created")
        if permissions_payload is not None:
            pending_permissions.append(("function", function_name, permissions_payload))

    existing_agents = _build_existing_map(list_items(pod_sdk.agents.list(limit=1000)))
    for resource_dir in _resource_dirs(source_dir, "agents"):
        agent_name = resource_dir.name
        payload, permissions_payload = _split_resource_permissions_payload(
            load_resource_payload(resource_dir, agent_name)
        )
        payload = _sanitize_agent_payload_for_import(apply_variables(payload))
        permissions_payload = _resolve_grant_permissions(
            apply_variables,
            permissions_payload,
            kind="agent",
            name=agent_name,
            left_out=connectors_left_out,
        )
        if agent_name in existing_agents:
            if not upsert:
                raise ValueError(
                    f"Agent already exists and --no-upsert was requested: {agent_name}"
                )
            _progress_start("agent", agent_name, "updating")
            existing_agent = to_plain(pod_sdk.agents.get(agent_name))
            update_payload = _prepare_agent_update_payload(payload, existing_agent)
            if update_payload:
                pod_sdk.agents.update(
                    agent_name,
                    build_request(
                        UpdateAgentRequest,
                        update_payload,
                        context=f"agent {agent_name}",
                        strict=True,
                    ),
                )
            summary["agents"].append(f"updated:{agent_name}")
            record_part(
                "AGENT",
                agent_name,
                origin=origin_of(origins, "AGENT", agent_name, existed=True),
            )
            _progress_done("agent", agent_name, "updated")
        else:
            _progress_start("agent", agent_name, "creating")
            pod_sdk.agents.create(
                build_request(
                    CreateAgentRequest,
                    payload,
                    context=f"agent {agent_name}",
                    strict=True,
                )
            )
            summary["agents"].append(f"created:{agent_name}")
            record_part("AGENT", agent_name, origin="created")
            _progress_done("agent", agent_name, "created")
        if permissions_payload is not None:
            pending_permissions.append(("agent", agent_name, permissions_payload))

    apps = _build_existing_map(list_items(pod_sdk.apps.list(limit=1000)))
    # What the pod had before this import: a pod with apps of its own keeps
    # opening where it did (`carry_home_app`).
    apps_before = set(apps)
    for resource_dir in _resource_dirs(source_dir, "apps"):
        app_name = resource_dir.name
        payload = _sanitize_app_payload_for_import(
            apply_variables(
                load_resource_payload(resource_dir, app_name, resource_type="apps")
            )
        )
        app_exists = app_name in apps
        if app_exists:
            if not upsert:
                raise ValueError(
                    f"App already exists and --no-upsert was requested: {app_name}"
                )
            _progress_start("app", app_name, "updating")
            _update_app_with_conflict_retry(
                client,
                pod_id=pod_id,
                app_name=app_name,
                payload=payload,
            )
            summary["apps"].append(f"updated:{app_name}")
            _progress_done("app", app_name, "updated")
        else:
            _progress_start("app", app_name, "creating")
            action = _create_or_update_app(
                client,
                pod_id=pod_id,
                app_name=app_name,
                payload=payload,
                app_exists=False,
            )
            summary["apps"].append(f"{action}:{app_name}")
            _progress_done("app", app_name, "created")
        record_part(
            "APP",
            app_name,
            origin=origin_of(origins, "APP", app_name, existed=app_exists),
        )

        source_subdir = resource_dir / "source"
        html_file = resource_dir / "html.html"
        dist_archive_file = resource_dir / "dist.zip"
        if source_subdir.exists():
            _progress_start("app", app_name, "deploying bundle")
            deploy_app_bundle(
                client,
                pod_id=pod_id,
                app_name=app_name,
                source_dir=source_subdir,
                ensure_exists=False,
                target_env=app_env,
            )
            _progress_done("app", app_name, "deployed bundle")
        elif dist_archive_file.exists() or html_file.exists():
            dist_archive_path = _build_app_bundle(
                resource_dir,
                stream_output=True,
            )
            _progress_start("app", app_name, "uploading bundle")
            # A no-build app's files ARE its source: there is no build step that
            # turns one tree into another, so the same archive is both. Uploading
            # only the dist left the pod with no source archive, and export falls
            # back to writing `dist.zip` when there is none — so `html.html` went
            # in and a dist zip came out, and the next import had nothing to edit.
            # A Vite app is the case where the two genuinely differ, and it takes
            # the `source/` branch above, which uploads both.
            pod_sdk.apps.upload_bundle(
                app_name,
                source_archive=dist_archive_path,
                dist_archive=dist_archive_path,
            )
            _progress_done("app", app_name, "uploaded bundle")

    workflow_dirs = _resource_dirs(source_dir, "workflows")
    existing_workflows = (
        _build_existing_map(list_items(pod_sdk.workflows.list(limit=1000)))
        if workflow_dirs
        else {}
    )
    for resource_dir in workflow_dirs:
        workflow_name = resource_dir.name
        payload = apply_variables(load_resource_payload(resource_dir, workflow_name))
        metadata_payload = _strip_keys(payload, {"name", "nodes", "edges"})
        graph_start = payload.get("start")

        if workflow_name in existing_workflows:
            if not upsert:
                raise ValueError(
                    f"Workflow already exists and --no-upsert was requested: {workflow_name}"
                )
            _progress_start("workflow", workflow_name, "updating")
            pod_sdk.workflows.update(
                workflow_name,
                build_request(
                    WorkflowUpdateRequest,
                    metadata_payload,
                    context=f"workflow {workflow_name}",
                    strict=True,
                ),
            )
            action = "updated"
        else:
            create_payload = {"name": workflow_name, **metadata_payload}
            _progress_start("workflow", workflow_name, "creating")
            pod_sdk.workflows.create(
                build_request(
                    WorkflowCreateRequest,
                    create_payload,
                    context=f"workflow {workflow_name}",
                    strict=True,
                )
            )
            action = "created"

        graph_payload: dict[str, Any] = {
            "nodes": payload.get("nodes") or [],
            "edges": payload.get("edges") or [],
        }
        if graph_start is not None:
            graph_payload["start"] = graph_start
        pod_sdk.workflows.update_graph(workflow_name, graph_payload)
        summary["workflows"].append(f"{action}:{workflow_name}")
        record_part(
            "WORKFLOW",
            workflow_name,
            origin=origin_of(
                origins, "WORKFLOW", workflow_name, existed=action == "updated"
            ),
        )
        _progress_done("workflow", workflow_name, action)

    schedule_dirs = _resource_dirs(source_dir, "schedules")
    existing_schedules = (
        _build_existing_schedule_map(list_items(pod_sdk.schedules.list(limit=1000)))
        if schedule_dirs
        else {}
    )
    for resource_dir in schedule_dirs:
        schedule_name = resource_dir.name
        raw_schedule = load_resource_payload(resource_dir, schedule_name)
        payload, dropped_filter = without_time_schedule_filter(
            apply_variables(raw_schedule)
        )
        if dropped_filter:
            console.print(
                f"[yellow]schedule[/yellow] {schedule_name}: a time schedule's "
                "filter was left out, because nothing would ever ask it"
            )
        if is_past_one_time_schedule(payload):
            console.print(
                f"[yellow]schedule[/yellow] {schedule_name}: runs once, at a "
                "time that has passed; not imported"
            )
            continue
        payload.setdefault("name", schedule_name)
        existing = existing_schedules.get(schedule_name)
        if not existing:
            listening, account_note = _deprecated_schedule_account(
                raw_schedule, payload, schedule_name
            )
            if account_note:
                console.print(f"[yellow]warning[/yellow] {account_note}")
            if listening is None:
                summary["schedules"].append(f"skipped:{schedule_name}")
                continue
        existing_id = str(existing.get("id") or "") if existing else ""
        if existing and existing_id:
            if not upsert:
                raise ValueError(
                    f"Schedule already exists and --no-upsert was requested: {schedule_name}"
                )
            _progress_start("schedule", schedule_name, "updating")
            pod_sdk.schedules.update(
                existing_id,
                build_request(
                    UpdateScheduleRequest,
                    _schedule_update_fields(payload),
                    context=f"schedule {schedule_name}",
                    strict=True,
                ),
            )
            summary["schedules"].append(f"updated:{schedule_name}")
            record_part(
                "SCHEDULE",
                schedule_name,
                origin=origin_of(origins, "SCHEDULE", schedule_name, existed=True),
            )
            _progress_done("schedule", schedule_name, "updated")
        else:
            _progress_start("schedule", schedule_name, "creating")
            created = _create_schedule_from_payload(
                client,
                pod_id=pod_id,
                payload=payload,
            )
            created_name = str(
                created.get("name") or created.get("id") or schedule_name
            )
            summary["schedules"].append(f"created:{created_name}")
            record_part("SCHEDULE", created_name, origin="created")
            _progress_done("schedule", schedule_name, "created")

    surface_dirs = _resource_dirs(source_dir, "surfaces")
    # Surfaces are addressed by their pod-unique name (defaulting to the
    # lowercased platform), the same key the server-side applier upserts on.
    existing_surface_names = (
        {
            _surface_name_from_payload(to_plain(item), "")
            for item in list_items(pod_sdk.surfaces.list(limit=100))
        }
        if surface_dirs
        else set()
    )
    for resource_dir in surface_dirs:
        surface_name = resource_dir.name
        raw_surface = load_resource_payload(resource_dir, surface_name)
        # Never opened by an import (the plan already said so, per surface):
        # an upsert onto an existing surface may narrow it, never widen it.
        payload, _closed = surface_without_outsider_access(
            apply_variables(raw_surface), surface_name
        )
        # An app it features must be deployed here, or the server refuses the
        # surface; one still building is left out with a warning instead.
        payload, app_warnings = surface_without_unready_apps(
            payload,
            surface_name,
            {
                app_name
                for app_name in surface_app_names(payload)
                if _app_is_ready(pod_sdk, app_name)
            },
        )
        for app_warning in app_warnings:
            console.print(f"[yellow]warning[/yellow] {app_warning}")
        platform = _surface_platform_from_payload(payload, surface_name)
        surface_key = _surface_name_from_payload(payload, surface_name)
        exists = surface_key in existing_surface_names
        if exists and not upsert:
            raise ValueError(
                f"Surface already exists and --no-upsert was requested: {surface_key}"
            )
        action = "updated" if exists else "created"
        _progress_start("surface", surface_name, "upserting")
        body = _surface_upsert_body(payload)
        account_warning = _deprecated_surface_account(
            raw_surface, payload, body, surface_name, surface_key
        )
        if account_warning:
            console.print(f"[yellow]warning[/yellow] {account_warning}")
        pod_sdk.surfaces.upsert(surface_key, {**body, "platform": platform})
        summary["surfaces"].append(f"{action}:{surface_name}")
        record_part(
            "SURFACE",
            surface_key,
            origin=origin_of(origins, "SURFACE", surface_key, existed=exists),
        )
        _progress_done("surface", surface_name, action)

    summary["files"].extend(
        _import_pod_files(client, pod_id, source_dir, with_files=with_files)
    )

    for kind, resource_name, permissions_payload in pending_permissions:
        grants = [
            grant
            for grant in (permissions_payload or {}).get("grants", [])
            if isinstance(grant, dict)
        ]
        # An empty grants list is a deliberate "revoke everything". That is fine
        # for a resource this bundle just created (it had nothing), but on an
        # upsert it strips a live workload's access — and `<resource> init`
        # scaffolds exactly that shape, so re-authoring an existing workload from
        # a fresh scaffold would silently disable it. Say so before doing it.
        if not grants:
            api = pod_sdk.agents if kind == "agent" else pod_sdk.functions
            try:
                had = len(to_plain(api.permissions(resource_name)).get("grants") or [])
            except Exception:  # noqa: BLE001 — advisory only, never block the import
                had = 0
            if had:
                console.print(
                    f"[yellow]warning[/yellow] {kind} '{resource_name}': the bundle "
                    f"declares an EMPTY grants list, revoking all {had} existing "
                    "grant(s). Remove the `permissions` key to leave them alone."
                )
        targets = ", ".join(
            f"{grant.get('resource_type')}:{grant.get('resource_name')}"
            for grant in grants
        )
        detail = f"replacing permissions ({len(grants)} grant(s)"
        detail += f": {targets})" if targets else ")"
        _progress_start(kind, resource_name, detail)
        request = build_request(
            FunctionPermissionsReplaceRequest
            if kind == "function"
            else AgentPermissionsReplaceRequest,
            permissions_payload,
            context=f"{kind} {resource_name} permissions",
            strict=True,
        )
        api = pod_sdk.functions if kind == "function" else pod_sdk.agents
        api.replace_permissions(resource_name, request)
        summary[f"{kind}s"].append(f"permissions:{resource_name}:{len(grants)}")
        _progress_done(
            kind, resource_name, f"replaced permissions ({len(grants)} grant(s))"
        )

    # Last, so its measure counts the tables and rows applied above.
    summary["outcome"], owned_notes = carry_outcome(client, pod_id, owned_block)
    for note in owned_notes:
        console.print(f"[yellow]advisory[/yellow] {note}")
    summary["home_app"], home_notes = carry_home_app(
        client, pod_id, home_app, apps_before=apps_before
    )
    for note in home_notes:
        console.print(f"[yellow]advisory[/yellow] {note}")
    advisories = [*advisories, *owned_notes, *home_notes]

    part_dicts = [part.as_dict() for part in parts]
    late_notes: list[str] = []
    upgrade: dict[str, list[str]] | None = None
    recorded = False
    if key:
        record_note = record_install(
            pod_sdk, key, part_dicts, version=manifest_version(source_dir)
        )
        recorded = record_note is None
        if record_note:
            late_notes.append(record_note)
        if previous is not None:
            outcome = remove_dropped_parts(
                pod_sdk,
                key,
                previous,
                part_dicts,
                drop_data=drop_data,
                confirm=confirm_removal,
            )
            upgrade = outcome.as_dict()
            late_notes.extend(outcome.warnings)
    for note in late_notes:
        # A failed record is the one that costs later: say it in red.
        colour = "bold red" if note.startswith("RECORDING FAILED") else "yellow"
        console.print(f"[{colour}]warning[/{colour}] {note}")
    install_notes = [*([install_note] if install_note else []), *late_notes]

    return {
        "ok": True,
        "pod_id": pod_id,
        "source_dir": str(source_dir),
        "summary": summary,
        "advisories": advisories,
        "bundle_key": key,
        "parts": part_dicts,
        "recorded": recorded,
        "upgrade": upgrade,
        "warnings": install_notes,
    }
