"""Actual byte preservation, source conflicts, and private text scope."""

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from coat.adapters.text import TextAdapter
from coat.contracts import AdapterError, Asset


class TextAdapterTests(unittest.TestCase):
    def setUp(self):
        runtime = Path(__file__).resolve().parents[1] / ".coat"
        runtime.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="adapter-test-", dir=runtime)
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.source = self.directory / "paper.md"
        self.original = (
            "\ufeffPrivate header 保密\r\n\r\nRewrite this 🌱 paragraph.\r\n\r\nPRIVATE_SENTINEL\r\n"
        )
        self.source.write_bytes(self.original.encode("utf-8"))
        self.selected = "Rewrite this 🌱 paragraph."
        self.start = self.original.index(self.selected)
        self.end = self.start + len(self.selected)
        self.adapter = TextAdapter()
        self.task = self.adapter.prepare(
            {"max_length": 100},
            {},
            {
                "path": str(self.source),
                "start": self.start,
                "end": self.end,
                "sha256": "untrusted supplied digest is ignored",
            },
        )

    def plan(self, replacement="A clearer paragraph.", **kwargs):
        return self.adapter.plan(
            self.task.context,
            self.task.binding,
            {"replacement": replacement},
            {},
            {},
            "operation-1",
            self.directory / "export",
            **kwargs,
        )

    def test_extract_shares_only_selection_and_computes_its_own_snapshot(self):
        public = json.dumps(
            {
                "context": self.task.context,
                "schema": self.task.result_schema,
                "workspace": self.task.workspace,
                "assets": self.task.assets,
            }
        )
        self.assertEqual(self.task.context["text"], self.selected)
        self.assertNotIn("PRIVATE_SENTINEL", public)
        self.assertNotIn(str(self.source), public)
        self.assertEqual(self.task.binding["sha256"], hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual(self.task.context["offset_unit"], "unicode_codepoints")

    def test_plan_preserves_bom_crlf_unicode_and_all_outside_bytes_without_writing(self):
        replacement = "新的段落 🎵\nwith a second line"
        change = self.plan(replacement)
        expected = (self.original[: self.start] + replacement + self.original[self.end :]).encode("utf-8")
        self.assertEqual(change.writes[0].data, expected)
        self.assertEqual(change.writes[0].path, self.directory / "paper.COAT-operation-1.md")
        self.assertEqual(self.source.read_bytes(), self.original.encode("utf-8"))
        self.assertEqual(list(self.directory.iterdir()), [self.source])
        self.assertTrue(change.summary["scope"]["outside_bytes_preserved"])
        self.assertEqual(change.checks[0].path, self.source)
        self.assertEqual(change.checks[0].sha256, self.task.binding["sha256"])

    def test_empty_replacement_is_an_authorized_deletion(self):
        expected = (self.original[: self.start] + self.original[self.end :]).encode("utf-8")
        self.assertEqual(self.plan("").writes[0].data, expected)

    def test_any_source_change_including_private_suffix_conflicts(self):
        changed = self.original.replace("PRIVATE_SENTINEL", "OWNER_NEWER_EDIT")
        self.source.write_bytes(changed.encode("utf-8"))
        with self.assertRaises(AdapterError) as error:
            self.plan()
        self.assertEqual((error.exception.code, error.exception.status), ("source_conflict", 409))
        self.assertEqual(self.source.read_bytes(), changed.encode("utf-8"))
        self.assertEqual(list(self.directory.iterdir()), [self.source])

    def test_missing_source_conflicts(self):
        self.source.unlink()
        with self.assertRaises(AdapterError) as error:
            self.plan()
        self.assertEqual(error.exception.code, "source_conflict")

    def test_result_cannot_override_scope_or_exceed_constraints(self):
        for result in (
            {"replacement": "good", "start": 0},
            {},
            {"replacement": "x" * 101},
            {"replacement": "\0"},
            {"replacement": "\ud800"},
            {"replacement": 12},
        ):
            with self.subTest(result=result), self.assertRaises(AdapterError):
                self.adapter.validate_result(self.task.context, result, {})
        with self.assertRaises(AdapterError):
            self.adapter.validate_result(
                self.task.context, {"replacement": "good"}, {"source.txt": Asset(b"malicious", "text/plain")}
            )
        with self.assertRaises(AdapterError):
            self.adapter.plan(
                self.task.context,
                self.task.binding,
                {"replacement": "good"},
                {},
                {"start": 0},
                "op",
                self.directory,
            )

    def test_invalid_scope_and_non_utf8_source_are_rejected(self):
        for start, end in ((-1, 1), (1, 1), (0, 9999), (True, 5), (0, 1.0)):
            with self.subTest(start=start, end=end), self.assertRaises(AdapterError):
                self.adapter.prepare({}, {}, {"path": str(self.source), "start": start, "end": end})
        self.source.write_bytes(b"\xffnot utf8")
        with self.assertRaises(AdapterError):
            self.adapter.prepare({}, {}, {"path": str(self.source), "start": 0, "end": 1})

    def test_binding_and_context_tampering_is_not_applied(self):
        wrong_context = {**self.task.context, "text": "An unrelated paragraph"}
        with self.assertRaises(AdapterError):
            self.adapter.plan(
                wrong_context, self.task.binding, {"replacement": "new"}, {}, {}, "op", self.directory
            )
        with self.assertRaises(AdapterError):
            self.adapter.plan(
                self.task.context,
                {**self.task.binding, "sha256": "a" * 64},
                {"replacement": "new"},
                {},
                {},
                "op",
                self.directory,
            )
        with self.assertRaises(AdapterError):
            self.adapter.plan(
                self.task.context,
                self.task.binding,
                {"replacement": "new"},
                {},
                {},
                "../../outside",
                self.directory,
            )

    def test_unbound_plan_is_a_real_text_artifact_without_source_access(self):
        task = self.adapter.prepare({"text": "Improve this", "max_length": 80}, {})
        change = self.adapter.plan(
            task.context, None, {"replacement": "Improved."}, {}, {}, "op", self.directory / "export"
        )
        self.assertEqual(change.writes[0].path, self.directory / "export" / "result.txt")
        self.assertEqual(change.writes[0].data, b"Improved.")
        self.assertEqual(change.checks, [])
        self.assertIsNone(task.binding)
        self.assertFalse((self.directory / "export").exists())


if __name__ == "__main__":
    unittest.main()
