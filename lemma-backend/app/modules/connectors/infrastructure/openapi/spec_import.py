"""Turn an OpenAPI spec into connector operation descriptors — no codegen.

The pure spec-walking helpers (``resolve_ref``/``deep_resolve_refs``/
``build_parameter_entry``/``pick_content_schema``/``prefers_binary_response`` …)
are ported from the vendored connector package's metadata generator (which
lives under ``scripts/`` and is not importable, and whose ``generate_metadata``/
``sanitize_spec`` are codegen-coupled and force request bodies to
``application/json`` — destroying multipart). We reimplement the walk here so it
is self-contained and multipart-preserving.

Output: for each selected operation, a flat ``input_schema`` the agent fills, an
``output_schema``, and an ``execution`` descriptor ({"kind": "http", ...}) consumed
by ``OpenApiHttpExecutor``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from collections.abc import Mapping
from typing import Any

from app.modules.connectors.domain.file_input import FILE_MARKER
from app.modules.connectors.infrastructure.openapi.raw_passthrough import (
    RAW_FOLLOW_REDIRECTS_SCHEMA,
)
from app.modules.connectors.infrastructure.openapi.spec_helpers import (
    build_parameter_entry,
    build_tool_name,
    pick_content_schema,
    pick_success_response,
    prefers_binary_response,
    resolve_once,
)

# --- descriptor building ----------------------------------------------------

_HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}

# Multipart-/binary-aware order — we must NOT collapse everything to JSON.
_BODY_PREFERRED_TYPES = [
    "application/json",
    "multipart/form-data",
    "application/x-www-form-urlencoded",
    "application/octet-stream",
    "*/*",
]
_RESPONSE_PREFERRED_TYPES = ["application/json", "*/*"]


@dataclass
class OpenAPIOperation:
    public_name: str
    display_name: str | None
    description: str | None
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] | None
    execution: dict[str, Any]
    tags: tuple[str, ...] = field(default_factory=tuple)


def _normalize_name(name: str) -> str:
    return name.strip().lower()


def _clean_description(text: str | None, fallback: str) -> str:
    if not text:
        return fallback
    compact = text.strip()
    for marker in ("\n\nArgs:", "\n\nReturns:", "\n\nRaises:"):
        if marker in compact:
            compact = compact.split(marker, 1)[0]
    compact = compact.split("\n\n", 1)[0]
    return " ".join(compact.split()) or fallback


def _file_input_schema(description: str) -> dict[str, Any]:
    """A file argument: a pod datastore path, inline base64, or raw text."""
    return {
        FILE_MARKER: True,
        "description": description,
        "oneOf": [
            {
                "type": "object",
                "properties": {
                    "pod_path": {
                        "type": "string",
                        "description": "Datastore path (e.g. /me/report.pdf) read server-side.",
                    }
                },
                "required": ["pod_path"],
                "additionalProperties": False,
            },
            {
                "type": "object",
                "properties": {
                    "base64": {
                        "type": "string",
                        "description": "Base64-encoded file bytes.",
                    }
                },
                "required": ["base64"],
                "additionalProperties": False,
            },
            {"type": "string", "description": "Raw text content."},
        ],
    }


def _binary_output_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "description": (
            "Binary result. When output_path is supplied a pod file reference is "
            "returned; otherwise base64-encoded content."
        ),
        "additionalProperties": True,
    }


def _output_path_schema() -> dict[str, Any]:
    return {
        "type": "string",
        "description": (
            "Optional datastore path (e.g. /me/out.tar.gz) to write the downloaded "
            "file to. If omitted, the content is returned base64-encoded."
        ),
    }


def _index_allowlist(
    allowlist: list[dict[str, Any]] | None,
) -> tuple[set[str], set[tuple[str, str]]]:
    ids: set[str] = set()
    paths: set[tuple[str, str]] = set()
    for entry in allowlist or []:
        op_id = entry.get("operation_id")
        if op_id:
            ids.add(op_id)
        method = entry.get("method")
        path = entry.get("path")
        if method and path:
            paths.add((method.upper(), path))
    return ids, paths


def _is_binary_property(schema: Any) -> bool:
    return isinstance(schema, dict) and schema.get("format") == "binary"


def _analyze_body(
    content_type: str,
    body_schema: dict[str, Any],
    override: dict[str, Any],
) -> tuple[list[str], list[str], dict[str, Any]]:
    """Return (binary_fields, form_fields, body_property_schema).

    ``binary_fields`` name payload keys whose values are files the executor must
    turn into raw bytes (from a pod path / base64 / text). ``form_fields`` are the
    remaining multipart form fields sent as-is.
    """
    normalized = (content_type or "").split(";", 1)[0].strip().lower()
    forced_binary = set(override.get("binary_body_fields") or [])

    if normalized == "application/json":
        # JSON bodies are sent verbatim; base64/binary strings inside are the
        # provider's concern (e.g. GitHub contents API), not ours to decode.
        return [], [], body_schema

    if (
        normalized == "application/x-www-form-urlencoded"
        and body_schema.get("type") == "object"
    ):
        # Every field is a scalar sent as a form value. Falling through to the
        # blob case below would declare the whole body a file and hand the
        # executor raw bytes -- which is what happened to all 89 of Slack's
        # POST operations, whose API is form-encoded RPC rather than REST.
        properties = dict(body_schema.get("properties") or {})
        return (
            [],
            list(properties),
            {
                "type": "object",
                "properties": properties,
                "required": body_schema.get("required", []),
                "additionalProperties": bool(
                    body_schema.get("additionalProperties", False)
                ),
            },
        )

    if normalized == "multipart/form-data" and body_schema.get("type") == "object":
        properties = dict(body_schema.get("properties") or {})
        binary_fields: list[str] = []
        form_fields: list[str] = []
        new_props: dict[str, Any] = {}
        for name, prop in properties.items():
            if _is_binary_property(prop) or name in forced_binary:
                binary_fields.append(name)
                new_props[name] = _file_input_schema(
                    f"File for multipart field '{name}'."
                )
            else:
                form_fields.append(name)
                new_props[name] = prop
        body_prop = {
            "type": "object",
            "properties": new_props,
            "required": body_schema.get("required", []),
            "additionalProperties": bool(
                body_schema.get("additionalProperties", False)
            ),
        }
        return binary_fields, form_fields, body_prop

    # octet-stream / */* / any other single-blob body: the whole body is a file.
    return ["body"], [], _file_input_schema("Raw file body for the request.")


@dataclass(frozen=True, slots=True)
class _Parameters:
    """The flattened parameter set of one operation, grouped by location."""

    properties: dict[str, Any]
    required: list[str]
    path_params: list[str]
    query_params: list[dict[str, Any]]
    header_params: list[str]


def _collect_parameters(
    spec: dict[str, Any],
    shared_parameters: list[Any],
    operation: dict[str, Any],
    drop_parameters: frozenset[str] = frozenset(),
) -> _Parameters:
    """Merge path-level and operation-level parameters, grouped by location.

    ``drop_parameters`` removes a name from every one of the four outputs. It is
    per-connector rather than global (``IGNORED_PARAMETER_NAMES`` is the global
    list) because the names worth dropping are the ones a provider declares but
    the executor supplies itself -- Slack's ``token``, which it accepts as a
    header or query parameter and which we always send as a bearer header.
    Leaving it in makes the tool schema ask an agent for a credential, and on
    the 112 Slack operations that mark it required, validation fails before the
    call is ever made.
    """
    properties: dict[str, Any] = {}
    required: list[str] = []
    path_params: list[str] = []
    query_params: list[dict[str, Any]] = []
    header_params: list[str] = []

    for raw in list(shared_parameters) + list(operation.get("parameters") or []):
        entry = build_parameter_entry(spec, raw)
        # Cookie parameters have no representation in the execution descriptor.
        if entry is None or entry["location"] == "cookie":
            continue
        name = entry["name"]
        if name in drop_parameters:
            continue
        schema = dict(entry["schema"])
        if entry.get("description") and "description" not in schema:
            schema["description"] = entry["description"]
        properties[name] = schema
        if entry["required"]:
            required.append(name)
        if entry["location"] == "path":
            path_params.append(name)
        elif entry["location"] == "query":
            query_params.append(
                {
                    "name": name,
                    "style": entry.get("style"),
                    "explode": entry.get("explode"),
                }
            )
        elif entry["location"] == "header":
            header_params.append(name)

    return _Parameters(
        properties=properties,
        required=required,
        path_params=path_params,
        query_params=query_params,
        header_params=header_params,
    )


def _collect_request_body(
    spec: dict[str, Any],
    operation: dict[str, Any],
    override: dict[str, Any],
    properties: dict[str, Any],
    required: list[str],
) -> dict[str, Any] | None:
    """Fold the request body into the input schema, describing how to send it."""
    request_body = operation.get("requestBody")
    if not request_body:
        return None
    request_body = resolve_once(spec, request_body)
    content = request_body.get("content") or {}
    forced_type = override.get("body_content_type")
    if forced_type:
        # A spec that lists only exotic media types for a body it will happily
        # accept as JSON. Gmail's send/insert/import routes declare twenty
        # `message/*` variants and no `application/json`, so the preference list
        # cannot help and the first entry wins -- `message/cpim`, which reads as
        # a single opaque blob. Naming the type here picks the schema the
        # provider actually documents and sends it as JSON.
        preferred = [forced_type, *_BODY_PREFERRED_TYPES]
    else:
        preferred = _BODY_PREFERRED_TYPES
    content_type, body_schema, _ = pick_content_schema(
        spec, content, preferred_types=preferred
    )
    if forced_type:
        content_type = forced_type
    binary_fields, form_fields, body_prop = _analyze_body(
        content_type, body_schema, override
    )
    properties["body"] = body_prop
    if request_body.get("required"):
        required.append("body")
    return {
        "content_type": content_type,
        "field": "body",
        "binary_fields": binary_fields,
        "form_fields": form_fields,
    }


def _resolve_response(
    spec: dict[str, Any],
    operation: dict[str, Any],
    override: dict[str, Any],
    *,
    op_id: str,
    path: str,
) -> tuple[bool, dict[str, Any] | None]:
    """Decide whether the response is binary, and what its schema is."""
    binary = bool(override.get("binary_response"))
    success = pick_success_response(operation)
    if success is None:
        return binary, {"type": "object", "additionalProperties": True}

    resp_content = resolve_once(spec, success).get("content") or {}
    if not binary:
        binary = prefers_binary_response(
            operation_id=op_id, path=path, content=resp_content
        )
    if binary:
        return True, _binary_output_schema()
    _, output_schema, _ = pick_content_schema(
        spec, resp_content, preferred_types=_RESPONSE_PREFERRED_TYPES
    )
    return False, output_schema


def _build_execution(
    *,
    method: str,
    path: str,
    server_url: str,
    params: "_Parameters",
    request_body_desc: dict[str, Any] | None,
    binary: bool,
    override: dict[str, Any],
    default_headers: dict[str, str] | None,
    response_envelope: Mapping[str, object] | None = None,
) -> dict[str, Any]:
    """The descriptor ``OpenApiHttpExecutor`` replays to make the call."""
    execution: dict[str, Any] = {
        "kind": "http",
        "mode": "openapi",
        "method": method,
        "path": path,
        "server_url": server_url,
        "path_params": params.path_params,
        "query_params": params.query_params,
        "header_params": params.header_params,
        "request_body": request_body_desc,
        "response": {"binary": binary},
    }
    # Path parameters whose value spans several URL segments (a git ref such as
    # `heads/main`). A spec cannot express this, so it comes from the override.
    multi_segment = [
        name
        for name in override.get("multi_segment_path_params") or []
        if name in params.path_params
    ]
    if multi_segment:
        execution["multi_segment_path_params"] = multi_segment
    # Path parameters with one sensible value the caller should not have to
    # supply. Gmail marks `userId` required on all 79 of its operations and the
    # only value anyone passes is "me"; a profile fetch calls with an empty
    # payload and would otherwise fail on a missing path parameter.
    param_defaults = {
        name: value
        for name, value in (override.get("path_param_defaults") or {}).items()
        if name in params.path_params
    }
    if param_defaults:
        execution["path_param_defaults"] = param_defaults
    if default_headers:
        execution["default_headers"] = dict(default_headers)
    if response_envelope:
        execution["response"]["envelope"] = dict(response_envelope)
    return execution


def _required_minus_defaults(
    required: list[str], defaults: Mapping[str, object]
) -> list[str]:
    """A parameter the descriptor fills in is not one the caller must supply."""
    if not defaults:
        return required
    return [name for name in required if name not in defaults]


def _build_operation(
    spec: dict[str, Any],
    *,
    server_url: str,
    path: str,
    method: str,
    operation: dict[str, Any],
    shared_parameters: list[Any],
    override: dict[str, Any],
    default_headers: dict[str, str] | None,
    drop_parameters: frozenset[str] = frozenset(),
    response_envelope: Mapping[str, object] | None = None,
) -> OpenAPIOperation:
    op_id = operation.get("operationId") or ""
    # Operation-level server override (e.g. GitHub asset uploads use
    # uploads.github.com rather than api.github.com).
    op_servers = operation.get("servers") or []
    if op_servers and isinstance(op_servers[0], dict) and op_servers[0].get("url"):
        server_url = op_servers[0]["url"].rstrip("/")
    public_name = _normalize_name(
        override.get("name") or build_tool_name(op_id, method, path)
    )
    display_name = operation.get("summary") or public_name
    description = override.get("description") or _clean_description(
        operation.get("summary") or operation.get("description"), public_name
    )

    params = _collect_parameters(
        spec, shared_parameters, operation, drop_parameters=drop_parameters
    )
    properties = dict(params.properties)
    required = list(params.required)

    request_body_desc = _collect_request_body(
        spec, operation, override, properties, required
    )
    binary, output_schema = _resolve_response(
        spec, operation, override, op_id=op_id, path=path
    )

    if binary:
        properties["output_path"] = _output_path_schema()

    input_schema: dict[str, Any] = {
        "type": "object",
        "title": public_name,
        "properties": properties,
        "additionalProperties": False,
    }
    required = _required_minus_defaults(
        required, override.get("path_param_defaults") or {}
    )
    if required:
        input_schema["required"] = required

    execution = _build_execution(
        method=method,
        path=path,
        server_url=server_url,
        params=params,
        request_body_desc=request_body_desc,
        binary=binary,
        override=override,
        default_headers=default_headers,
        response_envelope=response_envelope,
    )

    return OpenAPIOperation(
        public_name=public_name,
        display_name=display_name,
        description=description,
        input_schema=input_schema,
        output_schema=output_schema,
        execution=execution,
        tags=tuple(operation.get("tags") or ()),
    )


def build_operation_descriptors(
    spec: dict[str, Any],
    *,
    server_url: str,
    allowlist: list[dict[str, Any]] | None,
    overrides: dict[str, Any] | None = None,
    default_headers: dict[str, str] | None = None,
    drop_parameters: frozenset[str] | set[str] | None = None,
    response_envelope: Mapping[str, object] | None = None,
) -> list[OpenAPIOperation]:
    """Walk ``spec.paths`` and materialize operations.

    ``allowlist=None`` selects ALL operations (generic OpenAPI-URL connectors);
    a list (even empty) selects only the matching operationIds / method+path.

    ``drop_parameters`` and ``response_envelope`` are whole-connector facts, so
    they are arguments here rather than repeated in every override entry. See
    ``_collect_parameters`` and ``OpenApiHttpExecutor._handle_response``.
    """
    overrides = overrides or {}
    dropped = frozenset(drop_parameters or ())

    def selected(op_id: str, method: str, path: str) -> bool:
        return select_all or op_id in allowed_ids or (method, path) in allowed_paths

    select_all = allowlist is None
    allowed_ids, allowed_paths = _index_allowlist(allowlist)
    paths = spec.get("paths") or {}

    results: list[OpenAPIOperation] = []
    for path, path_item in paths.items():
        if not isinstance(path_item, dict):
            continue
        shared_parameters = path_item.get("parameters") or []
        for raw_method, operation in path_item.items():
            method = raw_method.upper()
            if method not in _HTTP_METHODS or not isinstance(operation, dict):
                continue
            op_id = operation.get("operationId") or ""
            if not selected(op_id, method, path):
                continue
            override = overrides.get(op_id) or overrides.get(f"{method} {path}") or {}
            results.append(
                _build_operation(
                    spec,
                    server_url=server_url,
                    path=path,
                    method=method,
                    operation=operation,
                    shared_parameters=shared_parameters,
                    override=override,
                    default_headers=default_headers,
                    drop_parameters=dropped,
                    response_envelope=response_envelope,
                )
            )
    return results


def build_raw_passthrough(
    connector_id: str,
    *,
    server_url: str,
    name: str | None = None,
    default_headers: dict[str, str] | None = None,
) -> OpenAPIOperation:
    """A generic authenticated HTTP passthrough for the connector's API."""
    public_name = _normalize_name(name or f"{connector_id}_http_request")
    input_schema = {
        "type": "object",
        "title": public_name,
        "properties": {
            "method": {
                "type": "string",
                "enum": ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"],
                "description": "HTTP method.",
            },
            "path": {
                "type": "string",
                "description": f"Path relative to {server_url}, e.g. /repos/{{owner}}/{{repo}}.",
            },
            "query": {"type": "object", "additionalProperties": True},
            "headers": {"type": "object", "additionalProperties": {"type": "string"}},
            "body": {
                "description": "JSON body (object), or a file object ({pod_path}/{base64}) for uploads."
            },
            "output_path": _output_path_schema(),
            "follow_redirects": RAW_FOLLOW_REDIRECTS_SCHEMA,
        },
        "required": ["method", "path"],
        "additionalProperties": False,
    }
    execution = {"kind": "http", "mode": "raw", "server_url": server_url}
    if default_headers:
        execution["default_headers"] = dict(default_headers)
    return OpenAPIOperation(
        public_name=public_name,
        display_name=public_name,
        description=f"Perform an arbitrary authenticated request against the {connector_id} API.",
        input_schema=input_schema,
        output_schema={"type": "object", "additionalProperties": True},
        execution=execution,
    )
