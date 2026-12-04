"""A tiny JSON Schema validator (the subset the event schemas use) and schema loader.

Supported keywords: type (string, integer, number, boolean, array, object, null),
required, properties, additionalProperties (boolean), items, enum, minimum, minLength,
minItems. Unknown keywords are ignored.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List

SCHEMA_DIR = os.path.dirname(os.path.abspath(__file__))


def load_schema(name: str, version: int) -> Dict[str, Any]:
    """Load ``<name>.v<version>.schema.json`` from the schema directory."""
    path = os.path.join(SCHEMA_DIR, f"{name}.v{version}.schema.json")
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _is_type(value: Any, expected: str) -> bool:
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "null":
        return value is None
    raise ValueError(f"unsupported type in schema: {expected!r}")


def validate(instance: Any, schema: Dict[str, Any], path: str = "$") -> List[str]:
    """Return a list of error messages; empty when ``instance`` is valid."""
    errors: List[str] = []
    expected = schema.get("type")
    if expected is not None and not _is_type(instance, expected):
        return [f"{path}: expected {expected}, got {type(instance).__name__}"]
    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: {instance!r} is not one of {schema['enum']!r}")
    if isinstance(instance, str) and len(instance) < schema.get("minLength", 0):
        errors.append(f"{path}: shorter than {schema['minLength']}")
    if _is_type(instance, "number") and "minimum" in schema and instance < schema["minimum"]:
        errors.append(f"{path}: {instance!r} is below {schema['minimum']}")
    if isinstance(instance, dict):
        for name in schema.get("required", []):
            if name not in instance:
                errors.append(f"{path}: missing required property {name!r}")
        properties = schema.get("properties", {})
        for name, value in instance.items():
            if name in properties:
                errors.extend(validate(value, properties[name], f"{path}.{name}"))
            elif schema.get("additionalProperties", True) is False:
                errors.append(f"{path}: unexpected property {name!r}")
    if isinstance(instance, list):
        if len(instance) < schema.get("minItems", 0):
            errors.append(f"{path}: fewer than {schema['minItems']} items")
        if "items" in schema:
            for index, value in enumerate(instance):
                errors.extend(validate(value, schema["items"], f"{path}[{index}]"))
    return errors
