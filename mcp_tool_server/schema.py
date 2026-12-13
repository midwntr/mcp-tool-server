from __future__ import annotations

import re
from typing import Any


class SchemaError(ValueError):
    def __init__(self, path: str, message: str):
        super().__init__(f"{path}: {message}")
        self.path = path
        self.message = message


def _type_matches(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def validate(value: Any, schema: dict[str, Any], path: str = "$") -> None:
    """Validate the JSON Schema subset used by the tool definitions."""
    expected_type = schema.get("type")
    if expected_type and not _type_matches(value, expected_type):
        raise SchemaError(path, f"expected {expected_type}")

    if "enum" in schema and value not in schema["enum"]:
        raise SchemaError(path, f"expected one of {schema['enum']}")

    if expected_type == "object":
        required = schema.get("required", [])
        for key in required:
            if key not in value:
                raise SchemaError(path, f"missing required property {key!r}")
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            extra = set(value) - set(properties)
            if extra:
                raise SchemaError(path, f"unexpected properties: {sorted(extra)}")
        for key, item in value.items():
            if key in properties:
                validate(item, properties[key], f"{path}.{key}")

    if expected_type == "array":
        items = schema.get("items")
        if items:
            for index, item in enumerate(value):
                validate(item, items, f"{path}[{index}]")
        if "minItems" in schema and len(value) < schema["minItems"]:
            raise SchemaError(path, f"expected at least {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            raise SchemaError(path, f"expected at most {schema['maxItems']} items")

    if expected_type == "string":
        if "minLength" in schema and len(value) < schema["minLength"]:
            raise SchemaError(path, f"expected at least {schema['minLength']} characters")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            raise SchemaError(path, f"expected at most {schema['maxLength']} characters")
        if "pattern" in schema and re.search(schema["pattern"], value) is None:
            raise SchemaError(path, f"does not match pattern {schema['pattern']}")

    if expected_type in {"integer", "number"}:
        if "minimum" in schema and value < schema["minimum"]:
            raise SchemaError(path, f"expected >= {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            raise SchemaError(path, f"expected <= {schema['maximum']}")
