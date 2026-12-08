"""Bundle format constants and manifest/file-layout helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .jsonc import loads_jsonc

#: The newest bundle format this code reads. 4 added
#: ``connectors/<slug>/<slug>.json``: a reader of 3 would skip that directory
#: and import everything that names those connectors bound to nothing, so a
#: reader refuses a newer format up front (:func:`check_format_version`)
#: rather than importing half of it.
FORMAT_VERSION = 4
#: The format a bundle declaring no pod connector is written as. Nothing else
#: changed in 4, so writing 4 for it would only lock out the readers of 3 that
#: read it whole (:func:`bundle_format_version`).
FORMAT_VERSION_WITHOUT_CONNECTORS = 3
# The bundle's root manifest file (pod metadata, contents scope, variables).
POD_MANIFEST_FILE = "pod.json"
# Legacy placeholder for a pod-member assignee; superseded by ${name} variables
# but still recognized on import so older templated bundles keep working.
POD_MEMBER_TOKEN = "$POD_MEMBER"
# Per-table row dump carried by `--with-data` (CSV, complex cells as JSON text).
TABLE_DATA_FILE = "data.csv"
_TABLE_DATA_CANDIDATES = ("data.csv", "data.jsonl", "data.json")
RAW_FILE_REF_KEY = "$file"
JSON_FILE_REF_KEY = "$json_file"
# Some app scaffolds write the manifest as `lemma.app.json` rather than
# `<name>.json`. Accept it as an alias so those bundles import without a rename.
APP_MANIFEST_ALIAS = "lemma.app.json"
# `connectors` comes first: every other resource may name a pod connector by
# its slug (a schedule or surface runs through one, a grant is on one), so an
# importer declares them before anything that refers to them.
RESOURCE_DIRS = (
    "connectors",
    "tables",
    "machines",
    "functions",
    "agents",
    "workflows",
    "schedules",
    "surfaces",
    "apps",
    "files",
)
EXPORTABLE_RESOURCE_DIRS = frozenset(RESOURCE_DIRS)
RESOURCE_DIR_ALIASES = {
    "connector": "connectors",
    "connectors": "connectors",
    "pod_connector": "connectors",
    "pod_connectors": "connectors",
    "table": "tables",
    "tables": "tables",
    "machine": "machines",
    "machines": "machines",
    "function": "functions",
    "functions": "functions",
    "agent": "agents",
    "agents": "agents",
    "workflow": "workflows",
    "workflows": "workflows",
    "schedule": "schedules",
    "schedules": "schedules",
    "surface": "surfaces",
    "surfaces": "surfaces",
    "app": "apps",
    "apps": "apps",
    "file": "files",
    "files": "files",
}
#: The row owner the platform adds to a table with row-level security.
ROW_OWNER_COLUMN = "user_id"
#: Names the platform keeps for itself on a table: the timestamps always, and
#: ``user_id`` only on a table with row-level security (``diff._is_system_table_column``).
SYSTEM_TABLE_COLUMNS = frozenset({"created_at", "updated_at", ROW_OWNER_COLUMN})

FILES_MANIFEST = ".files.json"


def _json_dump(data: Any) -> str:
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def _write_json(path: Path, data: Any) -> None:
    path.write_text(_json_dump(data), encoding="utf-8")


def _read_json(path: Path) -> dict[str, Any]:
    payload = loads_jsonc(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return payload


def _sanitize_resource_name(name: str) -> str:
    return name.strip()


def normalize_resource_dir_name(value: str) -> str:
    normalized = value.lower().strip().replace("-", "_")
    return RESOURCE_DIR_ALIASES.get(normalized, "")


def _record_export_contents(
    bundle_root: Path,
    *,
    included: set[str],
    excluded: set[str],
    names: set[str],
    with_data: bool,
    with_files: bool,
) -> dict[str, Any]:
    """Record the bundle's selective scope under ``pod.json -> contents``: which
    resource types/names it covers and whether it carries table rows (data.csv)
    and file bytes. On import this auto-enables seeding/upload; a re-export can
    refresh exactly this set."""
    pod_path = bundle_root / "pod.json"
    if not pod_path.is_file():
        return {}
    pod_data = _read_json(pod_path)
    contents: dict[str, Any] = {}
    if included:
        contents["resources"] = sorted(included)
    if excluded:
        contents["exclude"] = sorted(excluded)
    if names:
        contents["names"] = sorted(names)
    if with_data:
        contents["with_data"] = True
    if with_files:
        contents["with_files"] = True
    pod_data["contents"] = contents
    _write_json(pod_path, pod_data)
    return contents


def _read_export_contents(source_dir: Path) -> dict[str, Any]:
    """Read the ``contents`` block written by a manifest-aware export (empty for
    older bundles)."""
    pod_path = source_dir / "pod.json"
    if not pod_path.is_file():
        return {}
    contents = _read_json(pod_path).get("contents")
    return contents if isinstance(contents, dict) else {}


def _resolve_bundle_file_ref(raw_path: object, *, base_dir: Path) -> Path:
    """Resolve a sidecar reference without allowing it to escape its resource.

    Resolve symlinks as well as parent-directory segments before checking
    containment: lexical path checks alone can be bypassed by a symlink.

    Containment is checked before existence, so a path outside the resource is
    refused the same way whether or not it exists; otherwise the error would
    tell a bundle's author which files exist on the importer's disk. A missing
    file inside the resource still fails when it is read, as it always has.
    """
    if not isinstance(raw_path, str) or not raw_path:
        raise ValueError("Bundle file reference must be a non-empty path")

    resource_root = base_dir.resolve()
    resolved = (resource_root / raw_path).resolve()
    try:
        resolved.relative_to(resource_root)
    except ValueError:
        raise ValueError(
            f"Bundle file reference escapes its resource directory: {raw_path!r}"
        ) from None

    if resolved.exists() and not resolved.is_file():
        raise ValueError(f"Bundle file reference is not a file: {raw_path!r}")
    return resolved


def _resolve_file_refs(value: Any, *, base_dir: Path) -> Any:
    if isinstance(value, list):
        return [_resolve_file_refs(item, base_dir=base_dir) for item in value]
    if not isinstance(value, dict):
        return value
    if set(value.keys()) == {RAW_FILE_REF_KEY}:
        raw_path = _resolve_bundle_file_ref(value[RAW_FILE_REF_KEY], base_dir=base_dir)
        return raw_path.read_text(encoding="utf-8")
    if set(value.keys()) == {JSON_FILE_REF_KEY}:
        json_path = _resolve_bundle_file_ref(
            value[JSON_FILE_REF_KEY], base_dir=base_dir
        )
        return loads_jsonc(json_path.read_text(encoding="utf-8"))
    return {
        key: _resolve_file_refs(item, base_dir=base_dir) for key, item in value.items()
    }


def extract_large_text(
    payload: dict[str, Any],
    *,
    field_name: str,
    file_name: str,
    resource_dir: Path,
) -> dict[str, Any]:
    """Move a large text field out to a sidecar file, referenced by ``$file``.

    A function's ``code`` and an agent's ``instruction`` are the two that earn
    this: inline they turn a bundle's JSON into something no diff tool renders
    usefully.

    Here rather than in either exporter because both exporters need it and both
    had a copy. The backend's carried a comment calling itself "byte-identical
    to the CLI's" -- which was not quite true even as it was written, the two
    differing in a docstring and where they imported ``RAW_FILE_REF_KEY``, and
    was in any case a claim nothing checked. Its sibling
    ``normalize_file_folders`` had already drifted for real.
    """
    value = payload.get(field_name)
    if not isinstance(value, str):
        return payload
    (resource_dir / file_name).write_text(value, encoding="utf-8")
    next_payload = dict(payload)
    next_payload[field_name] = {RAW_FILE_REF_KEY: file_name}
    return next_payload


def normalize_file_folders(file_folders: list[str] | None) -> list[str]:
    """Folder paths, given a leading slash and de-duplicated, order preserved.

    Order is preserved so a caller's warnings come back in the order it asked.

    ``"/"`` is *kept* here and refused by the caller. That is the backend's
    behaviour and it is the better one: the CLI used to drop it silently in its
    own copy of this function, so `--folder /` exported nothing and said nothing
    about why. Both export the same bytes either way -- the backend refuses
    ``/`` a layer down -- so the whole of the difference was whether the person
    who typed it found out. Policy belongs where there is somewhere to put the
    warning.
    """
    if not file_folders:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for raw in file_folders:
        if not raw or not raw.strip():
            continue
        path = "/" + raw.strip().strip("/")
        if path in seen:
            continue
        seen.add(path)
        out.append(path)
    return out


def _resource_manifest_path(
    resource_dir: Path,
    resource_name: str,
    *,
    resource_type: str | None = None,
) -> Path | None:
    """Path to a resource directory's manifest JSON, or None if absent.

    The canonical name is `<resource_name>.json`. Apps additionally accept
    `lemma.app.json` as a fallback, since some app scaffolds write that name.
    """
    primary = resource_dir / f"{resource_name}.json"
    if primary.exists():
        return primary
    if resource_type == "apps":
        alias = resource_dir / APP_MANIFEST_ALIAS
        if alias.exists():
            return alias
    return None


def load_resource_payload(
    resource_dir: Path,
    resource_name: str,
    *,
    resource_type: str | None = None,
) -> dict[str, Any]:
    manifest_path = _resource_manifest_path(
        resource_dir, resource_name, resource_type=resource_type
    )
    if manifest_path is None:
        manifest_path = resource_dir / f"{resource_name}.json"
    raw = _read_json(manifest_path)
    if resource_type == "functions":
        _refuse_two_sources_of_code(raw, resource_dir, manifest_path)
    payload = _resolve_file_refs(raw, base_dir=resource_dir)
    if "tool_sets" in payload and "toolsets" not in payload:
        payload["toolsets"] = payload.pop("tool_sets")
    return payload


#: The sidecar an exported function's code is written to (``extract_large_text``).
FUNCTION_CODE_FILE = "code.py"


def _refuse_two_sources_of_code(
    raw: object, resource_dir: Path, manifest_path: Path
) -> None:
    """Fail when a function carries inline ``code`` *and* a ``code.py``.

    Only the inline string was ever read, so the sidecar beside it was dead --
    and it is the file an author opens and edits. The import then deployed the
    old inline code and said "updated". Two sources of one thing is a mistake
    in the bundle, and the only honest answer is to name both and stop.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("code"), str):
        return
    sidecar = resource_dir / FUNCTION_CODE_FILE
    if sidecar.is_file():
        raise ValueError(
            f'{manifest_path.name} has inline "code" and {FUNCTION_CODE_FILE} '
            f"is beside it; only one can be the function's code. Keep "
            f'{FUNCTION_CODE_FILE} and set "code": '
            f'{{"{RAW_FILE_REF_KEY}": "{FUNCTION_CODE_FILE}"}}, or delete '
            f"{FUNCTION_CODE_FILE}."
        )


