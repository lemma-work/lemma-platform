"""What an operation takes, said in a discovery hit.

A search hit used to be a name and a 120-character description, so an agent
that found the right operation still did not know its inputs. Asked to fetch
the detail first, it mostly did not -- it guessed. On a tau-bench run against
an MCP connector it guessed wrong 18 times (``name`` for ``customer_name``, an
object where the server takes a JSON string), each time paying a round trip
to read the schema off the validation error.

The schema is already in hand when a hit is built -- discovery reads the whole
operation row -- so naming the inputs costs no query. Names and types only,
and a bounded number of optional ones: the detail is still where an agent
reads descriptions, enums and nesting.

``OperationHit`` is not an API model. No route returns it, so it changes
neither the OpenAPI spec nor the SDKs; only the agent's search asks for it.
"""

from __future__ import annotations

from typing import TypedDict

from pydantic import Field

from app.modules.connectors.api.schemas.connector_operation_schemas import (
    OperationSummary,
)

# Composio and OpenAPI operations can take dozens of optional query
# parameters; a hit names the first few and says how many it left out.
MAX_OPTIONAL_PARAMETERS = 12


class ParameterOutline(TypedDict):
    """The inputs an operation takes, as ``"name: type"`` lines."""

    required: list[str]
    optional: list[str]


class OperationHit(OperationSummary):
    """A discovery hit with the inputs the operation takes."""

    parameters: ParameterOutline | None = Field(
        default=None,
        description="Input names with their JSON types, required and optional.",
    )


def _type_of(schema: object) -> str:
    if not isinstance(schema, dict):
        return "any"
    kind = schema.get("type")
    if isinstance(kind, str):
        return kind
    if isinstance(kind, list):
        return "|".join(str(part) for part in kind)
    if "enum" in schema:
        return "enum"
    if any(key in schema for key in ("anyOf", "oneOf")):
        return "union"
    return "any"


def parameter_outline(input_schema: object) -> ParameterOutline | None:
    """``{"required": [...], "optional": [...]}`` as ``"name: type"`` lines,
    or None when the schema names no properties."""
    if not isinstance(input_schema, dict):
        return None
    properties = input_schema.get("properties")
    if not isinstance(properties, dict) or not properties:
        return None
    raw_required = input_schema.get("required")
    required_names = (
        {str(name) for name in raw_required}
        if isinstance(raw_required, list)
        else set()
    )
    required = [
        f"{name}: {_type_of(spec)}"
        for name, spec in properties.items()
        if name in required_names
    ]
    optional = [
        f"{name}: {_type_of(spec)}"
        for name, spec in properties.items()
        if name not in required_names
    ]
    if len(optional) > MAX_OPTIONAL_PARAMETERS:
        left_out = len(optional) - MAX_OPTIONAL_PARAMETERS
        optional = [*optional[:MAX_OPTIONAL_PARAMETERS], f"+{left_out} more"]
    return ParameterOutline(required=required, optional=optional)
