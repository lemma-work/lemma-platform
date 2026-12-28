"""Shared pod bundle format vocabulary for the Lemma CLI and backend.

Pure, stdlib-only helpers for the pod bundle directory format: layout
constants, JSONC parsing, table diffing, portable-variable handling,
per-resource payload normalization, and archive pack/extract.
"""

from __future__ import annotations

from .apply_fields import (
    GRANT_HOLDER_DIRS,
    POD_CONNECTOR_FIELDS,
    SCHEDULE_APPLY_FIELDS,
    SCHEDULE_BUNDLE_FIELDS,
    SURFACE_APPLY_FIELDS,
    BundleConnector,
    names_an_account,
    read_bundle_connector,
    surface_app_names,
    surface_without_outsider_access,
    surface_without_unready_apps,
    MACHINE_APPLY_FIELDS,
)
from .app_build import (
    APP_DIST_ARCHIVE,
    APP_DIST_SOURCE_DIGEST,
    APP_SOURCE_EXCLUDE_DIRS,
    app_source_digest,
    app_source_files,
    prebuilt_dist,
    read_dist_source_digest,
    write_dist_source_digest,
)
from .archive import extract_bundle, pack_bundle
from .diff import TableDiff, diff_table_columns
from .jsonc import loads_jsonc, strip_jsonc
from .layout import (
    APP_MANIFEST_ALIAS,
    EXPORTABLE_RESOURCE_DIRS,
    FILES_MANIFEST,
    FORMAT_VERSION,
    FORMAT_VERSION_WITHOUT_CONNECTORS,
    JSON_FILE_REF_KEY,
    POD_MANIFEST_FILE,
    POD_MEMBER_TOKEN,
    RAW_FILE_REF_KEY,
    RESOURCE_DIR_ALIASES,
    RESOURCE_DIRS,
    SYSTEM_TABLE_COLUMNS,
    TABLE_DATA_FILE,
    bundle_format_version,
    check_format_version,
    load_resource_payload,
    normalize_resource_dir_name,
)
from .workflow_schedules import (
    schedules_sharing_a_global_workflow,
    global_workflows_scheduled_twice,
)
from .normalize import (
    BundleValidationIssue,
    functions_open_to_contacts,
    surfaces_open_to_outsiders,
    outsider_access_notes,
    load_bundle_connectors,
    referenced_connector_slugs,
)

__all__ = [
    "APP_DIST_ARCHIVE",
    "APP_DIST_SOURCE_DIGEST",
    "APP_SOURCE_EXCLUDE_DIRS",
    "APP_MANIFEST_ALIAS",
    "EXPORTABLE_RESOURCE_DIRS",
    "FILES_MANIFEST",
    "FORMAT_VERSION",
    "FORMAT_VERSION_WITHOUT_CONNECTORS",
    "GRANT_HOLDER_DIRS",
    "JSON_FILE_REF_KEY",
    "POD_CONNECTOR_FIELDS",
    "MACHINE_APPLY_FIELDS",
    "POD_MANIFEST_FILE",
    "POD_MEMBER_TOKEN",
    "RAW_FILE_REF_KEY",
    "RESOURCE_DIR_ALIASES",
    "RESOURCE_DIRS",
    "SCHEDULE_APPLY_FIELDS",
    "SCHEDULE_BUNDLE_FIELDS",
    "SURFACE_APPLY_FIELDS",
    "SYSTEM_TABLE_COLUMNS",
    "TABLE_DATA_FILE",
    "BundleConnector",
    "BundleValidationIssue",
    "TableDiff",
    "app_source_digest",
    "app_source_files",
    "bundle_format_version",
    "check_format_version",
    "schedules_sharing_a_global_workflow",
    "diff_table_columns",
    "extract_bundle",
    "functions_open_to_contacts",
    "outsider_access_notes",
    "global_workflows_scheduled_twice",
    "load_bundle_connectors",
    "load_resource_payload",
    "prebuilt_dist",
    "read_dist_source_digest",
    "write_dist_source_digest",
    "loads_jsonc",
    "names_an_account",
    "surface_app_names",
    "surface_without_outsider_access",
    "surface_without_unready_apps",
    "surfaces_open_to_outsiders",
    "normalize_resource_dir_name",
    "pack_bundle",
    "read_bundle_connector",
    "referenced_connector_slugs",
    "strip_jsonc",
]
