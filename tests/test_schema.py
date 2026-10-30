"""Contract boundaries that ordinary adapter happy paths do not exercise."""

import unittest

from coat.kernel.schema import check_schema, validate


class SchemaTests(unittest.TestCase):
    def test_known_keywords_cannot_be_silently_ignored_for_wrong_type(self):
        for contract in (
            {"type": "number", "minLength": 1},
            {"type": "string", "items": {"type": "string"}},
            {"type": "boolean", "minimum": 0},
            {"type": "array", "items": {"type": "number"}, "properties": {}},
            {"type": "string", "pattern": ".*"},
        ):
            with self.subTest(contract=contract), self.assertRaises(ValueError):
                check_schema(contract)

    def test_schema_type_is_single_supported_name_and_bounds_are_consistent(self):
        for kind in (None, [], ["string", "null"], {}, "unsupported"):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                check_schema({"type": kind})
        for contract in (
            {"type": "string", "minLength": 5, "maxLength": 4},
            {"type": "array", "items": {"type": "null"}, "minItems": 2, "maxItems": 1},
            {"type": "number", "minimum": 2, "maximum": 1},
            {"type": "string", "maxLength": True},
            {"type": "number", "minimum": float("inf")},
        ):
            with self.subTest(contract=contract), self.assertRaises(ValueError):
                check_schema(contract)

    def test_json_numeric_enum_equality_keeps_booleans_separate(self):
        numeric = {"type": "number", "enum": [1, 2.5]}
        check_schema(numeric)
        for value in (1, 1.0, 2.5):
            validate(numeric, value)
        for value in (True, False, "1", float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate(numeric, value)
        with self.assertRaises(ValueError):
            validate({"type": "boolean", "enum": [1]}, True)

    def test_integer_accepts_mathematical_integers_without_float_overflow(self):
        integer = {"type": "integer"}
        check_schema(integer)
        for value in (0, -3, 1.0, -0.0, 10**400):
            validate(integer, value)
        validate({"type": "number"}, 10**400)
        for value in (True, 1.5, float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate(integer, value)
        with self.assertRaises(ValueError):
            validate({"type": "integer", "maximum": 100}, 10**400)

    def test_nested_enum_does_not_alias_boolean_and_number(self):
        contract = {
            "type": "object",
            "additionalProperties": False,
            "required": ["values"],
            "enum": [{"values": [{"flag": True}, {"count": 1}]}],
            "properties": {
                "values": {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 2,
                    "items": {"type": "object", "additionalProperties": True},
                }
            },
        }
        # Enum equality is recursive even when members differ deeper than the root.
        check_schema(contract)
        validate(contract, {"values": [{"flag": True}, {"count": 1.0}]})
        for value in ({"values": [{"flag": 1}, {"count": 1}]}, {"values": [{"flag": True}, {"count": True}]}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate(contract, value)

    def test_nested_required_additional_fields_and_array_items_are_checked(self):
        contract = {
            "type": "object",
            "required": ["changes"],
            "additionalProperties": False,
            "properties": {
                "changes": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 2,
                    "items": {
                        "type": "object",
                        "required": ["enabled"],
                        "additionalProperties": False,
                        "properties": {"enabled": {"type": "boolean"}},
                    },
                }
            },
        }
        check_schema(contract)
        validate(contract, {"changes": [{"enabled": False}]})
        for result in (
            {},
            {"changes": []},
            {"changes": [{"enabled": 0}]},
            {"changes": [{"enabled": True, "path": "/private"}]},
            {"changes": [{"enabled": True}] * 3},
        ):
            with self.subTest(result=result), self.assertRaises(ValueError):
                validate(contract, result)


if __name__ == "__main__":
    unittest.main()
