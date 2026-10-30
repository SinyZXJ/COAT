"""Scoped replacement of existing scalar JSON fields, never graph structure.

Pointers follow RFC 6901 escaping (~0 and ~1). Version 1 traverses object keys
only: array indexing, root replacement, containers, add/remove, and arbitrary
JSON Patch operations are deliberately outside the invitation contract.
"""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path
import re

from coat.contracts import AdapterError, PreparedChange, PreparedTask, Write
from .files import (
    checked_snapshot,
    copy_path,
    read_source,
    require_no_assets,
    require_no_options,
    snapshot,
    text_value,
)


MAX_FIELDS = 32
MAX_STRING_LENGTH = 100_000
SCALAR_TYPES = {"string", "boolean", "integer", "number", "null"}
SCHEMA_KEYS = {"type", "enum", "minimum", "maximum", "minLength", "maxLength"}


def _pointer(value) -> list[str]:
    if (
        not isinstance(value, str)
        or not value.startswith("/")
        or len(value) > 1000
        or any(ord(char) < 32 for char in value)
        or re.search(r"~(?![01])", value)
    ):
        raise AdapterError("Use an absolute JSON Pointer to an existing object field.", "invalid_scope")
    text_value(value, "JSON Pointer")
    return [part.replace("~1", "/").replace("~0", "~") for part in value[1:].split("/")]


def _type(value) -> str:
    if value is None:
        return "null"
    if type(value) is bool:
        return "boolean"
    if type(value) is int:
        return "integer"
    if type(value) is float and math.isfinite(value):
        return "number"
    if isinstance(value, str):
        text_value(value, "Field value", MAX_STRING_LENGTH)
        return "string"
    raise AdapterError(
        "Only finite scalar field values are supported; containers cannot be replaced.", "invalid_field"
    )


def _matches(value, kind: str) -> bool:
    actual = _type(value)
    if kind == "number":
        return actual in {"number", "integer"}
    if kind == "integer":
        return actual == "integer" or (actual == "number" and value.is_integer())
    return actual == kind


def _equal(left, right) -> bool:
    # Python considers True == 1, while these are distinct JSON scalar types.
    if type(left) is bool or type(right) is bool:
        return type(left) is type(right) and left == right
    return left == right


def _finite_number(value) -> bool:
    return type(value) in {int, float} and (type(value) is int or math.isfinite(value))


def _schema(given, current) -> dict:
    current_type = _type(current)
    if given is None:
        given = {}
    if not isinstance(given, dict) or set(given) - SCHEMA_KEYS:
        raise AdapterError(
            "Field schemas support type, enum, numeric bounds, and string length bounds only.",
            "invalid_schema",
        )
    result = copy.deepcopy(given)
    kind = result.setdefault("type", current_type)
    if not isinstance(kind, str) or kind not in SCALAR_TYPES:
        raise AdapterError("A field schema must declare one scalar type.", "invalid_schema")
    for key in ("minimum", "maximum"):
        if key in result and (kind not in {"integer", "number"} or not _finite_number(result[key])):
            raise AdapterError("Numeric limits require a finite number field.", "invalid_schema")
    if "minimum" in result and "maximum" in result and result["minimum"] > result["maximum"]:
        raise AdapterError("A field minimum cannot exceed its maximum.", "invalid_schema")
    for key in ("minLength", "maxLength"):
        if key in result and (
            kind != "string" or type(result[key]) is not int or not 0 <= result[key] <= MAX_STRING_LENGTH
        ):
            raise AdapterError("String length limits must be integers from 0 to 100000.", "invalid_schema")
    if kind == "string":
        result.setdefault("maxLength", 4096)
    if result.get("minLength", 0) > result.get("maxLength", MAX_STRING_LENGTH):
        raise AdapterError("A field minLength cannot exceed its maxLength.", "invalid_schema")
    if "enum" in result:
        options = result["enum"]
        if not isinstance(options, list) or not 1 <= len(options) <= 100:
            raise AdapterError(
                "A field enum must contain between 1 and 100 scalar choices.", "invalid_schema"
            )
        for option in options:
            if not _matches(option, kind):
                raise AdapterError("Every enum choice must match its declared scalar type.", "invalid_schema")
    return result


