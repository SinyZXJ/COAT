"""Scope enforcement for real scene JSON, including hostile path requests."""

import copy
import json
from pathlib import Path
import tempfile
import unittest

from coat.adapters.fields import FieldsAdapter
from coat.contracts import AdapterError, Asset


class FieldsAdapterTests(unittest.TestCase):
    def setUp(self):
        runtime = Path(__file__).resolve().parents[1] / ".coat"
        runtime.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="adapter-test-", dir=runtime)
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.source = self.directory / "scene.json"
        self.original = {
            "nodes": {
                "door": {"label": "Unknown", "traversable": False, "confidence": 0.2},
                "private": {"label": "HIDDEN_SENTINEL", "position": [1, 2, 3]},
            },
            "edges": [{"from": "door", "to": "private"}],
            "a/b": {"x~y": 7},
        }
        self.original_bytes = json.dumps(self.original, ensure_ascii=False, indent=4).encode()
        self.source.write_bytes(self.original_bytes)
        self.adapter = FieldsAdapter()
        self.pointers = ["/nodes/door/label", "/nodes/door/traversable", "/nodes/door/confidence"]
        self.config = {
            "constraints": {
                "/nodes/door/label": {"type": "string", "enum": ["Exit", "Entrance"], "maxLength": 20},
                "/nodes/door/traversable": {"type": "boolean"},
                "/nodes/door/confidence": {"type": "number", "minimum": 0, "maximum": 1},
            },
            "labels": {"/nodes/door/label": "Door label"},
        }
        self.task = self.adapter.prepare(
            self.config, {}, {"path": str(self.source), "pointers": self.pointers}
        )
        self.result = {
            "values": {
                "/nodes/door/label": "Exit",
                "/nodes/door/traversable": True,
                "/nodes/door/confidence": 0.9,
            }
        }

    def plan(self, result=None):
        return self.adapter.plan(
            self.task.context,
            self.task.binding,
            result or self.result,
            {},
            {},
            "operation-1",
            self.directory / "export",
        )

    def test_public_fields_hide_other_source_content_and_location(self):
        public = json.dumps(
            {
                "context": self.task.context,
                "schema": self.task.result_schema,
                "workspace": self.task.workspace,
                "assets": self.task.assets,
            }
        )
        self.assertNotIn("HIDDEN_SENTINEL", public)
        self.assertNotIn(str(self.source), public)
        self.assertNotIn("source_snapshot", public)
        self.assertEqual([f["path"] for f in self.task.context["fields"]], self.pointers)
        schema = self.task.result_schema["properties"]["values"]
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(set(schema["required"]), set(self.pointers))

    def test_real_plan_only_changes_invited_values_and_never_writes(self):
        change = self.plan()
        result = json.loads(change.writes[0].data)
        expected = copy.deepcopy(self.original)
        expected["nodes"]["door"].update(label="Exit", traversable=True, confidence=0.9)
        self.assertEqual(result, expected)
        self.assertEqual(result["nodes"]["private"], self.original["nodes"]["private"])
        self.assertEqual(result["edges"], self.original["edges"])
        self.assertEqual(self.source.read_bytes(), self.original_bytes)
        self.assertEqual(list(self.directory.iterdir()), [self.source])
        self.assertEqual(change.writes[0].path, self.directory / "scene.COAT-operation-1.json")
        self.assertEqual(set(change.summary["changed_paths"]), set(self.pointers))
        self.assertTrue(change.summary["scope"]["other_values_preserved"])
        self.assertEqual(change.checks[0].sha256, self.task.binding["sha256"])

    def test_extra_or_missing_paths_and_patch_operators_are_rejected(self):
        for result in (
            {"values": {**self.result["values"], "/nodes/private/label": "stolen"}},
            {"values": {"/nodes/door/label": "Exit"}},
            {"values": self.result["values"], "path": "/private/file"},
            {"op": "replace", "path": "/nodes", "value": {}},
            {"values": []},
        ):
            with self.subTest(result=result), self.assertRaises(AdapterError):
                self.adapter.validate_result(self.task.context, result, {})

    def test_types_enum_bounds_and_nonfinite_values_are_enforced(self):
        cases = [
            ("/nodes/door/label", "Not allowed"),
            ("/nodes/door/label", "Exit" * 10),
            ("/nodes/door/label", {"nested": "object"}),
            ("/nodes/door/traversable", 1),
            ("/nodes/door/confidence", True),
            ("/nodes/door/confidence", 1.1),
            ("/nodes/door/confidence", -0.1),
            ("/nodes/door/confidence", float("nan")),
            ("/nodes/door/confidence", float("inf")),
        ]
        for pointer, value in cases:
            result = copy.deepcopy(self.result)
            result["values"][pointer] = value
            with self.subTest(pointer=pointer, value=value), self.assertRaises(AdapterError):
                self.adapter.validate_result(self.task.context, result, {})

    def test_any_source_change_conflicts_instead_of_merging(self):
        modified = copy.deepcopy(self.original)
        modified["nodes"]["private"]["label"] = "Owner's new edit"
        self.source.write_text(json.dumps(modified))
        with self.assertRaises(AdapterError) as error:
            self.plan()
        self.assertEqual((error.exception.code, error.exception.status), ("source_conflict", 409))
        self.assertEqual(json.loads(self.source.read_bytes()), modified)

    def test_duplicate_keys_and_nonfinite_source_json_are_rejected(self):
        for data in (b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":1e999}', b'{"a":"\xff"}'):
            self.source.write_bytes(data)
            with self.subTest(data=data), self.assertRaises(AdapterError):
                self.adapter.prepare({}, {}, {"path": str(self.source), "pointers": ["/a"]})

    def test_containers_array_indexing_missing_paths_and_bad_escapes_are_rejected(self):
        for pointer in (
            "",
            "/nodes",
            "/edges/0/from",
            "/nodes/door/missing",
            "/bad~2escape",
            "/nodes/private/position",
        ):
            with self.subTest(pointer=pointer), self.assertRaises(AdapterError):
                self.adapter.prepare({}, {}, {"path": str(self.source), "pointers": [pointer]})

    def test_rfc6901_escaped_keys_are_changed_without_aliasing(self):
        task = self.adapter.prepare({}, {}, {"path": str(self.source), "pointers": ["/a~1b/x~0y"]})
        change = self.adapter.plan(
            task.context, task.binding, {"values": {"/a~1b/x~0y": 9}}, {}, {}, "escaped", self.directory
        )
        expected = copy.deepcopy(self.original)
        expected["a/b"]["x~y"] = 9
        self.assertEqual(json.loads(change.writes[0].data), expected)
        self.assertEqual(change.summary["changed_paths"], ["/a~1b/x~0y"])

    def test_duplicate_pointers_and_unsupported_constraints_are_rejected(self):
        with self.assertRaises(AdapterError):
            self.adapter.prepare({}, {}, {"path": str(self.source), "pointers": [self.pointers[0]] * 2})
        for schema in (
            {"type": "object"},
            {"type": ["string", "null"]},
            {"pattern": ".*"},
            {"type": "number", "minimum": 2, "maximum": 1},
            {"type": "string", "minLength": 4, "maxLength": 2},
        ):
            with self.subTest(schema=schema), self.assertRaises(AdapterError):
                self.adapter.prepare({"fields": [{"path": "/x", "value": "old", "schema": schema}]}, {})

    def test_unbound_typed_fields_make_a_standalone_json_artifact(self):
        task = self.adapter.prepare(
            {
                "fields": [
                    {"path": "/title", "value": "Old", "schema": {"type": "string", "maxLength": 20}},
                    {"path": "/ready", "value": False},
                    {"path": "/optional", "value": None},
                ]
            },
            {},
        )
        result = {"values": {"/title": "New", "/ready": True, "/optional": None}}
        change = self.adapter.plan(task.context, None, result, {}, {}, "op", self.directory / "export")
        self.assertEqual(json.loads(change.writes[0].data), result)
        self.assertEqual(change.writes[0].path, self.directory / "export" / "result.json")
        self.assertEqual(change.checks, [])
        self.assertFalse((self.directory / "export").exists())

    def test_schema_and_result_boolean_numeric_distinction(self):
        task = self.adapter.prepare(
            {"fields": [{"path": "/x", "value": 1, "schema": {"type": "integer", "enum": [1, 2]}}]}, {}
        )
        self.adapter.validate_result(task.context, {"values": {"/x": 2}}, {})
        for value in (True, 1.5, "1"):
            with self.subTest(value=value), self.assertRaises(AdapterError):
                self.adapter.validate_result(task.context, {"values": {"/x": value}}, {})

    def test_result_assets_options_and_binding_scope_override_are_rejected(self):
        with self.assertRaises(AdapterError):
            self.adapter.validate_result(self.task.context, self.result, {"bad": Asset(b"x", "text/plain")})
        with self.assertRaises(AdapterError):
            self.adapter.plan(
                self.task.context,
                self.task.binding,
                self.result,
                {},
                {"pointers": ["/private"]},
                "op",
                self.directory,
            )
        with self.assertRaises(AdapterError):
            self.adapter.plan(
                self.task.context,
                {**self.task.binding, "pointers": ["/private"]},
                self.result,
                {},
                {},
                "op",
                self.directory,
            )


if __name__ == "__main__":
    unittest.main()