def _looks_like_single_resource_dir(path: Path, resource_type: str) -> bool:
    if resource_type == "files":
        return False
    return (
        _resource_manifest_path(path, path.name, resource_type=resource_type)
        is not None
    )


def _parse_function_headers(code: str) -> dict[str, str]:
    headers: dict[str, str] = {}
    for line in code.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if not stripped.startswith("#"):
            break
        if ":" not in stripped:
            continue
        key, value = stripped[1:].split(":", 1)
        headers[key.strip()] = value.strip()
    return headers


def _file_path_key(parts: list[str]) -> str:
    return "/".join(parts)


def _bundle_folder_keys(files_root: Path) -> set[str]:
    keys: set[str] = set()
    if files_root.exists():
        for folder_dir in (path for path in files_root.rglob("*") if path.is_dir()):
            parts = list(folder_dir.relative_to(files_root).parts)
            if parts:
                keys.add(_file_path_key(parts))
    return keys


def check_format_version(pod_manifest: object) -> int:
    """The manifest's ``format_version``, or ``ValueError`` when it is newer
    than this code reads.

    A missing or unreadable version reads as 0: bundles written by hand, or
    before the field existed, are the oldest format and import as they did.
    """
    raw = pod_manifest.get("format_version") if isinstance(pod_manifest, dict) else None
    try:
        version = int(raw or 0)
    except TypeError, ValueError:
        raise ValueError(
            f"{POD_MANIFEST_FILE}: format_version must be a whole number, not {raw!r}"
        ) from None
    if version > FORMAT_VERSION:
        raise ValueError(
            f"This bundle is format {version}, and this version of Lemma reads up "
            f"to format {FORMAT_VERSION}. Update the Lemma CLI (or ask for the "
            "server to be updated) and import it again; importing it now would "
            "leave out what the newer format added."
        )
    return version


def bundle_format_version(bundle_root: Path) -> int:
    """The format to write in this bundle's ``pod.json``: 4 only when it
    declares a pod connector, the one thing a reader of 3 would leave out."""
    connectors = bundle_root / "connectors"
    declares = connectors.is_dir() and any(p.is_dir() for p in connectors.iterdir())
    return FORMAT_VERSION if declares else FORMAT_VERSION_WITHOUT_CONNECTORS