def _validate_value(value, schema: dict) -> None:
    if not _matches(value, schema["type"]):
        raise AdapterError(f"The field requires a {schema['type']} value.", "invalid_field_type")
    if "enum" in schema and not any(_equal(value, option) for option in schema["enum"]):
        raise AdapterError("The field value is not one of the invited choices.", "invalid_field_value")
    if "minimum" in schema and value < schema["minimum"]:
        raise AdapterError("The field value is below its allowed minimum.", "invalid_field_value")
    if "maximum" in schema and value > schema["maximum"]:
        raise AdapterError("The field value is above its allowed maximum.", "invalid_field_value")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", MAX_STRING_LENGTH):
            raise AdapterError("The field text is outside its allowed length.", "invalid_field_value")


def _parse(data: bytes):
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise AdapterError("The source JSON contains duplicate object keys.", "invalid_source")
            result[key] = value
        return result

    def invalid_constant(_):
        raise AdapterError("The source JSON must contain finite numbers.", "invalid_source")

    try:
        document = json.loads(
            data.decode("utf-8-sig"), object_pairs_hook=unique_object, parse_constant=invalid_constant
        )
        if not isinstance(document, dict):
            raise AdapterError("The source JSON root must be an object.", "invalid_source")
        # json.loads can turn a valid-looking 1e999 into infinity without calling
        # parse_constant; encoding with allow_nan=False catches it everywhere.
        json.dumps(document, ensure_ascii=False, allow_nan=False).encode("utf-8")
        return document
    except (UnicodeError, ValueError, RecursionError) as exc:
        if isinstance(exc, AdapterError):
            raise
        raise AdapterError("The source must be valid, finite UTF-8 JSON.", "invalid_source") from exc


def _parent(document, pointer: str):
    parts = _pointer(pointer)
    current = document
    for part in parts[:-1]:
        if not isinstance(current, dict) or part not in current:
            raise AdapterError(
                "Invited paths must traverse existing object keys, not arrays.", "invalid_scope"
            )
        current = current[part]
    if not isinstance(current, dict) or parts[-1] not in current:
        raise AdapterError("An invited field does not exist, or traverses an array.", "invalid_scope")
    return current, parts[-1]


def _field(pointer, value, given_schema=None, label=None) -> dict:
    _pointer(pointer)
    field = {"path": pointer, "value": copy.deepcopy(value), "schema": _schema(given_schema, value)}
    if label is not None:
        field["label"] = text_value(label, "Field label", 120)
    return field


def _changed_paths(before, after, prefix="") -> set[str]:
    if isinstance(before, dict) and isinstance(after, dict):
        if set(before) != set(after):
            return {prefix}
        changed = set()
        for key in before:
            escaped = key.replace("~", "~0").replace("/", "~1")
            changed.update(_changed_paths(before[key], after[key], prefix + "/" + escaped))
        return changed
    if isinstance(before, list) and isinstance(after, list):
        if len(before) != len(after):
            return {prefix}
        changed = set()
        for i, (left, right) in enumerate(zip(before, after)):
            changed.update(_changed_paths(left, right, prefix + "/" + str(i)))
        return changed
    return set() if _equal(before, after) else {prefix}


