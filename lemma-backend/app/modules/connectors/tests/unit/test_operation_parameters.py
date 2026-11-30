"""A discovery hit's outline of what an operation takes."""

from __future__ import annotations

from app.modules.connectors.services.operation_parameters import (
    MAX_OPTIONAL_PARAMETERS,
    parameter_outline,
)


def test_required_and_optional_inputs_are_named_with_their_types():
    schema = {
        "type": "object",
        "properties": {
            "agent_tool_name": {"type": "string"},
            "arguments": {"type": "string"},
            "reason": {"type": ["string", "null"]},
            "mode": {"enum": ["fast", "slow"]},
            "target": {"anyOf": [{"type": "string"}, {"type": "integer"}]},
            "extra": {},
        },
        "required": ["agent_tool_name", "arguments"],
    }

    assert parameter_outline(schema) == {
        "required": ["agent_tool_name: string", "arguments: string"],
        "optional": [
            "reason: string|null",
            "mode: enum",
            "target: union",
            "extra: any",
        ],
    }


def test_a_long_tail_of_optional_inputs_is_cut_and_counted():
    schema = {
        "type": "object",
        "properties": {
            f"filter_{n}": {"type": "string"}
            for n in range(MAX_OPTIONAL_PARAMETERS + 5)
        },
    }

    outline = parameter_outline(schema)

    assert outline is not None
    assert len(outline["optional"]) == MAX_OPTIONAL_PARAMETERS + 1
    assert outline["optional"][-1] == "+5 more"


def test_a_schema_without_properties_says_nothing():
    assert parameter_outline({"type": "object"}) is None
    assert parameter_outline(None) is None
    assert parameter_outline({"type": "object", "properties": {}}) is None
