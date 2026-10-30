"""A deliberately small, closed JSON Schema subset for contribution results."""

import math

KEYS = {
    "type",
    "properties",
    "required",
    "additionalProperties",
    "items",
    "enum",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "minimum",
    "maximum",
    "title",
    "description",
}
TYPES = {"object", "array", "string", "number", "integer", "boolean", "null"}
COMMON = {"type", "enum", "title", "description"}
TYPE_KEYS = {
    "object": {"properties", "required", "additionalProperties"},
    "array": {"items", "minItems", "maxItems"},
    "string": {"minLength", "maxLength"},
    "number": {"minimum", "maximum"},
    "integer": {"minimum", "maximum"},
    "boolean": set(),
    "null": set(),
}


def _number(value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _equal(first, second):
    if _number(first) and _number(second):
        return first == second
    if type(first) is not type(second):
        return False
    if isinstance(first, list):
        return len(first) == len(second) and all(_equal(a, b) for a, b in zip(first, second))
    if isinstance(first, dict):
        return first.keys() == second.keys() and all(_equal(first[k], second[k]) for k in first)
    return first == second


def check_schema(schema, depth=0):
    if depth > 20 or not isinstance(schema, dict) or set(schema) - KEYS:
        raise ValueError("Unsupported or excessively nested result schema.")
    if not isinstance(schema.get("type"), str) or schema["type"] not in TYPES:
        raise ValueError("Every result schema node requires one supported type.")
    if set(schema) - COMMON - TYPE_KEYS[schema["type"]]:
        raise ValueError("Result schema contains keywords that do not apply to its type.")
    for name in ("title", "description"):
        if name in schema and not isinstance(schema[name], str):
            raise ValueError(f"Schema {name} must be text.")
    for name in ("minLength", "maxLength", "minItems", "maxItems"):
        if name in schema and (type(schema[name]) is not int or schema[name] < 0):
            raise ValueError(f"Schema {name} must be a nonnegative integer.")
    for name in ("minimum", "maximum"):
        if name in schema and not _number(schema[name]):
            raise ValueError(f"Schema {name} must be finite.")
    for lower, upper in (("minLength", "maxLength"), ("minItems", "maxItems"), ("minimum", "maximum")):
        if lower in schema and upper in schema and schema[lower] > schema[upper]:
            raise ValueError(f"Schema {lower} must not exceed {upper}.")
    if "enum" in schema and (not isinstance(schema["enum"], list) or not schema["enum"]):
        raise ValueError("Schema enum must be a nonempty array.")
    if schema["type"] == "object":
        properties, required = schema.get("properties", {}), schema.get("required", [])
        if not isinstance(properties, dict) or not all(isinstance(k, str) for k in properties):
            raise ValueError("Schema properties must be an object.")
        if not isinstance(required, list) or not all(
            isinstance(k, str) and k in properties for k in required
        ):
            raise ValueError("Required fields must name declared properties.")
        if type(schema.get("additionalProperties")) is not bool:
            raise ValueError("Object schemas must explicitly set boolean additionalProperties.")
        for child in properties.values():
            check_schema(child, depth + 1)
    if schema["type"] == "array":
        check_schema(schema.get("items"), depth + 1)


def validate(schema, value, path="result"):
    kind = schema["type"]
    valid = {
        "object": lambda: isinstance(value, dict),
        "array": lambda: isinstance(value, list),
        "string": lambda: isinstance(value, str),
        "boolean": lambda: type(value) is bool,
        "integer": lambda: (
            type(value) is int or (type(value) is float and math.isfinite(value) and value.is_integer())
        ),
        "number": lambda: _number(value),
        "null": lambda: value is None,
    }[kind]()
    if not valid:
        raise ValueError(f"{path} must be {kind}.")
    if "enum" in schema and not any(_equal(value, option) for option in schema["enum"]):
        raise ValueError(f"{path} is not an allowed value.")
    if kind == "object":
        properties = schema.get("properties", {})
        if (not schema["additionalProperties"] and set(value) - set(properties)) or set(
            schema.get("required", [])
        ) - set(value):
            raise ValueError(f"{path} contains unknown fields or lacks required fields.")
        for name, child in value.items():
            if name in properties:
                validate(properties[name], child, f"{path}.{name}")
    elif kind == "array":
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", float("inf")):
            raise ValueError(f"{path} has an invalid item count.")
        for index, child in enumerate(value):
            validate(schema["items"], child, f"{path}[{index}]")
    elif kind == "string":
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", float("inf")):
            raise ValueError(f"{path} has an invalid text length.")
    elif kind in ("number", "integer"):
        if value < schema.get("minimum", -float("inf")) or value > schema.get("maximum", float("inf")):
            raise ValueError(f"{path} is outside the allowed range.")