class FieldsAdapter:
    kind = "json.fields"
    version = 1

    def prepare(self, config, assets, binding=None) -> PreparedTask:
        require_no_assets(assets)
        if not isinstance(config, dict):
            raise AdapterError("Field task configuration must be an object.", "invalid_config")
        if binding is None:
            if set(config) != {"fields"} or not isinstance(config["fields"], list):
                raise AdapterError("An unbound field task requires a fields list.", "invalid_config")
            fields = []
            for item in config["fields"]:
                if (
                    not isinstance(item, dict)
                    or not {"path", "value"} <= set(item)
                    or set(item) - {"path", "value", "schema", "label"}
                ):
                    raise AdapterError(
                        "Each field requires path and value, with optional schema and label.",
                        "invalid_config",
                    )
                fields.append(_field(item["path"], item["value"], item.get("schema"), item.get("label")))
            private = None
        else:
            if not isinstance(binding, dict) or set(config) - {"constraints", "labels"}:
                raise AdapterError(
                    "A bound field task accepts constraints and labels keyed by pointer.", "invalid_config"
                )
            pointers = binding.get("pointers")
            if not isinstance(pointers, list) or any(not isinstance(p, str) for p in pointers):
                raise AdapterError("The binding requires a list of invited JSON Pointers.", "invalid_scope")
            if len(set(pointers)) != len(pointers):
                raise AdapterError("Invited pointers must be unique.", "invalid_scope")
            constraints, labels = config.get("constraints", {}), config.get("labels", {})
            if (
                not isinstance(constraints, dict)
                or not isinstance(labels, dict)
                or set(constraints) - set(pointers)
                or set(labels) - set(pointers)
            ):
                raise AdapterError(
                    "Constraints and labels may refer only to invited pointers.", "invalid_scope"
                )
            path, data = read_source(binding.get("path"))
            original = _parse(data)
            fields = []
            for pointer in pointers:
                parent, key = _parent(original, pointer)
                fields.append(_field(pointer, parent[key], constraints.get(pointer), labels.get(pointer)))
            private = snapshot(path, data, pointers=list(pointers))
        if not 1 <= len(fields) <= MAX_FIELDS:
            raise AdapterError("Invite between 1 and 32 fields.", "invalid_scope")
        pointers = [field["path"] for field in fields]
        if len(set(pointers)) != len(pointers):
            raise AdapterError("Invited pointers must be unique.", "invalid_scope")
        values_schema = {
            "type": "object",
            "properties": {field["path"]: copy.deepcopy(field["schema"]) for field in fields},
            "required": pointers,
            "additionalProperties": False,
        }
        result_schema = {
            "type": "object",
            "properties": {"values": values_schema},
            "required": ["values"],
            "additionalProperties": False,
        }
        return PreparedTask(
            context={"fields": fields},
            result_schema=result_schema,
            workspace=self.kind,
            assets={},
            binding=private,
        )

    def validate_result(self, context, result, assets) -> None:
        require_no_assets(assets)
        if (
            not isinstance(result, dict)
            or set(result) != {"values"}
            or not isinstance(result["values"], dict)
        ):
            raise AdapterError(
                "Submit exactly one values object containing the invited fields.", "invalid_result"
            )
        fields = context["fields"]
        if set(result["values"]) != {field["path"] for field in fields}:
            raise AdapterError(
                "Return every invited field exactly once, without other paths.", "scope_violation"
            )
        for field in fields:
            _validate_value(result["values"][field["path"]], field["schema"])

    def plan(
        self, context, binding, result, assets, options, operation_id, export_dir: Path
    ) -> PreparedChange:
        require_no_options(options)
        self.validate_result(context, result, assets)
        fields, values = context["fields"], result["values"]
        pointers = [field["path"] for field in fields]
        checks = []
        changes = [
            {"path": field["path"], "before": field["value"], "after": values[field["path"]]}
            for field in fields
        ]
        summary = {
            "kind": self.kind,
            "changes": changes,
            "changed_paths": [
                change["path"] for change in changes if not _equal(change["before"], change["after"])
            ],
        }
        if binding is None:
            output = Path(export_dir) / "result.json"
            result_document = {"values": values}
            summary["scope"] = {"type": "standalone_fields", "allowed_paths": pointers}
        else:
            source, data, check = checked_snapshot(binding)
            if binding.get("pointers") != pointers:
                raise AdapterError("The field scope does not match the private binding.", "invalid_binding")
            original = _parse(data)
            result_document = copy.deepcopy(original)
            for field in fields:
                old_parent, key = _parent(original, field["path"])
                if not _equal(old_parent[key], field["value"]):
                    raise AdapterError(
                        "The original field values do not match the private snapshot.", "invalid_binding"
                    )
                parent, key = _parent(result_document, field["path"])
                parent[key] = copy.deepcopy(values[field["path"]])
            actual = _changed_paths(original, result_document)
            if not actual <= set(pointers):
                raise AdapterError(
                    "The proposed result changes content outside the invited fields.", "scope_violation"
                )
            output, checks = copy_path(source, operation_id), [check]
            summary["changed_paths"] = sorted(actual)
            summary["scope"] = {
                "type": "json_fields",
                "allowed_paths": pointers,
                "other_values_preserved": True,
                "formatting": "normalized_json",
            }
        data = (json.dumps(result_document, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode(
            "utf-8"
        )
        return PreparedChange(
            summary=summary,
            checks=checks,
            writes=[Write(path=output, data=data, media_type="application/json")],
        )

    def compose(self, selections, operation_id, export_dir):
        from .compose import same_source, unique_changes

        binding = same_source(selections)
        for item in selections:
            self.plan(
                item.context, item.binding, item.result, item.assets, item.options, operation_id, export_dir
            )
        values = unique_changes([i.result["values"] for i in selections])
        context = {"fields": [f for i in selections for f in i.context["fields"]]}
        merged = dict(binding, pointers=[f["path"] for f in context["fields"]])
        return self.plan(context, merged, {"values": values}, {}, {}, operation_id, export_dir)


Adapter = FieldsAdapter
